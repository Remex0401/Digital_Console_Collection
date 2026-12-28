"use strict";

const $ = id => document.getElementById(id);

const kindNames = {game: "Gra", console: "Konsola", accessory: "Akcesorium", bundle: "Zestaw"};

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

function collectionCard(item, metadata, onEdit) {
    const card = node(onEdit ? "button" : "article", "item-card");
    if (onEdit) {
        card.type = "button";
        card.setAttribute("aria-label", `Edytuj ${item.title}`);
        card.addEventListener("click", onEdit);
    }
    const art = thumbnail(item);
    if (item.platform) art.append(node("span", "platform-tag", item.platform));
    const info = node("div", "card-info");
    info.append(node("strong", "card-title", item.title), node("span", "card-meta", metadata));
    card.append(art, info);
    return {card, info};
}

function updatePlatforms(items) {
    const platform = $("filter-platform");
    const previous = platform.value;
    const platforms = [...new Set(items.map(item => item.platform).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pl"));
    platform.replaceChildren(new Option("Platforma", ""), ...platforms.map(value => new Option(value, value)));
    if (platforms.includes(previous)) platform.value = previous;
}

function bindFilters(render) {
    $("filter-query").addEventListener("input", render);
    $("filter-platform").addEventListener("change", render);
    for (const button of document.querySelectorAll("[data-kind]")) {
        button.addEventListener("click", () => {
            for (const option of document.querySelectorAll("[data-kind]")) {
                option.setAttribute("aria-pressed", String(option === button));
            }
            render();
        });
    }
    $("open-about").addEventListener("click", () => $("about").showModal());
}

function selectedKind() {
    return document.querySelector("[data-kind][aria-pressed=true]").dataset.kind;
}

$("copy-wishlist").addEventListener("click", async () => {
    const url = new URL("/wishlist", location.origin).href;
    try {
        await navigator.clipboard.writeText(url);
        notice("page-message", "Skopiowano publiczny link do listy życzeń.", true);
    } catch {
        window.prompt("Skopiuj publiczny link do listy życzeń", url);
    }
});
