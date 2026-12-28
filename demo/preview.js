"use strict";

// Fictional releases. Keep artwork inline so the gallery works offline.
const games = [
    {
        title: "Amber Trail", kind: "game", platform: "Nintendo Switch",
        image_url: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" font-family="Arial, sans-serif" viewBox="0 0 300 400" aria-hidden="true">
          <defs>
            <linearGradient id="dawn" x2="0" y2="1"><stop stop-color="#f6ba65"/><stop offset="1" stop-color="#fff4b7"/></linearGradient>
            <path id="pine" d="M0 0L-19 42H-11L-28 73H-18L-35 104H-4V130H4V104H35L18 73H28L11 42H19Z"/>
          </defs>
          <rect width="300" height="400" fill="url(#dawn)"/>
          <circle cx="123" cy="170" r="69" fill="#fff5c3"/>
          <path d="M0 189L43 143 84 171 127 129 192 188 230 147 300 184V400H0Z" fill="#e78048"/>
          <path d="M0 220Q35 162 140 218T300 196V400H0Z" fill="#70ab82"/>
          <path d="M0 215Q70 255 154 229T300 218V400H0Z" fill="#357e69"/>
          <path d="M0 290Q120 235 300 255V400H0Z" fill="#1e5653"/>
          <path d="M84 400Q217 330 96 303T166 249Q28 273 125 287T233 400Z" fill="#ffd580"/>
          <g fill="#123e3c">
            <use href="#pine" transform="translate(22 106) scale(1.7)"/>
            <use href="#pine" transform="translate(72 183) scale(.8)"/>
            <use href="#pine" transform="translate(250 108) scale(1.45)"/>
            <use href="#pine" transform="translate(299 65) scale(2.4)"/>
            <path d="M0 289Q100 295 142 349L81 400H0ZM190 400Q199 302 300 302V400Z"/>
          </g>
          <path d="M102 154Q109 149 113 157Q116 150 125 150M133 143Q140 140 143 146Q146 139 152 140" stroke="#16352f" stroke-width="2" fill="none"/>
          <g text-anchor="middle" fill="#173e39" font-family="Georgia, serif" font-weight="bold">
            <text x="150" y="66" font-size="51" letter-spacing="-2">Amber</text>
            <text x="150" y="103" font-size="35" letter-spacing="5">TRAIL</text>
          </g>
        </svg>`),
    },
    {
        title: "Apex Afterglow", kind: "game", platform: "PS2",
        image_url: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" font-family="Arial, sans-serif" viewBox="0 0 300 400" aria-hidden="true">
          <defs>
            <linearGradient id="sunset" x2="0" y2="1">
              <stop stop-color="#251651"/><stop offset=".4" stop-color="#a53376"/>
              <stop offset=".67" stop-color="#ff784c"/><stop offset="1" stop-color="#301540"/>
            </linearGradient>
            <linearGradient id="sun" x2="0" y2="1"><stop stop-color="#fff5a2"/><stop offset="1" stop-color="#ff5555"/></linearGradient>
          </defs>
          <rect width="300" height="400" fill="url(#sunset)"/>
          <circle cx="189" cy="205" r="80" fill="url(#sun)"/>
          <path d="M0 166H300M0 178H300M0 191H300M0 206H300M0 222H300" stroke="#c3386f" stroke-width="3"/>
          <path fill="#642561" d="M0 190L28 205 62 183 100 233 131 212 162 236 191 225 212 231 280 176 300 185V300H0Z"/>
          <path fill="#20183f" d="M0 171L36 210 59 200 95 243 171 247 238 228 300 195V400H0Z"/>
          <path fill="#63317f" d="M0 306Q278 244 156 245Q300 243 55 400H0Z"/>
          <path fill="none" stroke="#ff516c" stroke-width="5" d="M15 400Q259 252 181 246M137 400Q285 246 175 246"/>
          <path stroke="#fddcb1" stroke-width="3" d="M20 362L88 321M117 302L139 290M152 282L163 276"/>
          <g transform="translate(152 297) skewX(-14)">
            <path d="M0 55V10L12 3 26-21H94L111 3 120 10V55H98V45H22V55Z" fill="#100f28"/>
            <path d="M18 1L30-16H90L103 1Z" fill="#574088"/>
            <path d="M0 10H120L112 16H8Z" fill="#ff4164"/>
            <path d="M8 22H42M78 22H112" stroke="#ffc687" stroke-width="6"/>
          </g>
          <g transform="skewX(-11)" fill="#fff5df" font-weight="900">
            <text x="40" y="68" font-size="54" letter-spacing="-3">APEX</text>
            <text x="45" y="109" font-size="40" textLength="250" lengthAdjust="spacingAndGlyphs" letter-spacing="-2">AFTERGLOW</text>
          </g>
        </svg>`),
    },
    {
        title: "Orbital Echo", kind: "game", platform: "PS4",
        image_url: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" font-family="Arial, sans-serif" viewBox="0 0 300 400" aria-hidden="true">
          <defs>
            <linearGradient id="space" x2="0" y2="1">
              <stop stop-color="#081826"/><stop offset=".58" stop-color="#195979"/><stop offset="1" stop-color="#80ebde"/>
            </linearGradient>
            <linearGradient id="ice" x1="0" x2=".95" y2=".3">
              <stop stop-color="#fffadf"/><stop offset=".55" stop-color="#7cd5d7"/><stop offset="1" stop-color="#3988a9"/>
            </linearGradient>
            <pattern id="stars" width="79" height="93" patternUnits="userSpaceOnUse" fill="white">
              <circle cx="7" cy="12" r="1"/><circle cx="46" cy="31" r=".6"/><circle cx="22" cy="71" r=".7"/>
              <circle cx="37" cy="52" r=".5"/><circle cx="68" cy="88" r="1.1"/>
            </pattern>
          </defs>
          <rect width="300" height="400" fill="url(#space)"/>
          <rect width="300" height="300" fill="url(#stars)"/>
          <circle cx="148" cy="198" r="90" fill="url(#ice)"/>
          <path d="M-50 282Q103 260 360 96" fill="none" stroke="#092644" stroke-width="24" opacity=".36"/>
          <g transform="rotate(-24 148 198)" fill="none" stroke="#dbfff6">
            <ellipse cx="149" cy="198" rx="186" ry="15" stroke-width="4"/>
            <ellipse cx="149" cy="198" rx="209" ry="21"/>
          </g>
          <circle cx="84" cy="152" r="14" fill="#12364d"/>
          <path fill="#154361" d="M0 300L45 236 84 289 123 274 171 300 209 263 249 235 300 198V400H0Z"/>
          <path fill="#081826" d="M0 257L47 285 55 279 150 328 192 306 237 298 300 259V400H0Z"/>
          <path d="M143 332L146 309V294Q151 287 156 294V309L160 332H154L151 315 148 332Z" fill="#ff8758"/>
          <circle cx="151" cy="286" r="5" fill="#ffd7a6"/>
          <g fill="#e1fff8" text-anchor="middle">
            <text x="155" y="58" font-size="32" letter-spacing="9">ORBITAL</text>
            <text x="155" y="87" font-size="16" letter-spacing="12">ECHO</text>
          </g>
        </svg>`),
    },
];

const isWishlist = new URLSearchParams(location.search).get("view") === "wishlist";
const items = isWishlist ? [
    {...games.find(game => game.title === "Amber Trail"), platform: "PS4", packaging_language: "Polski"},
    {...games.find(game => game.title === "Orbital Echo"), platform: "Nintendo Switch", packaging_language: "Angielski"},
] : games;

function renderDemo() {
    const search = $("filter-query");
    const query = search.value.trim().toLocaleLowerCase(locale);
    const platform = $("filter-platform").value;
    const kind = selectedKind();
    const matches = items.filter(item =>
        (!kind || item.kind === kind) &&
        (!platform || item.platform === platform) &&
        matchesPackaging(item) && matchesOffers(0) &&
        [item.title, item.platform].some(value => value.toLocaleLowerCase(locale).includes(query))
    );
    $("collection").replaceChildren(...matches.map(item => {
        const {card, info} = collectionCard(item, kindNames[item.kind]);
        if (item.packaging_language) {
            info.append(node("span", "card-meta", t("Język opakowania: {0}", preset(item.packaging_language, packagingLanguages))));
        }
        return card;
    }));
    $("collection").setAttribute("aria-busy", "false");
    $("result-count").textContent = t("Wyniki: {0} z {1}", matches.length, items.length);
    $("empty-state").hidden = matches.length > 0;
    $("empty-title").textContent = t("Brak wyników");
    $("empty-text").textContent = t("Zmień filtry lub wpisz inną nazwę.");
}

function initDemo() {
    document.title = (isWishlist ? t("GameVault | Lista życzeń") : t("GameVault | Kolekcja")) + " · Demo";
    for (const link of document.querySelectorAll(".gallery-header nav a")) {
        if (link.search === (isWishlist ? "?view=wishlist" : "?view=collection")) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
    }
    $("collection-heading").textContent = t(isWishlist ? "Lista życzeń" : "Moja kolekcja");
    $("filter-query").setAttribute("aria-label", t(isWishlist ? "Szukaj na liście życzeń" : "Szukaj w kolekcji"));
    $("copy-wishlist").hidden = !isWishlist || location.protocol === "file:";
    $("filter-language").hidden = $("filter-offers").hidden = !isWishlist;
    updateFilters(items);
    bindFilters(renderDemo);
    renderDemo();
}

initDemo();
