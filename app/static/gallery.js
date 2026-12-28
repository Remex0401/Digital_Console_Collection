"use strict";

async function loadGallery() {
    const wishlist = location.pathname === "/wishlist";
    const current = wishlist ? "/wishlist" : "/";
    document.querySelector(`.gallery-header nav a[href="${current}"]`).setAttribute("aria-current", "page");
    if (wishlist) {
        document.title = t("GameVault | Lista życzeń");
        $("collection-heading").textContent = t("Lista życzeń");
        $("filter-query").setAttribute("aria-label", t("Szukaj na liście życzeń"));
        $("copy-wishlist").hidden = false;
        $("filter-language").hidden = $("filter-offers").hidden = false;
    }
    try {
        const path = wishlist ? "/api/gallery?status=wishlist" : "/api/gallery";
        const response = await fetch(path, {credentials: "omit", cache: "no-store"});
        if (!response.ok) throw new Error(t("Nie udało się pobrać kolekcji."));
        const items = await response.json();
        updateFilters(items);

        function render() {
            const query = $("filter-query").value.trim().toLocaleLowerCase(locale);
            const platform = $("filter-platform").value;
            const kind = selectedKind();
            const matches = items.filter(item =>
                (!kind || item.kind === kind) &&
                (!platform || item.platform === platform) &&
                matchesPackaging(item) && matchesOffers(item.wishlist_links?.length || 0) &&
                [item.title, item.platform].some(value => value?.toLocaleLowerCase(locale).includes(query))
            );
            $("collection").replaceChildren(...matches.map(item => {
                const {card, info} = collectionCard(item, kindNames[item.kind]);
                if (item.packaging_language) {
                    info.append(node("span", "card-meta", t("Język opakowania: {0}", preset(item.packaging_language, packagingLanguages))));
                }
                for (const [index, address] of (item.wishlist_links || []).entries()) {
                    let url;
                    try { url = new URL(address); } catch { continue; }
                    if (!["http:", "https:"].includes(url.protocol)) continue;
                    const link = node("a", "", t("Oferta {0} · {1}", index + 1, url.hostname));
                    link.href = url.href;
                    link.target = "_blank";
                    link.rel = "noopener noreferrer";
                    info.append(link);
                }
                return card;
            }));
            $("result-count").textContent = t("Wyniki: {0} z {1}", matches.length, items.length);
            $("empty-state").hidden = matches.length > 0;
            $("empty-title").textContent = items.length ? t("Brak wyników") :
                (wishlist ? t("Lista życzeń jest pusta") : t("Kolekcja jest pusta"));
            $("empty-text").textContent = items.length ? t("Zmień filtry lub wpisz inną nazwę.") : "";
        }

        bindFilters(render);
        render();
    } catch {
        notice("page-message", wishlist ? t("Nie udało się wczytać listy życzeń.") : t("Nie udało się wczytać kolekcji."));
        const retry = node("button", "secondary", t("Spróbuj ponownie"));
        retry.addEventListener("click", () => location.reload());
        $("collection").replaceChildren(retry);
    } finally {
        $("collection").setAttribute("aria-busy", "false");
    }
}

loadGallery();
