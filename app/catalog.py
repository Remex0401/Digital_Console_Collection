"""Sources used by the regular product lookup without a language model."""

import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import httpx

from .artwork import igdb_cover
from .identifiers import gtin_in_text, normalize_gtin
from .lookup import PLATFORMS, LookupInput, canonical_platform, identifier_source, normalized, platform_in_text, search, title_key


MODELS = {
    "SCPH7502": ("SCPH-7502", "PlayStation", "console", "PS1",
                 "https://manualmachine.com/sony/scph7502/14503476-instruction-manual/"),
    "CECH2004A": ("CECH-2004A", "PlayStation 3 Slim", "console", "PS3",
                  "https://fc.darty.com/notices/PDF/35249/manuel_1.pdf#page=1"),
    "CECHZCM1E": ("CECH-ZCM1E", "PlayStation Move", "accessory", "PS3",
                  "https://www.playstation.com/content/dam/global_pdc/en/corporate/support/manuals/accessories/ps3-accessories/cech-zcm1e-ps-move/CECH-ZCM1E_PS%20Move_IM%24en.pdf"),
    "CFI1016A": ("CFI-1016A", "PlayStation 5", "console", "PS5",
                 "https://www.playstation.com/en-gb/legal/ecodesign/"),
    "CUH2016B": ("CUH-2016B", "PlayStation 4 Slim", "console", "PS4",
                  "https://konsolowo.pl/222-cuh-2016"),
    "CUHZDC1": ("CUH-ZDC1", "Stacja ładująca DUALSHOCK 4", "accessory", "PS4",
                 "https://www.playstation.com/en-cy/legal/ecodesign/"),
}
GAME_BARCODES = {
    "00711719243168": (
        {"title": "Beyond: Two Souls", "platform": "PS3"},
        {"title": "CeX — Beyond: Two Souls", "url": "https://pl.webuy.com/product-detail/?id=711719243168"},
    ),
    "05030917086922": (
        {"title": "Call of Duty: Black Ops", "platform": "PS3", "region": "Polska", "disc_code": "BLES-01034"},
        {"title": "SerialStation — Call of Duty: Black Ops (BLES-01034)",
         "url": "https://serialstation.com/releases/29d3e178-1c75-4639-8724-a6d5a60c5f20"},
    ),
}


def model_reference(code: str):
    row = MODELS.get("".join(c for c in code.upper() if c.isalnum()))
    if row is None:
        return None
    model, title, kind, platform, url = row
    return {
        "title": title, "kind": kind, "platform": platform, "manufacturer": "Sony",
        "model_code": model, "status": "exact", "source_ids": [1],
    }, {"id": 1, "url": url, "title": f"Dokumentacja i dane modelu {model}"}


def barcode_reference(code: str):
    row = GAME_BARCODES.get(normalize_gtin(code))
    if row is None:
        return None
    product, source = row
    return {
        **product, "kind": "game", "status": "exact", "source_ids": [1],
    }, {"id": 1, **source}


def barcode_product_candidates(request, sources):
    """Offer editable candidates from individual product pages with explicit code evidence."""
    expected = normalize_gtin(request.gtin)
    candidates = {}
    for source in sources:
        url = urlsplit(source["url"])
        title = source["title"].strip()
        if (url.hostname == "webuy.com" or (url.hostname or "").endswith(".webuy.com")) and url.path.rstrip("/") == "/product-detail":
            product_id = parse_qs(url.query).get("id", [])
            if len(product_id) != 1 or not gtin_in_text(expected, product_id[0]) or not product_id[0].isdigit():
                continue
            title = re.split(r"\s+[–—-]\s+CeX\b", title, maxsplit=1, flags=re.I)[0].strip()
        elif not (re.match(r"^/(?:produkt|product|products|itm|item)/[^/]+", url.path, re.I)
                  and identifier_source(request, source)
                  and any(gtin_in_text(expected, text) for text in
                          re.findall(r"\b(?:ean(?:-13)?|upc(?:-a)?|gtin)\b[\s():/-]*([0-9]{8,14})(?!\d)",
                                     source["snippet"], re.I))):
            continue
        if not title_key(title) or re.match(r"^(?:CeX|Kup|Buy|Search)$", title, re.I):
            continue
        excerpt = f'{title} {source["snippet"]}'
        platforms = [platform for platform in PLATFORMS if platform_in_text(platform, excerpt)]
        if request.platform and platforms and request.platform not in platforms:
            continue
        platform = request.platform if request.platform in platforms else platforms[0] if len(platforms) == 1 else None
        key = (title_key(title), platform)
        if key in candidates:
            candidates[key]["source_ids"].append(source["id"])
        else:
            candidates[key] = {"title": title[:200], "kind": None, "platform": platform,
                               "status": "probable", "source_ids": [source["id"]]}
    return list(candidates.values())


def upc_items(client, gtin):
    response = client.get("https://api.upcitemdb.com/prod/trial/lookup", params={"upc": gtin})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("code") != "OK" or not isinstance(payload.get("items"), list):
        raise ValueError("Invalid UPCitemdb response")
    items = payload["items"]
    expected = normalize_gtin(gtin)
    candidates = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        aliases = {code.zfill(14) for key in ("ean", "upc", "gtin")
                   if isinstance(code := item.get(key), str) and code.isascii() and code.isdecimal()
                   and len(code) in (8, 12, 13, 14)}
        if expected not in aliases or not isinstance(title, str) or not title.strip() or title_key(title) in seen:
            continue
        seen.add(title_key(title))
        brand = item.get("brand")
        candidates.append({"title": title.strip()[:200], "kind": None, "platform": None,
                           "manufacturer": brand.strip()[:160] if isinstance(brand, str) and brand.strip() else None,
                           "status": "probable", "source_ids": [1]})
    return candidates, bool(items)


def igdb_games(client, request, client_id, token):
    fields = "id,name,url,cover.image_id,platforms.name,version_title,first_release_date,involved_companies.publisher,involved_companies.company.name"
    games = []
    for name in dict.fromkeys((normalized(request.name), title_key(request.name))):
        if not name:
            continue
        response = client.post("https://api.igdb.com/v4/games", headers={
            "Client-ID": client_id, "Authorization": f"Bearer {token}",
        }, content=f"fields {fields}; search {json.dumps(name, ensure_ascii=False)}; limit 20;")
        response.raise_for_status()
        batch = response.json()
        if not isinstance(batch, list):
            raise ValueError("Invalid IGDB response")
        games.extend(batch)
    results = {}
    for game in games:
        title = game.get("name")
        if not isinstance(title, str) or not title.strip() or type(game.get("id")) is not int:
            continue
        key = title_key(request.name)
        if f" {key} " not in f" {title_key(title)} " and f" {title_key(title)} " not in f" {key} ":
            continue
        platforms = [canonical_platform(p["name"]) for p in game.get("platforms", []) if isinstance(p.get("name"), str)]
        for platform in dict.fromkeys(platforms or [None]):
            if request.platform and platform != request.platform:
                continue
            timestamp = game.get("first_release_date")
            year = datetime.fromtimestamp(timestamp, timezone.utc).year if type(timestamp) is int and 0 <= timestamp < 4133980800 else None
            publisher = next((company["company"]["name"][:160] for company in game.get("involved_companies", [])
                              if company.get("publisher") and isinstance(company.get("company", {}).get("name"), str)), None)
            edition = game.get("version_title")
            cover = game.get("cover")
            results[(game["id"], platform)] = ({
                "title": title[:200], "kind": "game", "platform": platform,
                "edition": edition[:160] if isinstance(edition, str) and edition else None,
                "release_year": year, "publisher": publisher, "igdb_id": game["id"], "status": "probable",
                "cover_path": igdb_cover(cover.get("image_id")) if isinstance(cover, dict) else None,
            }, {"title": f"IGDB — {title}", "url": game.get("url") or "https://www.igdb.com/"})
    return list(results.values())[:12]


def catalog_lookup(client: httpx.Client, request: LookupInput) -> dict:
    """Keep record matches, discovery links and outages distinct."""
    candidates, sources, checks = [], [], []

    def run(source, kind, operation):
        try:
            results, state = operation()
            checks.append({"source": source, "kind": kind, "state": state})
            return results
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError) as error:
            check = {"source": source, "kind": kind, "state": "unavailable"}
            if isinstance(error, httpx.HTTPStatusError):
                check["http_status"] = error.response.status_code
            checks.append(check)
            return []

    if request.gtin and os.getenv("UPCITEMDB_ENABLED") == "1":
        def find_upc():
            items, has_records = upc_items(client, request.gtin)
            return items, "results" if items else "unresolved" if has_records else "not_found"

        candidates = run("UPCitemdb", "database", find_upc)
        if candidates:
            sources.append({"id": 1, "title": "UPCitemdb", "url": f"https://www.upcitemdb.com/upc/{request.gtin}"})
    client_id, token = os.getenv("IGDB_CLIENT_ID"), os.getenv("IGDB_ACCESS_TOKEN")
    if request.name and not (request.gtin or request.model_code or request.disc_code) and client_id and token:
        def find_games():
            games = igdb_games(client, request, client_id, token)
            return games, "results" if games else "not_found"

        for candidate, source in run("IGDB", "database", find_games):
            source_id = len(sources) + 1
            candidates.append(dict(candidate, source_ids=[source_id]))
            sources.append(dict(source, id=source_id))

    searxng = os.getenv("SEARXNG_URL")
    if not candidates and searxng:
        queries = LookupInput(gtin=request.gtin).search_queries() if request.gtin else request.search_queries()
        for query in queries:
            def discover():
                issues = []
                links = search(client, searxng, query, issues=issues)
                state = "partial" if issues and links else "unavailable" if issues else "results" if links else "not_found"
                return links, state

            for source in run("SearXNG", "web", discover):
                if all(existing["url"] != source["url"] for existing in sources):
                    sources.append(dict(source, id=len(sources) + 1))

    if request.gtin and not candidates:
        candidates = barcode_product_candidates(request, sources)
    if request.name and not (request.gtin or request.model_code or request.disc_code) and not candidates:
        key = title_key(request.name)
        seen = set()
        for source in sources:
            title = source["title"].strip()
            excerpt = f'{source["title"]} {source["snippet"]}'
            url = urlsplit(source["url"])
            if (url.hostname in {"www.youtube.com", "youtube.com", "youtu.be", "m.youtube.com"}
                    or re.match(r"^/(?:listing|kategoria|oferty|search)(?:/|$)", url.path, re.I)
                    or re.search(r"\b(?:cd[ -]key|gameplay|zagrajmy)\b", title, re.I)):
                continue
            if not key or f" {key} " not in f" {title_key(title)} ":
                continue
            platforms = [platform for platform in PLATFORMS if platform_in_text(platform, excerpt)]
            platform = request.platform if request.platform in platforms else platforms[0] if len(platforms) == 1 else None
            if request.platform and platform != request.platform:
                continue
            signature = (title_key(title), platform)
            if signature not in seen:
                seen.add(signature)
                candidates.append({"title": title[:200], "kind": "game", "platform": platform,
                                   "status": "probable", "source_ids": [source["id"]]})
    incompatible = request.gtin and request.platform and any(
        request.matches_identifier(source["snippet"]) and
        not platform_in_text(request.platform, f'{source["title"]} {source["snippet"]}') and
        any(platform_in_text(platform, source["title"]) for platform in PLATFORMS)
        for source in sources
    )
    failed = sum(check["state"] == "unavailable" for check in checks)
    if not checks or failed == len(checks):
        outcome = "unavailable"
    elif failed or any(check["state"] == "partial" for check in checks):
        outcome = "partial"
    elif incompatible or (request.gtin and len(candidates) > 1):
        outcome = "conflict"
    elif candidates or any(check["state"] == "unresolved" for check in checks):
        outcome = "unresolved"
    elif request.gtin and any(request.matches_identifier(f'{source["title"]} {source["snippet"]}') for source in sources):
        outcome = "unresolved"
    elif any(check["kind"] == "database" and check["state"] == "not_found" for check in checks):
        outcome = "not_found"
    else:
        outcome = "unresolved" if sources else "not_found"
    return {
        "status": "probable" if candidates else "unrecognized", "outcome": outcome,
        "candidates": candidates, "sources": sources, "checks": checks,
        "warnings": (["Wyszukiwanie online jest niedostępne."] if outcome == "unavailable" else
                     ["Źródło wskazuje inną platformę niż podana."] if incompatible else []),
    }
