"use strict";

const $ = id => document.getElementById(id);
const form = $("item-form");
const editor = $("editor");
const kindNames = {game: "Gra", console: "Konsola", accessory: "Akcesorium", bundle: "Zestaw"};
const identifierTypes = {gtin: "GTIN", ean13: "EAN-13", upc: "UPC-A", disc_serial: "Kod wydania", model_code: "Numer modelu", manufacturer_product_code: "Kod producenta"};
const productFields = ["title", "kind", "platform", "edition", "region", "packaging_language", "game_language", "release_year", "publisher", "manufacturer", "model_code", "factory_storage_gb"];
const itemFields = ["status", "condition", "serial_number", "production_code", "current_storage_gb", "purchase_date", "notes", "has_disc", "has_box", "has_manual"];
const numericFields = new Set(["release_year", "factory_storage_gb", "current_storage_gb"]);
const booleanFields = new Set(["has_disc", "has_box", "has_manual"]);
const priceFormat = new Intl.NumberFormat("pl-PL", {style: "currency", currency: "PLN"});

let collection = [];
let activeStatus = "";
let editingId = null;
let existingProductId = null;
let originalDetail = null;
let selectedSources = [];
let lookupController = null;
let photoController = null;
let photoFiles = [];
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
        card.append(top, node("strong", "card-title", item.title), node("div", "card-meta", details), bottom);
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
    clearPhotos();
    if (editor.open) editor.close();
}

function resetEditor() {
    editorEpoch++;
    cancelLookup();
    clearPhotos();
    form.reset();
    editingId = null;
    existingProductId = null;
    originalDetail = null;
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
        form.elements.namedItem("purchase_price").value = detail.item.purchase_price_grosz === null ? "" : (detail.item.purchase_price_grosz / 100).toFixed(2);
        detail.identifiers.forEach(addIdentifier);
        $("lookup-section").hidden = true;
        $("photo-section").hidden = true;
        $("editor-title").textContent = "Edytuj egzemplarz";
        $("editor-subtitle").textContent = "Dane wydania są wspólne dla wszystkich jego kopii.";
        $("save-item").textContent = "Zapisz zmiany";
        $("delete-item").hidden = false;
        $("copy-item").hidden = false;
        renderSources();
        notice("page-message");
        if (!editor.open) editor.showModal();
    } catch (error) {
        if (epoch === editorEpoch) notice("page-message", error.message);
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
    row.append(type, value, remove);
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
        result.push({type, value, source_url: old.type === type && old.value === value ? old.source_url || null : null, verified: old.type === type && old.value === value ? Boolean(old.verified) : false});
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
    setFormFields(productFields, {...previous, title: candidate.title, kind: candidate.kind, platform: candidate.platform || previous.platform, model_code: candidate.model_code || previous.model_code, manufacturer: request.brand || previous.manufacturer});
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
    renderSources();
    notice("form-message", "Sprawdź dane i źródła przed zapisaniem. Wyszukiwanie nie potwierdza pełnego wydania.", true);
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
    draft.identifiers.filter(identifier => identifier.type !== "disc_serial").forEach(addIdentifier);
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
            disablePhotoChoices();
            addIdentifier({type: "gtin", value: code, verified: false});
            $("lookup-type").value = "gtin";
            $("lookup-value").value = code;
            lookup(false);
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
    result.push(node("p", "hint", "Potwierdź lub popraw nazwę i kod w formularzu. Kliknij Internet + AI, jeśli chcesz ustalić wydanie na podstawie publicznych źródeł. Numer seryjny pozostaje lokalny."));
    $("photo-evidence").replaceChildren(...result);
    notice("form-message", "Uzupełniono formularz na podstawie zdjęć. Wymagana weryfikacja przed zapisaniem.", true);
    if (decodedGtin) lookup(false);
}

async function identifyPhotos() {
    if (!photoFiles.length || photoController) return;
    const controller = new AbortController();
    photoController = controller;
    renderPhotos();
    $("photo-progress").textContent = "Odczyt kodów kreskowych i analiza zdjęć - może to potrwać kilkadziesiąt sekund…";
    $("photo-evidence").replaceChildren();
    notice("form-message");
    const data = new FormData();
    photoFiles.forEach(entry => data.append("images", entry.file, entry.file.name));
    try {
        const draft = await api("/api/identify-image", {method: "POST", body: data, signal: controller.signal});
        if (photoController !== controller) return;
        applyPhotoDraft(draft);
        $("photo-progress").textContent = "Rozpoznanie zakończone. Możesz dołączyć kolejne ujęcie i ponowić.";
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
    // A validated retail code is more reliable than an AI-generated title, brand or platform.
    if (type !== "gtin") {
        body.platform = fields.platform || "";
        if (type !== "name" && fields.title) body.name = fields.title;
        if (fields.manufacturer) body.brand = fields.manufacturer;
    }
    const serial = form.elements.namedItem("serial_number").value.replace(/[^A-Z0-9]/gi, "").toUpperCase();
    if (online && serial && Object.entries(body).some(([key, text]) => key !== "online" && typeof text === "string" && text.replace(/[^A-Z0-9]/gi, "").toUpperCase().includes(serial))) {
        cancelLookup();
        notice("form-message", "Jedno z pól wyszukiwania zawiera numer seryjny. Usuń go przed wysłaniem zapytania do internetu.");
        return;
    }
    $("lookup-local").disabled = $("lookup-online").disabled = true;
    $("lookup-results").replaceChildren(node("p", "hint", online ? "Wyszukiwanie produktów…" : "Przeszukiwanie katalogu…"));
    notice("form-message");
    try {
        const result = await api("/api/lookup", {method: "POST", body, signal: controller.signal});
        if (lookupController !== controller) return;
        const results = [];
        for (const candidate of result.local_candidates) {
            const button = node("button", "candidate");
            button.type = "button";
            button.append(node("strong", "", candidate.title), node("small", "", ["Katalog lokalny", candidate.platform, candidate.edition, candidate.model_code, candidate.status === "exact" ? "zgodny kod" : "zgodna nazwa"].filter(Boolean).join(" · ")));
            button.addEventListener("click", () => selectLocal(candidate));
            results.push(button);
        }
        for (const candidate of result.candidates) {
            const button = node("button", "candidate");
            button.type = "button";
            button.append(node("strong", "", candidate.title), node("small", "", [candidate.platform, candidate.model_code, candidate.status === "exact" ? "Zgodny identyfikator w źródle" : "Prawdopodobne dopasowanie"].filter(Boolean).join(" · ")));
            button.addEventListener("click", () => selectRemote(candidate, result, body));
            results.push(button);
        }
        if (!results.length) results.push(node("p", "hint", "Nie znaleziono produktu. Możesz dodać go ręcznie."));
        if (result.sources.length) results.push(sourceList(result.sources));
        $("lookup-results").replaceChildren(...results);
        if (result.warnings.length) notice("form-message", result.warnings.join(" "));
    } catch (error) {
        if (error.name !== "AbortError" && lookupController === controller) {
            notice("form-message", error.message);
            $("lookup-results").replaceChildren();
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
        } else {
            const product = readFields(productFields);
            const identifiers = readIdentifiers();
            if (editingId !== null) {
                payload = {item};
                const productChanged = productFields.some(field => (originalDetail.product[field] ?? null) !== product[field]);
                const identifiersChanged = JSON.stringify(mapIdentifiers(originalDetail.identifiers)) !== JSON.stringify(identifiers);
                if ((productChanged || identifiersChanged) && !window.confirm("Zmiana dotyczy wydania i wszystkich jego egzemplarzy. Zapisać?")) return;
                if (productChanged) payload.product = product;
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
$("identify-photos").addEventListener("click", identifyPhotos);
$("lookup-local").addEventListener("click", () => lookup(false));
$("lookup-online").addEventListener("click", () => lookup(true));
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
