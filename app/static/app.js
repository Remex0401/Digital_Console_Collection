"use strict";

const $ = id => document.getElementById(id);
const form = $("item-form");
const editor = $("editor");
const kindNames = {game: "Gra", console: "Konsola", accessory: "Akcesorium", bundle: "Zestaw"};
const identifierTypes = {gtin: "GTIN", ean13: "EAN-13", upc: "UPC-A", disc_serial: "Kod wydania", model_code: "Numer modelu", manufacturer_product_code: "Kod producenta"};
const productFields = ["title", "kind", "platform", "edition", "region", "packaging_language", "game_language", "release_year", "publisher", "manufacturer", "model_code", "factory_storage_gb", "cover_path"];
const itemFields = ["status", "condition", "serial_number", "production_code", "current_storage_gb", "purchase_date", "notes", "has_disc", "has_box", "has_manual"];
const numericFields = new Set(["release_year", "factory_storage_gb", "current_storage_gb"]);
const booleanFields = new Set(["has_disc", "has_box", "has_manual"]);
const priceFormat = new Intl.NumberFormat("pl-PL", {style: "currency", currency: "PLN"});
const usdFormat = new Intl.NumberFormat("pl-PL", {style: "currency", currency: "USD"});

let collection = [];
let activeStatus = "";
let editingId = null;
let existingProductId = null;
let originalDetail = null;
let selectedSources = [];
let lookupController = null;
let photoController = null;
let valuationController = null;
let photoFiles = [];
let scannedCode = null;
let recognizedCode = null;
let selectedByName = false;
let editorEpoch = 0;
let saving = false;
const MAX_PHOTOS = 4;
const MAX_PHOTO_BYTES = 12 * 1024 * 1024;
const MAX_TOTAL_PHOTO_BYTES = 31 * 1024 * 1024;

function node(tag, className = "", text = "") {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text) element.textContent = text;
    return element;
}

function notice(id, message = "", positive = false) {
    const element = $(id);
    element.textContent = message;
    element.classList.toggle("positive", positive);
    element.hidden = !message;
}

function thumbnail(product) {
    const kind = Object.hasOwn(kindNames, product.kind) ? product.kind : "game";
    const frame = node("span", `product-thumbnail thumbnail-${kind}`);
    frame.setAttribute("aria-hidden", "true");
    frame.append(node("span", "thumbnail-placeholder"));
    if (product.image_url) {
        const image = node("img");
        image.alt = "";
        image.loading = "lazy";
        image.decoding = "async";
        image.referrerPolicy = "no-referrer";
        image.addEventListener("load", () => { frame.classList.add("thumbnail-loaded"); }, {once: true});
        image.addEventListener("error", () => image.remove(), {once: true});
        image.src = product.image_url;
        if (product.image_kind === "reference") frame.title = "Zdjęcie poglądowe sprzętu";
        frame.append(image);
    }
    return frame;
}

async function api(path, {method = "GET", body, signal} = {}) {
    const configuration = {method, signal, cache: "no-store"};
    if (body !== undefined) {
        if (body instanceof FormData) {
            configuration.body = body;
        } else {
            configuration.headers = {"Content-Type": "application/json"};
            configuration.body = JSON.stringify(body);
        }
    }
    const response = await fetch(path, configuration);
    if (!response.ok) {
        let message = `Błąd HTTP ${response.status}`;
        try {
            const error = await response.json();
            if (Array.isArray(error.detail)) message = error.detail.map(detail => `${detail.loc.slice(1).join(".")}: ${detail.msg}`).join("; ");
            else if (typeof error.detail === "string") message = error.detail;
        } catch { /* Response may not contain JSON. */ }
        throw new Error(message);
    }
    return response.status === 204 ? null : response.json();
}

function renderCollection() {
    const owned = collection.filter(item => item.status === "owned");
    $("owned-count").textContent = owned.length;
    $("game-count").textContent = owned.filter(item => item.kind === "game").length;
    $("hardware-count").textContent = owned.filter(item => item.kind !== "game").length;
    $("wish-count").textContent = collection.filter(item => item.status === "wishlist").length;

    const platform = $("filter-platform");
    const previous = platform.value;
    const platforms = [...new Set(collection.map(item => item.platform).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pl"));
    platform.replaceChildren(new Option("Wszystkie platformy", ""), ...platforms.map(value => new Option(value, value)));
    if (platforms.includes(previous)) platform.value = previous;

    const query = $("filter-query").value.trim().toLocaleLowerCase("pl");
    const kind = $("filter-kind").value;
    const items = collection.filter(item => (!activeStatus || item.status === activeStatus) && (!kind || item.kind === kind) && (!platform.value || item.platform === platform.value) && (!query || `${item.title} ${item.edition || ""} ${item.model_code || ""}`.toLocaleLowerCase("pl").includes(query)));
    $("result-count").textContent = `Wyniki: ${items.length} z ${collection.length}`;

    const cards = items.map(item => {
        const card = node("button", "item-card");
        card.type = "button";
        card.setAttribute("aria-label", `Edytuj ${item.title}`);
        const top = node("div", "card-top");
        top.append(node("span", "platform-tag", item.platform || "Bez platformy"), node("span", "kind-label", kindNames[item.kind] || item.kind));
        const details = [item.edition, item.model_code, item.condition].filter(Boolean).join(" · ");
        const bottom = node("div", "card-bottom");
        bottom.append(node("span", `card-status ${item.status}`, item.status === "wishlist" ? "Lista życzeń" : "Posiadany"));
        if (item.purchase_price_grosz !== null) bottom.append(node("span", "card-price", priceFormat.format(item.purchase_price_grosz / 100)));
        const info = node("div", "card-info");
        info.append(top, node("strong", "card-title", item.title), node("div", "card-meta", details), bottom);
        card.append(thumbnail(item), info);
        card.addEventListener("click", () => openExisting(item.id));
        return card;
    });
    $("collection").replaceChildren(...cards);
    $("empty-state").hidden = items.length > 0;
    $("empty-title").textContent = collection.length ? "Brak pasujących egzemplarzy" : "Pusta kolekcja";
    $("empty-text").textContent = collection.length ? "Zmień filtry lub dodaj kolejny egzemplarz." : "Dodaj pierwszą grę, konsolę lub akcesorium.";
}

async function loadCollection() {
    try {
        collection = await api("/api/collection");
        renderCollection();
        notice("page-message");
    } catch (error) {
        notice("page-message", `Nie można wczytać kolekcji: ${error.message}`);
        $("result-count").textContent = "Nie udało się wczytać danych";
    }
}

function cancelLookup() {
    if (lookupController) lookupController.abort();
    lookupController = null;
    $("lookup-local").disabled = false;
    $("lookup-online").disabled = false;
}

function hideEditor() {
    if (saving) return;
    editorEpoch++;
    cancelLookup();
    resetValuation();
    clearPhotos();
    if (editor.open) editor.close();
}

function resetEditor() {
    editorEpoch++;
    cancelLookup();
    resetValuation();
    clearPhotos();
    form.reset();
    editingId = null;
    existingProductId = null;
    originalDetail = null;
    scannedCode = null;
    recognizedCode = null;
    selectedByName = false;
    selectedSources = [];
    $("lookup-results").replaceChildren();
    $("identifiers").replaceChildren();
    $("lookup-section").hidden = false;
    $("photo-section").hidden = false;
    $("existing-product").hidden = true;
    $("product-fields").disabled = false;
    $("delete-item").hidden = true;
    $("copy-item").hidden = true;
    $("editor-title").textContent = "Dodaj egzemplarz";
    $("editor-subtitle").textContent = "Wybierz produkt lub uzupełnij jego dane ręcznie.";
    $("save-item").textContent = "Zapisz egzemplarz";
    notice("form-message");
    renderSources();
}

function setFormFields(fields, values) {
    for (const field of fields) {
        const input = form.elements.namedItem(field);
        if (!input) continue;
        const value = values[field];
        input.value = value === null || value === undefined ? "" : booleanFields.has(field) ? String(Boolean(value)) : String(value);
    }
}

function openNew() {
    resetEditor();
    if (activeStatus) form.elements.namedItem("status").value = activeStatus;
    if (!editor.open) editor.showModal();
}

async function openExisting(id) {
    const epoch = ++editorEpoch;
    notice("page-message", "Wczytywanie danych egzemplarza…", true);
    try {
        const detail = await api(`/api/collection/${id}`);
        if (epoch !== editorEpoch) return;
        resetEditor();
        editingId = id;
        originalDetail = detail;
        selectedSources = detail.sources;
        setFormFields(productFields, detail.product);
        setFormFields(itemFields, detail.item);
        form.elements.namedItem("from_bundle").checked = Boolean(detail.item.from_bundle);
        form.elements.namedItem("purchase_price").value = detail.item.purchase_price_grosz === null ? "" : (detail.item.purchase_price_grosz / 100).toFixed(2);
        detail.identifiers.forEach(addIdentifier);
        $("lookup-section").hidden = true;
        $("photo-section").hidden = true;
        $("editor-title").textContent = "Edytuj egzemplarz";
        $("editor-subtitle").textContent = "Dane wydania są wspólne dla wszystkich jego kopii.";
        $("save-item").textContent = "Zapisz zmiany";
        $("delete-item").hidden = false;
        $("copy-item").hidden = false;
        $("valuation-section").hidden = false;
        renderSources();
        notice("page-message");
        if (!editor.open) editor.showModal();
    } catch (error) {
        if (epoch === editorEpoch) notice("page-message", error.message);
    }
}

function resetValuation() {
    valuationController?.abort();
    valuationController = null;
    $("valuation-section").hidden = true;
    $("valuation-load").disabled = false;
    $("valuation-message").hidden = true;
    $("valuation-results").replaceChildren();
}

function valuationMessage(message) {
    $("valuation-message").textContent = message;
    $("valuation-message").hidden = !message;
}

function renderValuation(result) {
    const categories = {
        "loose-price": originalDetail.product.kind === "game" ? "Sama płyta / kartridż" : "Sam sprzęt",
        "cib-price": "Komplet w pudełku (CIB)",
        "new-price": "Nowy, fabrycznie zamknięty",
        "graded-price": "Egzemplarz oceniony (graded)",
        "box-only-price": "Samo pudełko",
        "manual-only-price": "Sama instrukcja",
    };
    const item = originalDetail.item;
    const contents = [item.has_disc, item.has_box, item.has_manual];
    const matchingCategory = originalDetail.product.kind === "game" && contents.every(value => value != null)
        ? {"100": "loose-price", "111": "cib-price", "010": "box-only-price", "001": "manual-only-price"}[contents.map(Number).join("")]
        : null;
    const source = node("a", "valuation-source", `${result.product.title} · ${result.product.platform}`);
    source.href = result.product.url;
    source.target = "_blank";
    source.rel = "noopener noreferrer";
    const table = node("table", "valuation-table");
    const head = node("thead");
    const headers = node("tr");
    for (const label of ["Wariant", "USD", "PLN (około)"]) {
        const cell = node("th", "", label);
        cell.scope = "col";
        headers.append(cell);
    }
    head.append(headers);
    const rows = node("tbody");
    for (const [key, label] of Object.entries(categories)) {
        const price = result.prices[key];
        const row = node("tr", key === matchingCategory ? "valuation-match" : "");
        const name = node("th", "", label);
        name.scope = "row";
        if (key === matchingCategory) name.append(node("small", "", "Twój egzemplarz"));
        row.append(name, node("td", "", price ? usdFormat.format(price.usd_cents / 100) : "—"),
            node("td", "", price?.pln_grosz != null ? priceFormat.format(price.pln_grosz / 100) : "—"));
        rows.append(row);
    }
    table.append(head, rows);
    $("valuation-results").append(source, table);
    if (result.rate_date) $("valuation-results").append(node("p", "hint", `Przeliczenie po średnim kursie NBP z ${result.rate_date}.`));
    else if (Object.keys(result.prices).length) $("valuation-results").append(node("p", "hint", "Kurs NBP jest niedostępny. Pokazano ceny w USD."));
    const messages = [result.matched_by === "gtin" ? "Dopasowano po EAN/UPC." : "Cena wybranej pozycji. Sprawdź region i wydanie."];
    if (!Object.keys(result.prices).length) messages.push("PriceCharting nie zwróciło cen dla tej pozycji.");
    valuationMessage(messages.join(" "));
}

async function loadValuation(pricechartingId) {
    if (editingId === null || valuationController) return;
    const controller = new AbortController();
    valuationController = controller;
    $("valuation-load").disabled = true;
    $("valuation-results").replaceChildren();
    valuationMessage("Pobieranie wyceny…");
    try {
        const body = pricechartingId ? {pricecharting_id: pricechartingId} : {};
        const result = await api(`/api/collection/${editingId}/valuation`, {method: "POST", body, signal: controller.signal});
        if (valuationController !== controller) return;
        if (result.product) {
            renderValuation(result);
        } else if (result.candidates.length) {
            valuationMessage("Wybierz pozycję z PriceCharting. Porównaj platformę, region i wydanie.");
            for (const candidate of result.candidates) {
                const label = [candidate.title, candidate.platform, candidate.upc].filter(Boolean).join(" · ");
                $("valuation-results").append(lookupAction(label, () => loadValuation(candidate.id)));
            }
        } else {
            valuationMessage("PriceCharting nie zwróciło pozycji do wyceny dla tego egzemplarza.");
        }
    } catch (error) {
        if (valuationController === controller) valuationMessage(error.message);
    } finally {
        if (valuationController === controller) {
            valuationController = null;
            $("valuation-load").disabled = false;
        }
    }
}

function addIdentifier(identifier = {type: "gtin", value: ""}) {
    if ($("identifiers").childElementCount >= 30) return;
    const row = node("div", "identifier-row");
    const type = document.createElement("select");
    type.setAttribute("aria-label", "Typ identyfikatora");
    type.append(...Object.entries(identifierTypes).map(([key, title]) => new Option(title, key)));
    type.value = identifier.type;
    const value = document.createElement("input");
    value.type = "text";
    value.maxLength = 160;
    value.placeholder = "Kod produktu";
    value.setAttribute("aria-label", "Wartość identyfikatora");
    value.value = identifier.value;
    const remove = node("button", "remove-code", "×");
    remove.type = "button";
    remove.setAttribute("aria-label", "Usuń identyfikator");
    remove.addEventListener("click", () => row.remove());
    const confirmed = document.createElement("input");
    confirmed.type = "checkbox";
    confirmed.checked = Boolean(identifier.verified);
    const confirmation = node("label", "inline-check");
    confirmation.append(confirmed, node("span", "", "Potwierdzam powiązanie kodu z tym wydaniem"));
    for (const field of [type, value]) field.addEventListener("input", () => { confirmed.checked = false; });
    row.append(type, value, remove, confirmation);
    row.originalIdentifier = identifier;
    $("identifiers").append(row);
}

function readIdentifiers() {
    const result = [];
    const seen = new Set();
    for (const row of $("identifiers").children) {
        const type = row.querySelector("select").value;
        const value = row.querySelector("input").value.trim();
        if (!value) continue;
        const key = `${type}:${value}`;
        if (seen.has(key)) throw new Error("Usuń powtarzające się identyfikatory.");
        seen.add(key);
        const old = row.originalIdentifier;
        result.push({type, value, source_url: old.type === type && old.value === value ? old.source_url || null : null, verified: row.querySelector('input[type="checkbox"]').checked});
    }
    return result;
}

function readFields(fields) {
    const result = {};
    for (const field of fields) {
        const value = form.elements.namedItem(field).value.trim();
        result[field] = value === "" ? null : numericFields.has(field) ? Number(value) : booleanFields.has(field) ? value === "true" : value;
    }
    return result;
}

function readItem() {
    const item = readFields(itemFields);
    const price = form.elements.namedItem("purchase_price").value;
    item.purchase_price_grosz = price === "" ? null : Math.round(Number(price) * 100);
    item.from_bundle = form.elements.namedItem("from_bundle").checked;
    return item;
}

function mapIdentifiers(items) {
    return items.map(({type, value, verified, source_url}) => ({type, value, source_url: source_url || null, verified: Boolean(verified)}));
}

function selectLocal(product) {
    disablePhotoChoices();
    setFormFields(productFields, product);
    existingProductId = product.id;
    selectedSources = [];
    $("identifiers").replaceChildren();
    if (scannedCode) addIdentifier({type: "gtin", value: scannedCode, verified: false});
    $("product-fields").disabled = true;
    $("existing-product").hidden = false;
    renderSources();
    notice("form-message", "Wybrano wydanie z lokalnego katalogu.", true);
}

function detachProduct() {
    existingProductId = null;
    $("product-fields").disabled = false;
    $("existing-product").hidden = true;
    notice("form-message");
}

function sourceList(sources) {
    const list = node("ul", "source-list");
    for (const source of sources) {
        try {
            const url = new URL(source.url);
            if (!["http:", "https:"].includes(url.protocol)) continue;
            const link = node("a", "", source.title || url.hostname);
            link.href = url.href;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            const item = node("li");
            item.append(link);
            list.append(item);
        } catch { /* Ignore malformed links. */ }
    }
    return list;
}

function renderSources() {
    const list = sourceList(selectedSources);
    $("selected-sources").replaceChildren(...list.children);
    $("sources-section").hidden = !selectedSources.length;
}

function selectRemote(candidate, result, request) {
    disablePhotoChoices();
    detachProduct();
    const previous = readFields(productFields);
    selectedByName = Boolean(request.name);
    setFormFields(productFields, {...previous, title: candidate.title, kind: candidate.kind || previous.kind,
        platform: candidate.platform || previous.platform, model_code: candidate.model_code || previous.model_code,
        manufacturer: candidate.manufacturer || previous.manufacturer, region: candidate.region || previous.region,
        edition: candidate.edition || previous.edition, release_year: candidate.release_year || previous.release_year,
        publisher: candidate.publisher || previous.publisher, cover_path: candidate.cover_path || null});
    selectedSources = result.sources.filter(source => candidate.source_ids.includes(source.id));
    const existing = Array.from($("identifiers").children, row => ({type: row.querySelector("select").value, value: row.querySelector("input").value.trim()}));
    const addIfNew = (type, value) => {
        if (!existing.some(identifier => identifier.type === type && identifier.value === value)) addIdentifier({type, value});
    };
    if (request.gtin) {
        addIfNew("gtin", request.gtin);
    } else if (request.disc_code) {
        addIfNew("disc_serial", request.disc_code);
    } else if (candidate.model_code) {
        addIfNew("model_code", candidate.model_code);
    }
    if (candidate.disc_code && candidate.disc_code !== request.disc_code) {
        addIfNew("disc_serial", candidate.disc_code);
    }
    renderSources();
    notice("form-message", "Uzupełniono formularz. Sprawdź dane przed zapisaniem.", true);
    form.elements.namedItem("title").focus();
}

function renderPhotos() {
    const previews = photoFiles.map((entry, index) => {
        const preview = node("div", "photo-preview");
        const image = document.createElement("img");
        image.src = entry.url;
        image.alt = `Zdjęcie ${index + 1}`;
        const remove = node("button", "", "×");
        remove.type = "button";
        remove.setAttribute("aria-label", `Usuń zdjęcie ${index + 1}`);
        remove.disabled = Boolean(photoController);
        remove.addEventListener("click", () => {
            URL.revokeObjectURL(entry.url);
            photoFiles.splice(index, 1);
            renderPhotos();
        });
        preview.append(image, remove);
        return preview;
    });
    $("photo-list").replaceChildren(...previews);
    const loading = Boolean(photoController);
    $("scan-barcodes").disabled = loading || !photoFiles.length;
    $("identify-photos").disabled = loading || !photoFiles.length;
    $("take-photo").disabled = loading || photoFiles.length >= MAX_PHOTOS;
    $("choose-photos").disabled = loading || photoFiles.length >= MAX_PHOTOS;
}

function cancelPhoto() {
    if (photoController) photoController.abort();
    photoController = null;
    renderPhotos();
}

function clearPhotos() {
    cancelPhoto();
    for (const entry of photoFiles) URL.revokeObjectURL(entry.url);
    photoFiles = [];
    $("photo-progress").textContent = "";
    $("photo-evidence").replaceChildren();
    $("camera-input").value = "";
    $("photos-input").value = "";
    renderPhotos();
}

function addPhotos(files) {
    const warnings = [];
    for (const file of files) {
        if (photoFiles.length >= MAX_PHOTOS) {
            warnings.push("Możesz dodać maksymalnie 4 zdjęcia jednego przedmiotu.");
            break;
        }
        if (!file.size || file.size > MAX_PHOTO_BYTES) {
            warnings.push("Każde zdjęcie musi mieć maksymalnie 12 MB.");
            continue;
        }
        if ((file.type && !["image/jpeg", "image/png", "image/webp"].includes(file.type)) || /\.(heic|heif)$/i.test(file.name)) {
            warnings.push("Wybierz zdjęcie JPEG, PNG lub WebP. Jeżeli iPhone zapisał zdjęcie jako HEIC, użyj JPEG lub zrób zdjęcie bezpośrednio z aplikacji.");
            continue;
        }
        if (photoFiles.reduce((sum, entry) => sum + entry.file.size, 0) + file.size > MAX_TOTAL_PHOTO_BYTES) {
            warnings.push("Łączny rozmiar zdjęć nie może przekraczać 31 MB.");
            break;
        }
        photoFiles.push({file, url: URL.createObjectURL(file)});
    }
    $("photo-progress").textContent = warnings.join(" ");
    renderPhotos();
}

function disablePhotoChoices() {
    $("photo-evidence").querySelectorAll("button").forEach(button => { button.disabled = true; });
}

function applyPhotoDraft(draft) {
    cancelLookup();
    detachProduct();
    const suggestedTitle = draft.product.kind === "game" || !draft.product.kind ? draft.product.title : null;
    setFormFields(productFields, {...draft.product, title: suggestedTitle ? null : draft.product.title});
    const gtinChoices = draft.gtin_choices || [];
    for (const field of ["serial_number", "production_code"]) {
        if (draft.item[field] || gtinChoices.length) form.elements.namedItem(field).value = draft.item[field] || "";
    }
    selectedSources = [];
    renderSources();
    $("identifiers").replaceChildren();
    scannedCode = null;
    recognizedCode = null;
    selectedByName = false;
    draft.identifiers.filter(identifier => identifier.type !== "disc_serial").forEach(identifier => {
        const scanned = identifier.type === "gtin" && draft.evidence.decoded_gtin === identifier.value;
        if (scanned) {
            scannedCode = identifier.value;
            recognizedCode = identifier.value;
        }
        addIdentifier({...identifier, scanned});
    });
    $("lookup-results").replaceChildren();
    const gtin = draft.identifiers.find(identifier => identifier.type === "gtin");
    const decodedGtin = gtin && draft.evidence.decoded_gtin === gtin.value;
    if (gtin && (decodedGtin || !draft.product.model_code || draft.product.kind === "game" || !draft.product.kind)) {
        $("lookup-type").value = "gtin";
        $("lookup-value").value = gtin.value;
    } else if (draft.product.model_code) {
        $("lookup-type").value = "model_code";
        $("lookup-value").value = draft.product.model_code;
    } else {
        $("lookup-type").value = "name";
        $("lookup-value").value = suggestedTitle ? "" : draft.product.title || "";
    }
    const result = [node("strong", "", "Rozpoznane dane — sprawdź przed zapisaniem")];
    result.push(node("p", "", [suggestedTitle ? `Sugestia AI: ${suggestedTitle}` : draft.product.title, draft.product.platform, draft.product.model_code].filter(Boolean).join(" · ") || "Nie rozpoznano pełnej nazwy."));
    if (suggestedTitle) {
        const accept = node("button", "", "Użyj sugerowanego tytułu");
        accept.type = "button";
        accept.addEventListener("click", () => {
            form.elements.namedItem("title").value = suggestedTitle;
            if ($("lookup-type").value === "name" && !$("lookup-value").value.trim()) {
                $("lookup-value").value = suggestedTitle;
            }
            accept.disabled = true;
        });
        result.push(accept);
    }
    if (draft.disc_code_suggestion) {
        const accept = node("button", "", `Użyj kodu wydania ${draft.disc_code_suggestion}`);
        accept.type = "button";
        accept.addEventListener("click", () => {
            addIdentifier({type: "disc_serial", value: draft.disc_code_suggestion, verified: false});
            if (!$("lookup-value").value.trim()) {
                $("lookup-type").value = "disc_code";
                $("lookup-value").value = draft.disc_code_suggestion;
            }
            accept.disabled = true;
        });
        result.push(accept);
    }
    for (const code of gtinChoices) {
        const choose = node("button", "", `Wybierz EAN/UPC ${code}`);
        choose.type = "button";
        choose.addEventListener("click", () => {
            chooseBarcode(code);
        });
        result.push(choose);
    }
    const evidence = Object.entries(draft.evidence);
    if (evidence.length) {
        const list = node("ul");
        const labels = {model_code: "Model", gtin: "EAN/UPC (odczyt AI)", decoded_gtin: "EAN/UPC (dekoder kodu kreskowego)", disc_code: "Kod wydania", serial_number: "Numer seryjny (prywatny)"};
        evidence.forEach(([field, value]) => list.append(node("li", "", `${labels[field] || field}: ${value}`)));
        result.push(list);
    }
    if (draft.warnings.length) {
        const warnings = node("ul");
        draft.warnings.forEach(warning => warnings.append(node("li", "", warning)));
        result.push(warnings);
    }
    result.push(node("p", "hint", "Sprawdź nazwę i kod w formularzu. Użyj „Sprawdź online”, aby poszukać wydania w publicznych źródłach."));
    $("photo-evidence").replaceChildren(...result);
    notice("form-message", "Uzupełniono formularz na podstawie zdjęć. Wymagana weryfikacja przed zapisaniem.", true);
    if (decodedGtin) lookup(false);
}

function setScannedCode(code) {
    if (existingProductId !== null && code !== scannedCode) {
        detachProduct();
        setFormFields(productFields, {kind: "game"});
    }
    for (const row of [...$("identifiers").children]) {
        if (row.originalIdentifier.scanned) row.remove();
    }
    scannedCode = code;
    const alreadyPresent = [...$("identifiers").children].some(row =>
        ["gtin", "ean13", "upc"].includes(row.querySelector("select").value) &&
        row.querySelector("input").value.trim().padStart(14, "0") === code.padStart(14, "0"));
    if (!alreadyPresent) addIdentifier({type: "gtin", value: code, verified: false, scanned: true});
}

function chooseBarcode(code) {
    disablePhotoChoices();
    setScannedCode(code);
    recognizedCode = code;
    $("lookup-type").value = "gtin";
    $("lookup-value").value = code;
    $("photo-progress").textContent = `Odczytano EAN/UPC ${code}.`;
    lookup(false);
}

function showBarcodeChoices(codes) {
    const results = [];
    if (!codes.length) {
        $("photo-progress").textContent = "Nie udało się odczytać EAN/UPC.";
        results.push(lookupAction("Wpisz kod", () => focusLookup("gtin")));
        results.push(lookupAction("Szukaj po nazwie", () => focusLookup("name")));
    } else if (codes.length === 1 && !codes[0].conflict) {
        chooseBarcode(codes[0].value);
    } else {
        $("photo-progress").textContent = codes.some(code => code.conflict)
            ? "Odczyty tego samego kodu różnią się. Sprawdź cyfry na wycinku."
            : "Wybierz kod z właściwego opakowania.";
        for (const code of codes) {
            const choice = node("div", "barcode-choice");
            if (code.preview) {
                const image = node("img");
                image.src = `data:image/jpeg;base64,${code.preview}`;
                image.alt = "Wycinek zdjęcia kodu do sprawdzenia";
                choice.append(image);
            }
            choice.append(lookupAction(`Wybierz ${code.value}`, () => chooseBarcode(code.value)));
            results.push(choice);
        }
        results.push(lookupAction("Wpisz kod", () => focusLookup("gtin")));
    }
    $("photo-evidence").replaceChildren(...results);
}

async function identifyPhotos(scanOnly = false) {
    if (!photoFiles.length || photoController) return;
    const controller = new AbortController();
    photoController = controller;
    renderPhotos();
    $("photo-progress").textContent = scanOnly ? "Odczytywanie EAN/UPC…" : "Analiza etykiety…";
    $("photo-evidence").replaceChildren();
    notice("form-message");
    const data = new FormData();
    photoFiles.forEach(entry => data.append("images", entry.file, entry.file.name));
    try {
        const draft = await api(scanOnly ? "/api/scan-barcodes" : "/api/identify-image",
            {method: "POST", body: data, signal: controller.signal});
        if (photoController !== controller) return;
        if (scanOnly) showBarcodeChoices(draft.codes);
        else {
            applyPhotoDraft(draft);
            $("photo-progress").textContent = "Sprawdź dane odczytane z etykiety.";
        }
    } catch (error) {
        if (error.name !== "AbortError" && photoController === controller) {
            $("photo-progress").textContent = error.message;
            notice("form-message", error.message);
        }
    } finally {
        if (photoController === controller) {
            photoController = null;
            renderPhotos();
        }
    }
}

function lookupAction(label, action) {
    const button = node("button", "secondary", label);
    button.type = "button";
    button.addEventListener("click", action);
    return button;
}

function focusLookup(type, value = "") {
    cancelLookup();
    $("lookup-type").value = type;
    $("lookup-value").value = value;
    $("lookup-results").replaceChildren();
    $("lookup-value").focus();
}

function lookupMessage(type, value, result) {
    const prefix = type === "gtin"
        ? `${value === recognizedCode ? "Odczytano" : "Wpisano"} EAN/UPC ${value}. ` : "";
    const messages = {
        unavailable: "Nie udało się sprawdzić źródeł online.",
        partial: "Nie udało się sprawdzić wszystkich źródeł.",
        conflict: type === "gtin" ? "Znaleziono sprzeczne informacje o produkcie." : "Znaleziono sprzeczne informacje o produkcie lub platformie.",
    };
    if (result.outcome === "not_found") {
        const database = result.checks?.some(check => check.kind === "database" && check.state === "not_found");
        const scope = result.scope === "local" ? "w Twoim katalogu" : database ? "w sprawdzonych bazach" : "w wyszukiwarce";
        return prefix + (type === "gtin" ? `Nie znaleziono tego kodu ${scope}.` : `Nie znaleziono produktu ${scope}.`);
    }
    if (messages[result.outcome]) return prefix + messages[result.outcome];
    if (result.outcome === "unresolved") return prefix + "Dostępne dane wymagają sprawdzenia.";
    return prefix.trim();
}

async function lookup(online) {
    const value = $("lookup-value").value.trim();
    const type = $("lookup-type").value;
    if (!value) {
        notice("form-message", "Wpisz nazwę lub publiczny identyfikator produktu.");
        return;
    }
    cancelLookup();
    const controller = new AbortController();
    lookupController = controller;
    const fields = readFields(productFields);
    const body = {[type]: value, online};
    body.platform = $("lookup-platform").value.trim();
    if (type === "disc_code") {
        if (fields.title) body.name = fields.title;
        if (fields.manufacturer) body.brand = fields.manufacturer;
    }
    const serial = form.elements.namedItem("serial_number").value.replace(/[^A-Z0-9]/gi, "").toUpperCase();
    if (online && serial && Object.entries(body).some(([key, text]) => key !== "online" && typeof text === "string" && text.replace(/[^A-Z0-9]/gi, "").toUpperCase().includes(serial))) {
        cancelLookup();
        notice("form-message", "Jedno z pól wyszukiwania zawiera numer seryjny. Usuń go przed wysłaniem zapytania do internetu.");
        return;
    }
    $("lookup-local").disabled = $("lookup-online").disabled = true;
    const pending = type === "gtin" ? `EAN/UPC ${value}. ` : "";
    $("lookup-results").replaceChildren(node("p", "hint", pending + (online ? "Sprawdzanie źródeł online…" : "Przeszukiwanie katalogu…")));
    notice("form-message");
    try {
        const result = await api("/api/lookup", {method: "POST", body, signal: controller.signal});
        if (lookupController !== controller) return;
        if (type === "gtin" && scannedCode && scannedCode !== value) {
            setScannedCode(value);
            recognizedCode = null;
            $("photo-progress").textContent = `Poprawiono EAN/UPC na ${value}.`;
        }
        const message = lookupMessage(type, value, result);
        const results = message ? [node("p", "hint", message)] : [];
        if (result.candidates.length || result.local_candidates.length) {
            results.push(node("p", "hint", "Wybierz wynik, aby uzupełnić formularz."));
        }
        for (const candidate of result.local_candidates) {
            const button = node("button", "candidate");
            button.type = "button";
            const evidence = candidate.identifier_verified ? "potwierdzony kod" : candidate.status === "exact" ? "kod do weryfikacji" : "zgodna nazwa";
            const info = node("div", "candidate-info");
            info.append(node("strong", "", candidate.title), node("small", "", ["Katalog lokalny", candidate.platform, candidate.edition, candidate.release_year, candidate.model_code, evidence].filter(Boolean).join(" · ")));
            button.append(thumbnail(candidate), info);
            button.addEventListener("click", () => {
                selectLocal(candidate);
                selectedByName = type === "name";
            });
            results.push(button);
        }
        for (const candidate of result.candidates) {
            const button = node("button", "candidate");
            button.type = "button";
            const info = node("div", "candidate-info");
            const evidence = candidate.status === "exact"
                ? (type === "gtin" ? "Zgodny EAN/UPC" : "Zgodny numer modelu")
                : "Propozycja do sprawdzenia";
            info.append(node("strong", "", candidate.title), node("small", "", [candidate.platform, candidate.region, candidate.edition, candidate.release_year, candidate.disc_code, candidate.model_code, evidence].filter(Boolean).join(" · ")));
            button.append(thumbnail(candidate), info);
            button.addEventListener("click", () => selectRemote(candidate, result, body));
            results.push(button);
        }
        if (type === "gtin") {
            if (!online && result.outcome === "not_found") results.push(lookupAction("Sprawdź online", () => lookup(true)));
            if (online && ["unavailable", "partial"].includes(result.outcome)) results.push(lookupAction("Ponów sprawdzenie", () => lookup(true)));
            results.push(lookupAction("Szukaj po nazwie", () => focusLookup("name")));
            results.push(lookupAction("Popraw kod", () => focusLookup("gtin", value)));
        }
        if (body.platform && !result.local_candidates.length && !result.candidates.length) {
            results.push(lookupAction("Szukaj na wszystkich platformach", () => {
                $("lookup-platform").value = "";
                lookup(online);
            }));
        }
        if (result.sources.length) results.push(sourceList(result.sources));
        $("lookup-results").replaceChildren(...results);
        if (result.warnings.length) notice("form-message", result.warnings.join(" "));
    } catch (error) {
        if (error.name !== "AbortError" && lookupController === controller) {
            notice("form-message", error.message);
            $("lookup-results").replaceChildren(node("p", "hint", pending + error.message));
        }
    } finally {
        if (lookupController === controller) cancelLookup();
    }
}

function setSaving(value) {
    saving = value;
    for (const id of ["save-item", "delete-item", "copy-item", "cancel-editor", "close-editor"]) $(id).disabled = value;
}

form.addEventListener("submit", async event => {
    event.preventDefault();
    if (saving) return;
    notice("form-message");
    let payload;
    try {
        const item = readItem();
        if (existingProductId !== null) {
            payload = {item, product_id: existingProductId};
            if (scannedCode && selectedByName && !item.from_bundle &&
                window.confirm(`Powiązać EAN/UPC ${scannedCode} z wybranym wydaniem?`)) {
                payload.confirmed_gtin = scannedCode;
            }
        } else {
            const product = readFields(productFields);
            let identifiers = readIdentifiers();
            const scanned = scannedCode && identifiers.find(identifier =>
                identifier.type === "gtin" && identifier.value === scannedCode && !identifier.verified);
            if (editingId === null && scanned && (selectedByName || item.from_bundle)) {
                if (!item.from_bundle && window.confirm(`Powiązać EAN/UPC ${scannedCode} z wybranym wydaniem?`)) scanned.verified = true;
                else identifiers = identifiers.filter(identifier => identifier !== scanned);
            }
            if (editingId !== null) {
                payload = {item};
                const changes = Object.fromEntries(productFields.filter(field =>
                    (originalDetail.product[field] ?? null) !== product[field]).map(field => [field, product[field]]));
                const productChanged = Object.keys(changes).length > 0;
                const identifiersChanged = JSON.stringify(mapIdentifiers(originalDetail.identifiers)) !== JSON.stringify(identifiers);
                if ((productChanged || identifiersChanged) && !window.confirm("Zmiana dotyczy wydania i wszystkich jego egzemplarzy. Zapisać?")) return;
                if (productChanged) payload.product = {title: product.title, kind: product.kind, ...changes};
                if (identifiersChanged) payload.identifiers = identifiers;
            } else {
                payload = {product, item, identifiers, sources: selectedSources.map(source => ({url: source.url, title: source.title.slice(0, 200)}))};
            }
        }
    } catch (error) {
        notice("form-message", error.message);
        return;
    }
    cancelLookup();
    cancelPhoto();
    setSaving(true);
    try {
        await api(editingId === null ? "/api/collection" : `/api/collection/${editingId}`, {method: editingId === null ? "POST" : "PATCH", body: payload});
        setSaving(false);
        hideEditor();
        await loadCollection();
    } catch (error) {
        notice("form-message", error.message);
    } finally {
        setSaving(false);
    }
});

$("delete-item").addEventListener("click", async () => {
    if (editingId === null || !window.confirm("Usunąć ten egzemplarz? Wydanie pozostanie w lokalnym katalogu.")) return;
    setSaving(true);
    try {
        await api(`/api/collection/${editingId}`, {method: "DELETE"});
        setSaving(false);
        hideEditor();
        await loadCollection();
    } catch (error) {
        notice("form-message", error.message);
    } finally {
        setSaving(false);
    }
});

$("copy-item").addEventListener("click", () => {
    const product = originalDetail?.product;
    if (!product) return;
    resetEditor();
    selectLocal(product);
});

$("add-item").addEventListener("click", openNew);
$("empty-add").addEventListener("click", openNew);
$("close-editor").addEventListener("click", hideEditor);
$("cancel-editor").addEventListener("click", hideEditor);
$("detach-product").addEventListener("click", detachProduct);
$("add-identifier").addEventListener("click", () => addIdentifier());
$("take-photo").addEventListener("click", () => $("camera-input").click());
$("choose-photos").addEventListener("click", () => $("photos-input").click());
$("camera-input").addEventListener("change", event => {addPhotos(event.target.files); event.target.value = "";});
$("photos-input").addEventListener("change", event => {addPhotos(event.target.files); event.target.value = "";});
$("scan-barcodes").addEventListener("click", () => identifyPhotos(true));
$("identify-photos").addEventListener("click", () => identifyPhotos());
$("lookup-local").addEventListener("click", () => lookup(false));
$("lookup-online").addEventListener("click", () => lookup(true));
$("valuation-load").addEventListener("click", () => loadValuation());
for (const id of ["lookup-type", "lookup-value", "lookup-platform"]) {
    $(id).addEventListener("input", () => {
        cancelLookup();
        $("lookup-results").replaceChildren();
    });
}
$("lookup-value").addEventListener("keydown", event => {
    if (event.key === "Enter") { event.preventDefault(); lookup(false); }
});
editor.addEventListener("cancel", event => { event.preventDefault(); hideEditor(); });
$("filter-query").addEventListener("input", renderCollection);
$("filter-platform").addEventListener("change", renderCollection);
$("filter-kind").addEventListener("change", renderCollection);
document.querySelectorAll(".tab").forEach(button => button.addEventListener("click", () => {
    activeStatus = button.dataset.status;
    document.querySelectorAll(".tab").forEach(tab => {
        tab.classList.toggle("active", tab === button);
        tab.setAttribute("aria-pressed", String(tab === button));
    });
    renderCollection();
}));

loadCollection();
