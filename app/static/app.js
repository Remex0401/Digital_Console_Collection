"use strict";

const form = $("item-form");
const editor = $("editor");
const identifierTypes = {gtin: "GTIN", ean13: "EAN-13", upc: "UPC-A", disc_serial: t("Kod wydania"), model_code: t("Numer modelu"), manufacturer_product_code: t("Kod producenta")};
const productFields = ["title", "kind", "platform", "edition", "region", "packaging_language", "game_language", "release_year", "publisher", "manufacturer", "model_code", "factory_storage_gb", "cover_path", "igdb_id"];
const itemFields = ["status", "condition", "serial_number", "production_code", "current_storage_gb", "purchase_date", "notes", "has_disc", "has_box", "has_manual"];
const numericFields = new Set(["release_year", "factory_storage_gb", "current_storage_gb", "igdb_id"]);
const booleanFields = new Set(["has_disc", "has_box", "has_manual"]);
const priceFormat = new Intl.NumberFormat(locale, {style: "currency", currency: "PLN"});
const usdFormat = new Intl.NumberFormat(locale, {style: "currency", currency: "USD"});

let collection = [];
let drafts = [];
let view = "";
let step = 1;
let collectionReady = false;
let editingId = null;
let existingProductId = null;
let originalDetail = null;
let selectedSources = [];
let lookupController = null;
let photoController = null;
let valuationController = null;
let photoFiles = [];
let activeGtin = null;
let barcodePreview = null;
let recognizedCode = null;
let selectedSnapshot = null;
let draftId = null;
let editorEpoch = 0;
let saving = false;
let fetchingCovers = false;
const MAX_PHOTOS = 4;
const MAX_PHOTO_BYTES = 12 * 1024 * 1024;
const MAX_TOTAL_PHOTO_BYTES = 31 * 1024 * 1024;

async function api(path, {method = "GET", body, signal} = {}) {
    const configuration = {method, signal, cache: "no-store"};
    if (body !== undefined) {
        if (body instanceof FormData) {
            configuration.headers = {"X-GameVault-Upload": "1"};
            configuration.body = body;
        } else {
            configuration.headers = {"Content-Type": "application/json"};
            configuration.body = JSON.stringify(body);
        }
    }
    const response = await fetch(path, configuration);
    if (!response.ok) {
        let message = t("Błąd HTTP {0}", response.status);
        try {
            const error = await response.json();
            if (Array.isArray(error.detail)) message = error.detail.map(detail => `${detail.loc.slice(1).join(".")}: ${t(detail.msg.replace(/^Value error, /, ""))}`).join("; ");
            else if (typeof error.detail === "string") message = t(error.detail);
        } catch { /* Response may not contain JSON. */ }
        throw new Error(message);
    }
    return response.status === 204 ? null : response.json();
}

function switchView(next) {
    view = next;
    for (const button of document.querySelectorAll("[data-view]")) {
        button.setAttribute("aria-pressed", String(button.dataset.view === view));
    }
    $("collection-heading").textContent = {wishlist: t("Lista życzeń"), review: t("Do uzupełnienia")}[view] || t("Moja kolekcja");
    $("filter-review").hidden = view !== "review";
    $("filter-offers").hidden = view !== "wishlist";
    $("copy-wishlist").hidden = view !== "wishlist";
    $("filter-status").hidden = view !== "";
    $("draft-panel").hidden = view !== "review" || !drafts.length;
    renderCollection();
}

function completeness(item) {
    if (item.from_bundle) return t("Z zestawu");
    if (item.kind !== "game") return "";
    const parts = [[item.has_disc, t("gry")], [item.has_box, t("pudełka")]];
    if (!item.manual_not_applicable) parts.push([item.has_manual, t("instrukcji")]);
    const missing = parts.filter(([present]) => present === 0).map(([, name]) => name);
    if (missing.length) return t("Brak ") + missing.join(", ");
    return parts.every(([present]) => present) ? t("Komplet") : "";
}

function reviewChecks(item) {
    const game = item.kind === "game";
    return {
        barcode: game && item.status === "owned" && !item.from_bundle && !item.barcode_not_applicable
            && !item.identifiers.some(identifier => isGtin(identifier.type)),
        language: game && !item.packaging_language,
        model: ["console", "accessory"].includes(item.kind) && !item.model_code
            && !item.identifiers.some(identifier => identifier.type === "model_code"),
        offer: item.status === "wishlist" && !item.offer_count,
        photo: !item.image_url,
        manual: game && item.has_manual === 0 && !item.manual_not_applicable,
        bundle: item.from_bundle,
        code: item.identifiers.some(identifier => !identifier.verified),
    };
}

function renderCollection() {
    if (!collectionReady) return;
    $("collection").setAttribute("aria-busy", "false");
    $("stats").hidden = false;
    $("fetch-covers").disabled = fetchingCovers || !collection.some(item => item.kind === "game" && !item.cover_path);
    const owned = collection.filter(item => item.status === "owned");
    $("owned-count").textContent = owned.length;
    $("game-count").textContent = owned.filter(item => item.kind === "game").length;
    $("hardware-count").textContent = owned.filter(item => item.kind !== "game").length;
    $("wish-count").textContent = collection.filter(item => item.status === "wishlist").length;

    const platform = $("filter-platform");
    const activeKind = selectedKind();

    const query = $("filter-query").value.trim().toLocaleLowerCase(locale);
    const status = view === "review" ? "" : view || $("filter-status").value;
    const filter = $("filter-review").value;
    const numericCode = validGtin(query) ? gtinKey(query) : "";
    const code = query.toUpperCase().replace(/[^A-Z0-9]/g, "");
    const items = collection.filter(item => {
        if (view === "review") {
            const checks = reviewChecks(item);
            if (!(filter ? checks[filter] : Object.values(checks).some(Boolean))) return false;
        }
        if (!matchesPackaging(item) || !matchesOffers(item.offer_count)) return false;
        if ((status && item.status !== status) || (activeKind && item.kind !== activeKind)
            || (platform.value && item.platform !== platform.value)) return false;
        const title = [item.title, item.edition || "", item.model_code || ""].join(" ").toLocaleLowerCase(locale);
        return !query || title.includes(query)
            || Boolean(code && item.model_code?.replace(/[^A-Z0-9]/g, "") === code)
            || item.identifiers.some(identifier => identifier.canonical_value === (isGtin(identifier.type) ? numericCode : code));
    });
    $("result-count").textContent = t("Wyniki: {0} z {1}", items.length, collection.length);

    const cards = items.map(item => {
        const meta = [kindNames[item.kind] || item.kind, item.region, item.edition, item.model_code, preset(item.condition, conditions)];
        const {card, info} = collectionCard(item, meta.filter(Boolean).join(" · "), () => openExisting(item.id));
        if (item.packaging_language) info.append(node("span", "card-meta", t("Opakowanie · ") + preset(item.packaging_language, packagingLanguages)));
        if (view === "review" && reviewChecks(item).barcode) info.append(node("span", "missing", t("Brak EAN/UPC")));
        const state = completeness(item);
        if (state) info.append(node("span", state.startsWith(t("Brak")) ? "missing" : "card-status", state));
        if (item.status === "wishlist") info.append(node("span", "wishlist", item.offer_count
            ? t("Lista życzeń · oferty ") + item.offer_count : t("Lista życzeń · bez oferty")));
        if (item.purchase_price_grosz !== null) info.append(node("span", "card-price", priceFormat.format(item.purchase_price_grosz / 100)));
        return card;
    });
    $("collection").replaceChildren(...cards);
    $("empty-state").hidden = items.length > 0;
    $("empty-title").textContent = collection.length ? t("Brak pasujących egzemplarzy") : t("Pusta kolekcja");
    $("empty-text").textContent = collection.length ? t("Zmień filtry lub dodaj kolejny egzemplarz.") : t("Dodaj pierwszą grę, konsolę lub akcesorium.");
}

async function loadCollection() {
    try {
        collection = await api("/api/collection");
        updateFilters(collection);
        collectionReady = true;
        renderCollection();
        notice("page-message");
        return true;
    } catch (error) {
        notice("page-message", t("Nie można wczytać kolekcji: {0}", error.message));
        if (!collectionReady) {
            $("collection").setAttribute("aria-busy", "false");
            $("collection").replaceChildren(lookupAction(t("Spróbuj ponownie"), loadCollection));
        }
        return false;
    }
}

$("fetch-covers").addEventListener("click", async () => {
    const button = $("fetch-covers");
    fetchingCovers = true;
    button.disabled = true;
    notice("page-message", t("Szukanie brakujących okładek w katalogach…"));
    const progress = new AbortController();
    let timer;
    async function showProgress() {
        try {
            const {processed, total} = await api("/api/collection/covers/progress", {signal: progress.signal});
            if (progress.signal.aborted) return;
            if (total) button.textContent = t("Sprawdzono ") + processed + t(" z ") + total;
            timer = setTimeout(showProgress, 1500);
        } catch { /* The batch response will still report the final counts. */ }
    }
    timer = setTimeout(showProgress, 1000);
    try {
        const {saved, not_found, unsupported, unavailable, skipped} = await api("/api/collection/covers", {method: "POST", body: {}});
        const updated = !saved && !skipped ? true : await loadCollection();
        const summary = [
            t("Dodano okładki do {0} wydań.", saved),
            not_found && t("Brak dopasowania: {0}.", not_found),
            unsupported && t("Brak obsługiwanej platformy: {0}.", unsupported),
            unavailable && t("Niedostępne źródło: {0}.", unavailable),
            skipped && t("Wydania zmienione w trakcie: {0}.", skipped),
            !updated && t("Odśwież stronę, aby zobaczyć zmiany."),
        ];
        notice("page-message", summary.filter(Boolean).join(" "), saved > 0);
    } catch (error) {
        notice("page-message", t("Nie udało się pobrać okładek. {0}", error.message));
    } finally {
        progress.abort();
        clearTimeout(timer);
        button.textContent = t("Pobierz brakujące okładki");
        fetchingCovers = false;
        button.disabled = !collection.some(item => item.kind === "game" && !item.cover_path);
    }
});

function cancelLookup() {
    if (lookupController) lookupController.abort();
    lookupController = null;
    $("step-next").disabled = Boolean(photoController);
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
    syncManual();
    $("find-cover").disabled = false;
    editingId = null;
    existingProductId = null;
    originalDetail = null;
    activeGtin = null;
    barcodePreview = null;
    recognizedCode = null;
    draftId = null;
    selectedSnapshot = null;
    renderActiveGtin();
    selectedSources = [];
    $("lookup-results").replaceChildren();
    $("identifiers").replaceChildren();
    $("existing-results").replaceChildren();
    $("scan-existing").disabled = false;
    $("lookup-section").hidden = false;
    $("photo-section").hidden = false;
    $("existing-product").hidden = true;
    $("product-fields").disabled = false;
    $("delete-item").hidden = true;
    $("copy-item").hidden = true;
    $("own-item").hidden = true;
    form.querySelectorAll("details").forEach(details => { details.open = false; });
    showStep(1);
    $("item-art").hidden = true;
    $("cover-results").replaceChildren();
    $("editor-title").textContent = t("Dodaj egzemplarz");
    $("save-item").textContent = t("Zapisz egzemplarz");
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

function syncWishlistLinks() {
    $("wishlist-links-field").hidden = form.elements.namedItem("status").value !== "wishlist";
    const search = $("offer-search");
    search.replaceChildren();
    if ($("wishlist-links-field").hidden) return;
    const {title, platform, edition, model_code, packaging_language} = readFields(productFields);
    if (!title) return;
    const language = packagingLanguage(packaging_language);
    const query = [title, platform, edition, model_code, language === "Polski" ? "polska okładka" : language]
        .filter(Boolean).join(" ");
    for (const [site, base] of [["Allegro", "https://allegro.pl/listing?string="],
        ["OLX", "https://www.olx.pl/oferty/q-"]]) {
        const link = node("a", "", t("Szukaj na ") + site);
        link.href = base + (site === "OLX" ? encodeURIComponent(query.replace(/\s+/g, "-")) + "/" : encodeURIComponent(query));
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        search.append(link);
    }
}

form.elements.namedItem("status").addEventListener("change", syncWishlistLinks);
$("product-fields").addEventListener("input", syncWishlistLinks);

function showStep(number) {
    step = number;
    const editing = editingId !== null;
    $("add-steps").hidden = editing;
    Array.from($("add-steps").children).forEach((label, index) => {
        if (index + 1 === step) label.setAttribute("aria-current", "step");
        else label.removeAttribute("aria-current");
    });
    $("scan-step").hidden = editing || step !== 1;
    $("release-step").hidden = !editing && step !== 2;
    $("copy-step").hidden = !editing && step !== 3;
    syncWishlistLinks();
    $("step-back").hidden = editing || step === 1;
    $("step-next").hidden = editing || step === 3;
    $("save-item").hidden = !editing && step !== 3;
    $("save-next").hidden = editing || step !== 3;
    $("step-next").textContent = step === 1 ? t("Przejdź do wydania") : t("Stan i cena");
    if (!editing) {
        $("editor-subtitle").textContent = [
            t("Dodaj zdjęcie lub wyszukaj produkt."),
            t("Sprawdź dane wydania przed zapisem."),
            form.elements.namedItem("title").value,
        ][step - 1];
    }
    $("sources-section").hidden = !selectedSources.length || (!editing && step !== 2);
    editor.querySelector(".dialog-body").scrollTop = 0;
}

function advanceStep() {
    if (saving || photoController || lookupController) return;
    if (step === 2) {
        const input = form.elements.namedItem("title");
        input.value = input.value.trim();
        for (const field of $("product-fields").elements) {
            if (field.willValidate && !field.reportValidity()) return;
        }
    }
    notice("form-message");
    showStep(step + 1);
}

function openNew() {
    resetEditor();
    if (view === "wishlist") form.elements.namedItem("status").value = "wishlist";
    if (!editor.open) editor.showModal();
}

async function openExisting(id) {
    const epoch = ++editorEpoch;
    notice("page-message", t("Wczytywanie danych egzemplarza…"), true);
    try {
        const detail = await api(`/api/collection/${id}`);
        if (epoch !== editorEpoch) return;
        resetEditor();
        editingId = id;
        originalDetail = detail;
        selectedSources = detail.sources;
        setFormFields(productFields, detail.product);
        setFormFields(itemFields, detail.item);
        form.elements.namedItem("wishlist_links").value = (detail.item.wishlist_links || []).join("\n");
        form.elements.namedItem("from_bundle").checked = Boolean(detail.item.from_bundle);
        form.elements.namedItem("barcode_not_applicable").checked = Boolean(detail.item.barcode_not_applicable);
        renderActiveGtin();
        form.elements.namedItem("manual_not_applicable").checked = Boolean(detail.item.manual_not_applicable);
        syncManual();
        form.elements.namedItem("purchase_price").value = detail.item.purchase_price_grosz === null ? "" : (detail.item.purchase_price_grosz / 100).toFixed(2);
        detail.identifiers.forEach(addIdentifier);
        $("lookup-section").hidden = true;
        $("photo-section").hidden = true;
        $("editor-title").textContent = t("Edytuj egzemplarz");
        $("editor-subtitle").textContent = t("Dane wydania są wspólne dla wszystkich jego kopii.");
        $("save-item").textContent = t("Zapisz zmiany");
        $("delete-item").hidden = false;
        $("copy-item").hidden = false;
        $("valuation-section").hidden = !detail.valuation_available;
        $("own-item").hidden = detail.item.status !== "wishlist";
        $("save-next").hidden = true;
        showStep(2);
        $("item-art").hidden = false;
        renderItemArt(detail);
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
        "loose-price": originalDetail.product.kind === "game" ? t("Sama płyta / kartridż") : t("Sam sprzęt"),
        "cib-price": t("Komplet w pudełku (CIB)"),
        "new-price": t("Nowy, fabrycznie zamknięty"),
        "graded-price": t("Egzemplarz oceniony (graded)"),
        "box-only-price": t("Samo pudełko"),
        "manual-only-price": t("Sama instrukcja"),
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
    for (const label of [t("Wariant"), "USD", t("PLN (około)")]) {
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
        if (key === matchingCategory) name.append(node("small", "", t("Twój egzemplarz")));
        row.append(name, node("td", "", price ? usdFormat.format(price.usd_cents / 100) : "—"),
            node("td", "", price?.pln_grosz != null ? priceFormat.format(price.pln_grosz / 100) : "—"));
        rows.append(row);
    }
    table.append(head, rows);
    $("valuation-results").append(source, table);
    if (result.rate_date) $("valuation-results").append(node("p", "hint", t("Przeliczenie po średnim kursie NBP z {0}.", result.rate_date)));
    else if (Object.keys(result.prices).length) $("valuation-results").append(node("p", "hint", t("Kurs NBP jest niedostępny. Pokazano ceny w USD.")));
    const messages = [result.matched_by === "gtin" ? t("Dopasowano po EAN/UPC.") : t("Cena wybranej pozycji. Sprawdź region i wydanie.")];
    if (!Object.keys(result.prices).length) messages.push(t("PriceCharting nie zwróciło cen dla tej pozycji."));
    valuationMessage(messages.join(" "));
}

async function loadValuation(pricechartingId) {
    if (editingId === null || valuationController) return;
    const controller = new AbortController();
    valuationController = controller;
    $("valuation-load").disabled = true;
    $("valuation-results").replaceChildren();
    valuationMessage(t("Pobieranie wyceny…"));
    try {
        const body = pricechartingId ? {pricecharting_id: pricechartingId} : {};
        const result = await api(`/api/collection/${editingId}/valuation`, {method: "POST", body, signal: controller.signal});
        if (valuationController !== controller) return;
        if (result.product) {
            renderValuation(result);
        } else if (result.candidates.length) {
            valuationMessage(t("Wybierz pozycję z PriceCharting. Porównaj platformę, region i wydanie."));
            for (const candidate of result.candidates) {
                const label = [candidate.title, candidate.platform, candidate.upc].filter(Boolean).join(" · ");
                $("valuation-results").append(lookupAction(label, () => loadValuation(candidate.id)));
            }
        } else {
            valuationMessage(t("PriceCharting nie zwróciło pozycji do wyceny dla tego egzemplarza."));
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
    type.setAttribute("aria-label", t("Typ identyfikatora"));
    type.append(...Object.entries(identifierTypes).map(([key, title]) => new Option(title, key)));
    type.value = identifier.type;
    const value = document.createElement("input");
    value.type = "text";
    value.maxLength = 160;
    value.placeholder = t("Kod produktu");
    value.setAttribute("aria-label", t("Wartość identyfikatora"));
    value.value = identifier.value;
    const remove = node("button", "remove-code", "×");
    remove.type = "button";
    remove.setAttribute("aria-label", t("Usuń identyfikator"));
    remove.addEventListener("click", () => row.remove());
    const confirmed = document.createElement("input");
    confirmed.type = "checkbox";
    confirmed.checked = Boolean(identifier.verified);
    const confirmation = node("label", "inline-check");
    confirmation.append(confirmed, node("span", "", t("Potwierdzam powiązanie kodu z tym wydaniem")));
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
        if (seen.has(key)) throw new Error(t("Usuń powtarzające się identyfikatory."));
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
    if (item.status === "wishlist") {
        item.wishlist_links = form.elements.namedItem("wishlist_links").value
            .split(/\r?\n/).map(line => line.trim()).filter(Boolean);
    }
    const price = form.elements.namedItem("purchase_price").value;
    item.purchase_price_grosz = price === "" ? null : Math.round(Number(price) * 100);
    item.from_bundle = form.elements.namedItem("from_bundle").checked;
    item.barcode_not_applicable = form.elements.namedItem("barcode_not_applicable").checked;
    item.manual_not_applicable = form.elements.namedItem("manual_not_applicable").checked;
    if (item.manual_not_applicable) item.has_manual = null;
    return item;
}

function mapIdentifiers(items) {
    return items.map(({type, value, verified, source_url}) => ({type, value, source_url: source_url || null, verified: Boolean(verified)}));
}

function gtinKey(value) {
    return String(value || "").padStart(14, "0");
}

function validGtin(value) {
    if (!/^(?:[0-9]{8}|[0-9]{12,14})$/.test(value)) return false;
    const digits = [...value].map(Number).reverse();
    return digits.reduce((sum, digit, index) => sum + digit * (index % 2 ? 3 : 1), 0) % 10 === 0;
}

function isGtin(type) {
    return ["gtin", "ean13", "upc"].includes(type);
}

function releaseSignature() {
    return JSON.stringify([readFields(productFields),
        [...$("identifiers").querySelectorAll("input, select")].map(field => [field.value, field.checked]),
        ...["serial_number", "production_code"].map(
        name => form.elements.namedItem(name).value
    )]);
}

function replaceRelease(keepLabel = false) {
    const current = readFields(productFields);
    const dirty = selectedSnapshot !== null ? selectedSnapshot !== releaseSignature()
        : productFields.some(field => field !== "kind" && current[field] !== null) || $("identifiers").childElementCount > 0;
    const privateData = !keepLabel && ["serial_number", "production_code"].some(name => form.elements.namedItem(name).value);
    if ((dirty || privateData) && !window.confirm(t("Zmienić produkt? Dane wydania i etykiety w formularzu zostaną zastąpione."))) return false;
    clearRelease(keepLabel);
    return true;
}

function clearRelease(keepLabel) {
    detachProduct();
    setFormFields(productFields, {kind: "game"});
    if (!keepLabel) setFormFields(["serial_number", "production_code"], {});
    $("identifiers").replaceChildren();
    selectedSnapshot = null;
    selectedSources = [];
    $("confirm-gtin").checked = false;
    renderSources();
}

function sameModel(candidate, request) {
    const clean = value => String(value || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
    const model = clean(request?.model_code);
    return Boolean(model && model === clean(candidate.model_code) && model === clean(form.elements.namedItem("model_code").value));
}

function selectLocal(product, request) {
    if (!replaceRelease(sameModel(product, request))) return;
    disablePhotoChoices();
    setFormFields(productFields, product);
    existingProductId = product.id;
    // A verified model or disc code does not confirm the pending retail barcode.
    $("confirm-gtin").checked = Boolean(request?.gtin && activeGtin && gtinKey(request.gtin) === gtinKey(activeGtin)
        && product.identifier_verified && canBindBarcode());
    $("product-fields").disabled = true;
    $("existing-product").hidden = false;
    selectedSnapshot = releaseSignature();
    showStep(2);
    const copies = product.owned_count ? t(" Posiadane egzemplarze: {0}.", product.owned_count) : "";
    notice("form-message", t("Wybrano wydanie z lokalnego katalogu.") + copies, true);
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
    $("sources-section").open = false;
    $("selected-sources").replaceChildren(...list.children);
    $("sources-section").hidden = !selectedSources.length;
}

function selectRemote(candidate, result, request) {
    const kind = candidate.kind || (request.model_code ? "accessory" : "game");
    if (!replaceRelease(sameModel(candidate, request))) return;
    disablePhotoChoices();
    setFormFields(productFields, {...candidate, kind, platform: candidate.platform || request.platform});
    selectedSources = result.sources.filter(source => candidate.source_ids.includes(source.id));
    if (candidate.disc_code || request.disc_code) {
        addIdentifier({type: "disc_serial", value: candidate.disc_code || request.disc_code, verified: candidate.status === "exact"});
    }
    $("confirm-gtin").checked = Boolean(request.gtin && activeGtin && gtinKey(request.gtin) === gtinKey(activeGtin)
        && candidate.status === "exact" && result.outcome === "matched" && canBindBarcode());
    renderSources();
    selectedSnapshot = releaseSignature();
    notice("form-message", t("Uzupełniono formularz. Sprawdź dane przed zapisaniem."), true);
    showStep(2);
    form.elements.namedItem("title").focus();
}

function renderPhotos() {
    const previews = photoFiles.map((entry, index) => {
        const preview = node("div", "photo-preview");
        const image = document.createElement("img");
        image.src = entry.url;
        image.alt = t("Zdjęcie {0}", index + 1);
        const remove = node("button", "", "×");
        remove.type = "button";
        remove.setAttribute("aria-label", t("Usuń zdjęcie {0}", index + 1));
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
    $("scan-barcodes").hidden = !photoFiles.length;
    $("scan-barcodes").disabled = loading;
    $("step-next").disabled = loading || Boolean(lookupController);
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
    cancelLookup();
    $("lookup-results").replaceChildren();
    const warnings = [];
    const previous = photoFiles.length;
    for (const file of files) {
        if (photoFiles.length >= MAX_PHOTOS) {
            warnings.push(t("Możesz dodać maksymalnie 4 zdjęcia jednego przedmiotu."));
            break;
        }
        if (!file.size || file.size > MAX_PHOTO_BYTES) {
            warnings.push(t("Każde zdjęcie musi mieć maksymalnie 12 MB."));
            continue;
        }
        if ((file.type && !["image/jpeg", "image/png", "image/webp"].includes(file.type)) || /\.(heic|heif)$/i.test(file.name)) {
            warnings.push(t("Wybierz zdjęcie JPEG, PNG lub WebP. Jeżeli iPhone zapisał zdjęcie jako HEIC, użyj JPEG lub zrób zdjęcie bezpośrednio z aplikacji."));
            continue;
        }
        if (photoFiles.reduce((sum, entry) => sum + entry.file.size, 0) + file.size > MAX_TOTAL_PHOTO_BYTES) {
            warnings.push(t("Łączny rozmiar zdjęć nie może przekraczać 31 MB."));
            break;
        }
        photoFiles.push({file, url: URL.createObjectURL(file)});
    }
    $("photo-progress").textContent = warnings.join(" ");
    renderPhotos();
    if (photoFiles.length > previous) {
        identifyPhotos(true);
        if (warnings.length) notice("form-message", warnings.join(" "));
    }
}

function disablePhotoChoices() {
    $("photo-evidence").querySelectorAll("button").forEach(button => { button.disabled = true; });
}

function applyPhotoDraft(draft) {
    cancelLookup();
    if (!replaceRelease()) return;
    const pendingGtin = activeGtin;
    const suggestedTitle = draft.product.kind === "game" || !draft.product.kind ? draft.product.title : null;
    setFormFields(productFields, {...draft.product, title: suggestedTitle ? null : draft.product.title});
    const gtinChoices = draft.gtin_choices || [];
    for (const field of ["serial_number", "production_code"]) {
        if (draft.item[field] || gtinChoices.length) form.elements.namedItem(field).value = draft.item[field] || "";
    }
    selectedSources = [];
    renderSources();
    $("identifiers").replaceChildren();
    activeGtin = null;
    recognizedCode = null;
    selectedSnapshot = null;
    draft.identifiers.filter(identifier => identifier.type !== "disc_serial").forEach(identifier => {
        const scanned = identifier.type === "gtin" && draft.evidence.decoded_gtin === identifier.value;
        if (scanned) {
            activeGtin = identifier.value;
            recognizedCode = identifier.value;
        }
        if (!scanned) addIdentifier(identifier);
    });
    if (!activeGtin || gtinKey(activeGtin) !== gtinKey(pendingGtin)) draftId = null;
    $("lookup-results").replaceChildren();
    renderActiveGtin();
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
    const result = [node("strong", "", t("Rozpoznane dane — sprawdź przed zapisaniem"))];
    result.push(node("p", "", [suggestedTitle ? t("Sugestia AI: {0}", suggestedTitle) : draft.product.title, draft.product.platform, draft.product.model_code].filter(Boolean).join(" · ") || t("Nie rozpoznano pełnej nazwy.")));
    if (suggestedTitle) {
        const accept = node("button", "", t("Użyj sugerowanego tytułu"));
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
        const accept = node("button", "", t("Użyj kodu wydania {0}", draft.disc_code_suggestion));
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
        const choose = node("button", "", t("Wybierz EAN/UPC {0}", code));
        choose.type = "button";
        choose.addEventListener("click", () => {
            chooseBarcode(code);
        });
        result.push(choose);
    }
    const evidence = Object.entries(draft.evidence);
    if (evidence.length) {
        const list = node("ul");
        const labels = {model_code: "Model", gtin: t("EAN/UPC (odczyt AI)"), decoded_gtin: t("EAN/UPC (dekoder kodu kreskowego)"), disc_code: t("Kod wydania"), serial_number: t("Numer seryjny (prywatny)")};
        evidence.forEach(([field, value]) => list.append(node("li", "", `${labels[field] || field}: ${value}`)));
        result.push(list);
    }
    if (draft.warnings.length) {
        const warnings = node("ul");
        draft.warnings.forEach(warning => warnings.append(node("li", "", t(warning))));
        result.push(warnings);
    }
    result.push(node("p", "hint", t("Sprawdź nazwę i kod w formularzu. Użyj „Sprawdź online”, aby poszukać wydania w publicznych źródłach.")));
    $("photo-evidence").replaceChildren(...result);
    notice("form-message", t("Uzupełniono formularz na podstawie zdjęć. Wymagana weryfikacja przed zapisaniem."), true);
    selectedSnapshot = releaseSignature();
    if (decodedGtin) lookup(false);
    else if (draft.product.model_code) lookup(false);
}

function canBindBarcode() {
    return !form.elements.namedItem("from_bundle").checked && !form.elements.namedItem("barcode_not_applicable").checked;
}

function renderActiveGtin() {
    $("active-gtin").hidden = !activeGtin;
    $("active-gtin-value").textContent = activeGtin
        ? `${activeGtin === recognizedCode ? t("Odczytano") : t("Wpisano")} EAN/UPC ${activeGtin}` : "";
    $("edit-barcode").hidden = editingId === null || !canBindBarcode();
    $("confirm-gtin-label").hidden = !canBindBarcode();
    $("draft-preview-label").hidden = !barcodePreview;
    if (!canBindBarcode()) {
        $("confirm-gtin").checked = false;
        $("existing-results").replaceChildren();
    }
}

function trackGtin(code, scanned = false) {
    if (activeGtin && gtinKey(activeGtin) !== gtinKey(code) && !replaceRelease()) return false;
    if (activeGtin && gtinKey(activeGtin) !== gtinKey(code)) draftId = null;
    if (activeGtin !== code) $("confirm-gtin").checked = false;
    if (!activeGtin || gtinKey(activeGtin) !== gtinKey(code)) {
        recognizedCode = barcodePreview = null;
        $("draft-preview").checked = false;
    }
    activeGtin = code;
    if (scanned) recognizedCode = code;
    renderActiveGtin();
    return true;
}

function chooseBarcode(code, preview) {
    if (!trackGtin(code, true)) return;
    barcodePreview = preview || null;
    $("draft-preview").checked = false;
    renderActiveGtin();
    disablePhotoChoices();
    $("lookup-type").value = "gtin";
    $("lookup-value").value = code;
    $("photo-progress").textContent = t("Odczytano EAN/UPC {0}.", code);
    lookup(false);
}

function showBarcodeChoices(codes) {
    if (codes.length !== 1 || codes[0].conflict) {
        if ((activeGtin || selectedSnapshot !== null) && !replaceRelease()) {
            $("photo-progress").textContent = t("Zachowano dane poprzedniego produktu.");
            return;
        }
        activeGtin = recognizedCode = barcodePreview = draftId = null;
        renderActiveGtin();
        focusLookup("gtin");
    }
    const results = [];
    if (!codes.length) {
        $("photo-progress").textContent = t("Nie udało się odczytać EAN/UPC.");
        results.push(lookupAction(t("Wpisz kod"), () => focusLookup("gtin")));
        results.push(lookupAction(t("Szukaj po nazwie"), () => focusLookup("name")));
    } else if (codes.length === 1 && !codes[0].conflict) {
        chooseBarcode(codes[0].value, codes[0].preview);
    } else {
        $("photo-progress").textContent = codes.some(code => code.conflict)
            ? t("Odczyty tego samego kodu różnią się. Sprawdź cyfry na wycinku.")
            : t("Wybierz kod z właściwego opakowania.");
        for (const code of codes) {
            const choice = node("div", "barcode-choice");
            if (code.preview) {
                const image = node("img");
                image.src = `data:image/jpeg;base64,${code.preview}`;
                image.alt = t("Wycinek zdjęcia kodu do sprawdzenia");
                choice.append(image);
            }
            choice.append(lookupAction(t("Wybierz {0}", code.value), () => chooseBarcode(code.value, code.preview)));
            results.push(choice);
        }
        results.push(lookupAction(t("Wpisz kod"), () => focusLookup("gtin")));
    }
    $("photo-evidence").replaceChildren(...results);
}

async function identifyPhotos(scanOnly = false) {
    if (!photoFiles.length || photoController) return;
    const controller = new AbortController();
    photoController = controller;
    renderPhotos();
    $("photo-progress").textContent = scanOnly ? t("Odczytywanie EAN/UPC…") : t("Analiza etykiety…");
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
            $("photo-progress").textContent = t("Sprawdź dane odczytane z etykiety.");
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
    if (step !== 1) showStep(1);
    cancelLookup();
    $("lookup-type").value = type;
    $("lookup-value").value = value;
    $("lookup-results").replaceChildren();
    $("lookup-value").focus();
}

function lookupMessage(type, value, result) {
    const prefix = type === "gtin"
        ? `${value === recognizedCode ? t("Odczytano") : t("Wpisano")} EAN/UPC ${value}. ` : "";
    const messages = {
        unavailable: t("Nie udało się sprawdzić źródeł online."),
        partial: t("Nie udało się sprawdzić wszystkich źródeł."),
        conflict: type === "gtin" ? t("Znaleziono sprzeczne informacje o produkcie.") : t("Znaleziono sprzeczne informacje o produkcie lub platformie."),
    };
    if (result.outcome === "not_found") {
        const database = result.checks?.some(check => check.kind === "database" && check.state === "not_found");
        const scope = result.scope === "local" ? t("w Twoim katalogu") : database ? t("w sprawdzonych bazach") : t("w wyszukiwarce");
        return prefix + (type === "gtin" ? t("Nie znaleziono tego kodu {0}.", scope) : t("Nie znaleziono produktu {0}.", scope));
    }
    if (messages[result.outcome]) return prefix + messages[result.outcome];
    if (result.outcome === "unresolved") return prefix + t("Dostępne dane wymagają sprawdzenia.");
    return prefix.trim();
}

async function lookup(online) {
    const value = $("lookup-value").value.trim();
    const type = $("lookup-type").value;
    if (!value) {
        notice("form-message", t("Wpisz nazwę lub publiczny identyfikator produktu."));
        return;
    }
    if (type === "gtin" && !validGtin(value)) {
        notice("form-message", t("Sprawdź długość i cyfrę kontrolną kodu EAN/UPC."));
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
        notice("form-message", t("Jedno z pól wyszukiwania zawiera numer seryjny. Usuń go przed wysłaniem zapytania do internetu."));
        return;
    }
    $("step-next").disabled = true;
    $("lookup-local").disabled = $("lookup-online").disabled = true;
    const pending = type === "gtin" ? `EAN/UPC ${value}. ` : "";
    $("lookup-results").replaceChildren(node("p", "hint", pending + (online ? t("Sprawdzanie źródeł online…") : t("Przeszukiwanie katalogu…"))));
    notice("form-message");
    try {
        const result = await api("/api/lookup", {method: "POST", body, signal: controller.signal});
        if (lookupController !== controller) return;
        if (type === "gtin" && !trackGtin(value)) {
            $("lookup-value").value = activeGtin;
            $("lookup-results").replaceChildren();
            return;
        }
        const message = lookupMessage(type, value, result);
        const results = message ? [node("p", "hint", message)] : [];
        if (result.candidates.length || result.local_candidates.length) {
            results.push(node("p", "hint", t("Wybierz wynik, aby uzupełnić formularz.")));
        }
        for (const candidate of result.local_candidates) {
            const button = node("button", "candidate");
            button.type = "button";
            const evidence = candidate.identifier_verified ? t("potwierdzony kod") : candidate.status === "exact" ? t("kod do weryfikacji") : t("zgodna nazwa");
            const info = node("div", "candidate-info");
            info.append(node("strong", "", candidate.title), node("small", "", [t("Katalog lokalny"), candidate.platform, candidate.edition, candidate.release_year, candidate.model_code, candidate.reference_title, candidate.owned_count ? t("Posiadane: {0}", candidate.owned_count) : null, evidence].filter(Boolean).join(" · ")));
            button.append(thumbnail(candidate), info);
            button.addEventListener("click", () => {
                selectLocal(candidate, body);
                if (result.outcome === "conflict") $("confirm-gtin").checked = false;
            });
            results.push(button);
            if (candidate.item_id) results.push(lookupAction(t("Otwórz egzemplarz"), () => openExisting(candidate.item_id)));
            if (type === "gtin" && candidate.status === "exact" && (!candidate.identifier_verified || result.outcome === "conflict")) {
                results.push(lookupAction(t("Potwierdź kod dla {0}", candidate.title), () => confirmAssignment(candidate, result, value)));
                results.push(lookupAction(t("Odłącz kod od {0}", candidate.title), () => removeAssignment(candidate, value)));
            }
        }
        for (const candidate of result.candidates) {
            const button = node("button", "candidate");
            button.type = "button";
            const info = node("div", "candidate-info");
            const evidence = candidate.status === "exact"
                ? (type === "gtin" ? t("Zgodny EAN/UPC") : t("Zgodny numer modelu"))
                : t("Propozycja do sprawdzenia");
            info.append(node("strong", "", candidate.title), node("small", "", [candidate.platform, candidate.region, candidate.edition, candidate.release_year, candidate.disc_code, candidate.model_code, evidence].filter(Boolean).join(" · ")));
            button.append(thumbnail(candidate), info);
            button.addEventListener("click", () => selectRemote(candidate, result, body));
            results.push(button);
        }
        if (type === "gtin") {
            const draft = drafts.find(entry => gtinKey(entry.gtin) === gtinKey(value));
            if (draft && draft.id !== draftId) results.push(lookupAction(t("Wznów zapisany szkic"), () => resumeDraft(draft)));
            if (!online && result.outcome !== "matched") results.push(lookupAction(t("Sprawdź online"), () => lookup(true)));
            if (online && ["unavailable", "partial"].includes(result.outcome)) results.push(lookupAction(t("Ponów sprawdzenie"), () => lookup(true)));
            results.push(lookupAction(t("Szukaj po nazwie"), () => focusLookup("name")));
            results.push(lookupAction(t("Popraw kod"), () => focusLookup("gtin", value)));
        }
        if (type === "gtin") {
            for (const assignment of result.assignments || []) {
                if (result.local_candidates.some(candidate => candidate.id === assignment.id)) continue;
                results.push(node("p", "hint", t("Kod zapisany także przy {0} · {1}", assignment.title, assignment.platform || t("bez platformy"))));
                results.push(lookupAction(t("Odłącz kod od {0}", assignment.title), () => removeAssignment(assignment, value)));
            }
        }
        if (body.platform && !result.local_candidates.length && !result.candidates.length) {
            results.push(lookupAction(t("Szukaj na wszystkich platformach"), () => {
                $("lookup-platform").value = "";
                lookup(online);
            }));
        }
        if (result.sources.length) {
            const details = node("details", "advanced");
            const links = sourceList(result.sources);
            if (links.childElementCount) {
                details.append(node("summary", "", t("Źródła wyszukiwania (") + links.childElementCount + ")"), links);
                results.push(details);
            }
        }
        $("lookup-results").replaceChildren(...results);
        if (result.warnings.length) notice("form-message", result.warnings.map(warning => t(warning)).join(" "));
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
    for (const id of ["save-item", "save-next", "delete-item", "copy-item", "cancel-editor", "close-editor",
        "choose-own-photo", "remove-own-photo", "save-draft"]) $(id).disabled = value;
}

async function confirmAssignment(candidate, result, gtin) {
    const conflicts = (result.assignments || []).filter(entry => entry.id !== candidate.id);
    const releases = conflicts.map(entry => t("{0} ({1} posiadanych)", entry.title, entry.owned_count)).join(", ");
    const question = conflicts.length
        ? t("Przenieść kod {0} do wydania {1}? Kod zostanie odłączony od: {2}.", gtin, candidate.title, releases)
        : t("Potwierdzić kod {0} dla wydania {1}?", gtin, candidate.title);
    if (!window.confirm(question)) return;
    try {
        await api(`/api/products/${candidate.id}/gtin`, {method: "POST",
            body: {gtin, replace_product_ids: conflicts.map(entry => entry.id)}});
        await lookup(false);
        await loadCollection();
    } catch (error) {
        notice("form-message", error.message);
    }
}

async function removeAssignment(candidate, gtin) {
    if (!window.confirm(t("Odłączyć kod {0} od wydania {1}? Zmiana dotyczy wszystkich jego kopii.", gtin, candidate.title))) return;
    try {
        await api(`/api/products/${candidate.id}/gtin/${gtin}`, {method: "DELETE"});
        await lookup(false);
        await loadCollection();
    } catch (error) {
        notice("form-message", error.message);
    }
}

function syncManual() {
    form.elements.namedItem("has_manual").disabled = form.elements.namedItem("manual_not_applicable").checked;
}

async function loadDrafts() {
    try {
        drafts = await api("/api/drafts");
        $("draft-panel").hidden = view !== "review" || !drafts.length;
        $("draft-summary").textContent = t("Szkice ({0})", drafts.length);
        $("draft-list").replaceChildren(...drafts.map(draft => {
            const row = node("div", "lookup-actions");
            if (draft.has_photo) {
                const image = node("img", "draft-preview");
                image.src = `/api/drafts/${draft.id}/photo`;
                image.alt = t("Wycinek kodu kreskowego");
                row.append(image);
            }
            row.append(lookupAction([draft.gtin, draft.title, draft.platform].filter(Boolean).join(" · "), () => resumeDraft(draft)),
                lookupAction(t("Usuń szkic"), async () => {
                    if (!window.confirm(t("Usunąć szkic z kodem {0}?", draft.gtin))) return;
                    try {
                        await api(`/api/drafts/${draft.id}`, {method: "DELETE"});
                        await loadDrafts();
                    } catch (error) { notice("page-message", error.message); }
                }));
            return row;
        }));
    } catch (error) {
        notice("page-message", error.message);
    }
}

function resumeDraft(draft) {
    openNew();
    draftId = draft.id;
    if (draft.title) form.elements.namedItem("title").value = draft.title;
    $("lookup-platform").value = draft.platform || "";
    if (draft.platform) form.elements.namedItem("platform").value = draft.platform;
    selectedSnapshot = releaseSignature();
    focusLookup("gtin", draft.gtin);
    lookup(false);
}

function selectScannedIdentifier(code) {
    if (editingId === null || saving || !canBindBarcode()) return;
    const results = $("existing-results");
    const rows = [...$("identifiers").children];
    const existing = rows.find(row => isGtin(row.querySelector("select").value)
        && gtinKey(row.querySelector("input").value.trim()) === gtinKey(code));
    if (existing) {
        existing.querySelector('input[type="checkbox"]').checked = true;
    } else {
        if (rows.length >= 30) {
            results.textContent = t("Osiągnięto limit 30 identyfikatorów.");
            return;
        }
        addIdentifier({type: "gtin", value: code, verified: true});
    }
    results.textContent = t("Wybrano ") + code + t(". Zapisz zmiany, aby przypisać kod do wydania.");
}

async function scanExisting(file) {
    if (!file || editingId === null || saving || !canBindBarcode()) return;
    const results = $("existing-results");
    if (file.size > MAX_PHOTO_BYTES) {
        results.textContent = t("Zdjęcie może mieć maksymalnie 12 MB.");
        return;
    }
    const epoch = editorEpoch;
    const body = new FormData();
    body.append("images", file);
    $("scan-existing").disabled = true;
    results.textContent = t("Odczytywanie EAN/UPC…");
    try {
        const {codes} = await api("/api/scan-barcodes", {method: "POST", body});
        if (epoch !== editorEpoch || !canBindBarcode()) return;
        results.replaceChildren(node("p", "hint", codes.length
            ? t("Porównaj cyfry z opakowaniem i wybierz właściwy kod.")
            : t("Nie odczytano kodu. Spróbuj ponownie lub wybierz „+ Dodaj kod”.")));
        for (const code of codes) {
            const choice = lookupAction(t("Przypisz ") + code.value, () => selectScannedIdentifier(code.value));
            if (code.preview) {
                const image = node("img", "draft-preview");
                image.src = "data:image/jpeg;base64," + code.preview;
                image.alt = t("Wycinek kodu");
                choice.prepend(image);
            }
            if (code.conflict) choice.append(t(" · rozbieżne odczyty"));
            results.append(choice);
        }
    } catch (error) {
        if (epoch === editorEpoch) results.textContent = error.message;
    } finally {
        if (epoch === editorEpoch) $("scan-existing").disabled = false;
    }
}

function renderItemArt(detail) {
    const image = thumbnail({...detail.product, image_url: detail.image_url});
    $("item-art-preview").replaceChildren(image);
    $("remove-own-photo").hidden = !detail.has_photo;
    $("find-cover").hidden = detail.product.kind !== "game";
}

async function updateOwnPhoto(file) {
    if (editingId === null || saving) return;
    const body = file ? new FormData() : undefined;
    if (file) body.append("image", file);
    setSaving(true);
    try {
        const detail = await api(`/api/collection/${editingId}/photo`, {method: file ? "POST" : "DELETE", body});
        renderItemArt(detail);
        await loadCollection();
    } catch (error) {
        notice("form-message", error.message);
    } finally {
        setSaving(false);
    }
}

async function findCover() {
    if (editingId === null) return;
    const epoch = editorEpoch;
    const product = originalDetail.product;
    $("cover-results").replaceChildren(node("p", "hint", t("Szukanie okładki…")));
    $("find-cover").disabled = true;
    try {
        const requests = [api("/api/collection/" + editingId + "/cover", {method: "POST", body: {}})];
        if (originalDetail.igdb_available) {
            requests.push(api("/api/lookup", {method: "POST", body: {name: product.title, platform: product.platform || "", online: true}}));
        }
        const [catalog, online] = await Promise.allSettled(requests);
        if (epoch !== editorEpoch) return;
        const covers = [];
        if (catalog.value?.cover_path) covers.push({...product, cover_path: catalog.value.cover_path});
        for (const candidate of online?.value?.candidates || []) {
            if (candidate.cover_path && !covers.some(c => c.cover_path === candidate.cover_path)) covers.push(candidate);
        }
        $("cover-results").replaceChildren(...covers.map(candidate => {
            const host = new URL(candidate.cover_path, location.origin).hostname;
            const button = lookupAction([candidate.title, candidate.platform, candidate.edition, host].filter(Boolean).join(" · "), () => {
                setFormFields(["cover_path", "igdb_id"], candidate);
                $("item-art-preview").replaceChildren(thumbnail({...candidate, image_url: candidate.cover_path}));
                notice("form-message", t("Zapisz zmiany, aby ustawić okładkę wydania. Własne zdjęcia mają pierwszeństwo."), true);
            });
            button.className = "candidate";
            button.prepend(thumbnail({...candidate, image_url: candidate.cover_path}));
            return button;
        }));
        if (!covers.length) {
            const states = {unavailable: t("Katalog okładek jest niedostępny."), unsupported: t("Brak obsługi tej platformy w katalogu.")};
            const reason = catalog.reason?.message || states[catalog.value?.state] || t("Brak okładki dla tego wydania.");
            $("cover-results").append(node("p", "hint", reason));
        }
    } catch (error) {
        if (epoch === editorEpoch) $("cover-results").replaceChildren(node("p", "hint", error.message));
    } finally {
        if (epoch === editorEpoch) $("find-cover").disabled = false;
    }
}

form.addEventListener("submit", async event => {
    event.preventDefault();
    if (saving) return;
    if (editingId === null && step < 3) {
        advanceStep();
        return;
    }
    notice("form-message");
    let payload;
    try {
        const item = readItem();
        if (existingProductId !== null) {
            payload = {item, product_id: existingProductId};
            if (activeGtin && $("confirm-gtin").checked && canBindBarcode()) payload.confirmed_gtin = activeGtin;
        } else {
            const product = readFields(productFields);
            const identifiers = readIdentifiers();
            if (editingId === null && activeGtin && $("confirm-gtin").checked && canBindBarcode()) {
                const existing = identifiers.find(identifier => isGtin(identifier.type) && gtinKey(identifier.value) === gtinKey(activeGtin));
                if (existing) existing.verified = true;
                else identifiers.push({type: "gtin", value: activeGtin, verified: true});
            }
            if (editingId !== null) {
                payload = {item};
                const changes = Object.fromEntries(productFields.filter(field =>
                    (originalDetail.product[field] ?? null) !== product[field]).map(field => [field, product[field]]));
                const productChanged = Object.keys(changes).length > 0;
                const identifiersChanged = JSON.stringify(mapIdentifiers(originalDetail.identifiers)) !== JSON.stringify(identifiers);
                if ((productChanged || identifiersChanged) && !window.confirm(t("Zmiana dotyczy wydania i wszystkich jego egzemplarzy. Zapisać?"))) return;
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
    if (editingId === null && draftId !== null) payload.draft_id = draftId;
    const saveNext = event.submitter?.id === "save-next";
    cancelLookup();
    cancelPhoto();
    setSaving(true);
    try {
        await api(editingId === null ? "/api/collection" : `/api/collection/${editingId}`, {method: editingId === null ? "POST" : "PATCH", body: payload});
        setSaving(false);
        hideEditor();
        if (saveNext) {
            openNew();
            $("take-photo").focus();
        }
        await Promise.all([loadCollection(), loadDrafts()]);
    } catch (error) {
        notice("form-message", error.message);
    } finally {
        setSaving(false);
    }
});

$("delete-item").addEventListener("click", async () => {
    if (editingId === null || !window.confirm(t("Usunąć ten egzemplarz? Wydanie pozostanie w lokalnym katalogu."))) return;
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

$("start-scan").addEventListener("click", openNew);
$("step-next").addEventListener("click", advanceStep);
$("step-back").addEventListener("click", () => {
    if (saving) return;
    notice("form-message");
    showStep(step - 1);
});
form.addEventListener("invalid", event => {
    if (editingId === null && event.target.closest("#release-step")) showStep(2);
    const section = event.target.closest("details");
    if (section) section.open = true;
}, true);
$("open-settings").addEventListener("click", () => $("settings").showModal());
$("start-name").addEventListener("click", () => focusLookup("name"));
$("start-model").addEventListener("click", () => focusLookup("model_code"));
$("correct-gtin").addEventListener("click", () => focusLookup("gtin", activeGtin));
$("remove-gtin").addEventListener("click", () => {
    activeGtin = recognizedCode = barcodePreview = draftId = null;
    $("confirm-gtin").checked = false;
    $("photo-progress").textContent = "";
    renderActiveGtin();
    focusLookup("gtin");
});
$("save-draft").addEventListener("click", async () => {
    if (!activeGtin || saving) return;
    const fields = readFields(productFields);
    setSaving(true);
    try {
        await api("/api/drafts", {method: "POST", body: {gtin: activeGtin, title: fields.title, platform: fields.platform,
            preview: $("draft-preview").checked ? barcodePreview : null}});
        setSaving(false);
        hideEditor();
        await loadDrafts();
        switchView("review");
        $("draft-panel").open = true;
    } catch (error) { notice("form-message", error.message); }
    finally { setSaving(false); }
});
form.elements.namedItem("from_bundle").addEventListener("change", renderActiveGtin);
form.elements.namedItem("barcode_not_applicable").addEventListener("change", renderActiveGtin);
form.elements.namedItem("manual_not_applicable").addEventListener("change", syncManual);
for (const name of ["title", "kind", "platform", "edition", "region", "packaging_language", "model_code"]) {
    form.elements.namedItem(name).addEventListener("input", () => { $("confirm-gtin").checked = false; });
}
$("own-item").addEventListener("click", () => {
    form.elements.namedItem("status").value = "owned";
    syncWishlistLinks();
    form.elements.namedItem("purchase_date").focus();
});
$("choose-own-photo").addEventListener("click", () => $("own-photo-input").click());
$("own-photo-input").addEventListener("change", event => {
    const file = event.target.files[0];
    if (file) updateOwnPhoto(file);
    event.target.value = "";
});
$("remove-own-photo").addEventListener("click", () => updateOwnPhoto());
$("find-cover").addEventListener("click", findCover);
$("scan-existing").addEventListener("click", () => $("existing-photo").click());
$("existing-photo").addEventListener("change", event => {
    scanExisting(event.target.files[0]);
    event.target.value = "";
});
$("add-item").addEventListener("click", () => {
    openNew();
    showStep(2);
    form.elements.namedItem("title").focus();
});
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
bindFilters(renderCollection);
$("filter-status").addEventListener("change", renderCollection);
$("filter-review").addEventListener("change", renderCollection);
for (const button of document.querySelectorAll("[data-view]")) {
    button.addEventListener("click", () => switchView(button.dataset.view));
}

loadCollection();
loadDrafts();
