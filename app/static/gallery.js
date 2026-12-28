"use strict";

async function loadGallery() {
    const wishlist = location.pathname === "/wishlist";
    const current = wishlist ? "/wishlist" : "/";
    document.querySelector(`.gallery-header nav a[href="${current}"]`).setAttribute("aria-current", "page");
    if (wishlist) {
        document.title = "GameVault | Lista życzeń";
        $("collection-heading").textContent = "Lista życzeń";
        $("filter-query").setAttribute("aria-label", "Szukaj na liście życzeń");
        $("copy-wishlist").hidden = false;
        $("filter-language").hidden = $("filter-offers").hidden = false;
    }
    try {
        const path = wishlist ? "/api/gallery?status=wishlist" : "/api/gallery";
        const response = await fetch(path, {credentials: "omit", cache: "no-store"});
        if (!response.ok) throw new Error("Nie udało się pobrać kolekcji.");
        const items = await response.json();
        updateFilters(items);

        function render() {
            const query = $("filter-query").value.trim().toLocaleLowerCase("pl");
            const platform = $("filter-platform").value;
            const kind = selectedKind();
            const matches = items.filter(item =>
                (!kind || item.kind === kind) &&
                (!platform || item.platform === platform) &&
                matchesPackaging(item) && matchesOffers(item.wishlist_links?.length || 0) &&
                [item.title, item.platform].some(value => value?.toLocaleLowerCase("pl").includes(query))
            );
            $("collection").replaceChildren(...matches.map(item => {
                const {card, info} = collectionCard(item, kindNames[item.kind]);
                if (item.packaging_language) {
                    info.append(node("span", "card-meta", `Język opakowania: ${item.packaging_language}`));
                }
                for (const [index, address] of (item.wishlist_links || []).entries()) {
                    let url;
                    try { url = new URL(address); } catch { continue; }
                    if (!["http:", "https:"].includes(url.protocol)) continue;
                    const link = node("a", "", `Oferta ${index + 1} · ${url.hostname}`);
                    link.href = url.href;
                    link.target = "_blank";
                    link.rel = "noopener noreferrer";
                    info.append(link);
                }
                return card;
            }));
            $("result-count").textContent = `Wyniki: ${matches.length} z ${items.length}`;
            $("empty-state").hidden = matches.length > 0;
            $("empty-title").textContent = items.length ? "Brak wyników" :
                (wishlist ? "Lista życzeń jest pusta" : "Kolekcja jest pusta");
            $("empty-text").textContent = items.length ? "Zmień filtry lub wpisz inną nazwę." : "";
        }

        bindFilters(render);
        render();
    } catch {
        notice("page-message", wishlist ? "Nie udało się wczytać listy życzeń." : "Nie udało się wczytać kolekcji.");
        const retry = node("button", "secondary", "Spróbuj ponownie");
        retry.addEventListener("click", () => location.reload());
        $("collection").replaceChildren(retry);
    } finally {
        $("collection").setAttribute("aria-busy", "false");
    }
}

loadGallery();
