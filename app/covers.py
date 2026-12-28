"""Find catalogue covers using published platform indexes."""

import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import httpx

from .artwork import GAMETDB_IMAGE_HOST, LIBRETRO_IMAGE_HOST, is_catalog_cover
from .lookup import canonical_platform, title_key

LIBRETRO_REPOS = {
    "PS1": "Sony_-_PlayStation",
    "PS2": "Sony_-_PlayStation_2",
    "PS4": "Sony_-_PlayStation_4",
    "PSP": "Sony_-_PlayStation_Portable",
    "PS Vita": "Sony_-_PlayStation_Vita",
    "Wii": "Nintendo_-_Wii",
    "Wii U": "Nintendo_-_Wii_U",
    "Nintendo DS": "Nintendo_-_Nintendo_DS",
    "Nintendo 3DS": "Nintendo_-_Nintendo_3DS",
}
DISC_CODE = re.compile(r"B[CL][A-Z]{2}[0-9]{5}")
REGION_TAG = re.compile(
    r" \((Europe|USA|Japan|World|Asia|Korea|Australia|France|Germany|Spain|Italy|Poland)(?:, [^()]*)?\)", re.I
)
EXTRA_TAG = re.compile(
    r"\((?:beta|demo|proto(?:type)?|bonus disc|sample|disc (?:[2-9]|[0-9]{2,}))(?:[ )]|$)", re.I
)
TITLE_SUFFIX = re.compile(
    r"\s+(?:PL|Platinum|Essentials|\((?:PS[1-5]|PSP|PS Vita|Wii(?: U)?|Platinum|Essentials|"
    r"Collector['’]s Edition|Anniversary Edition)\))$",
    re.I,
)
SOURCE_ERRORS = (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError)


def cover_title_key(title):
    match = re.fullmatch(r"(.+), (The|An|A)", title, re.I)
    if match:
        title = f"{match[2]} {match[1]}"
    return title_key(title.replace("_", " "))


def get_index(client, url, **kwargs):
    response = client.get(url, **kwargs)
    response.raise_for_status()
    return response


def libretro_index(client, repo):
    endpoint = f"https://api.github.com/repos/libretro-thumbnails/{repo}/git/trees/"
    root = get_index(client, endpoint + "master").json()
    folder = next(
        (entry["sha"] for entry in root["tree"] if entry["path"] == "Named_Boxarts" and entry["type"] == "tree"),
        "",
    )
    if not re.fullmatch(r"[a-f0-9]{40}", folder):
        raise ValueError("Missing Libretro cover directory")
    listing = get_index(client, endpoint + folder).json()
    if listing.get("truncated"):
        raise ValueError("Incomplete Libretro cover directory")
    index = defaultdict(list)
    for entry in listing["tree"]:
        name = entry["path"]
        if entry["type"] != "blob" or "/" in name or not name.endswith(".png"):
            continue
        stem = name[:-4]
        region = REGION_TAG.search(stem)
        if region and EXTRA_TAG.search(stem[region.start() :]):
            continue
        key = cover_title_key(stem[: region.start()] if region else stem)
        url = f"{LIBRETRO_IMAGE_HOST}/libretro-thumbnails/{repo}/master/Named_Boxarts/{quote(name, safe='')}"
        if key and len(url) <= 300 and is_catalog_cover(url):
            index[key].append((region[1].casefold() if region else "", name, url))
    return index


def polish_packaging(game):
    return (game.get("packaging_language") or "").strip().casefold() in {"pl", "polish", "polski", "polska"}


def libretro_cover(game, matches):
    preferences = ["europe", "world", "", "usa", "japan"]
    region = (game["region"] or "").casefold()
    if region in {"pl", "poland", "polska"} or polish_packaging(game):
        preferences.insert(0, "poland")
    if region in {"ntsc-u", "ntsc-u/c", "us", "usa", "north america"}:
        preferences.insert(0, "usa")
    if region in {"ntsc-j", "jp", "japan"}:
        preferences.insert(0, "japan")
    if not matches:
        return None
    _, _, url = min(
        matches,
        key=lambda match: (
            preferences.index(match[0]) if match[0] in preferences else len(preferences),
            len(match[1]),
            match[1],
        ),
    )
    return url


def ps3_index(client):
    response = get_index(client, "https://www.gametdb.com/ps3tdb.txt", params={"LANG": "EN"})
    index = defaultdict(list)
    for line in response.content.decode("utf-8-sig", errors="replace").splitlines():
        code, separator, title = line.partition(" = ")
        if separator and DISC_CODE.fullmatch(code) and title.strip():
            index[cover_title_key(title)].append(code)
    if not index:
        raise ValueError("Invalid GameTDB title index")
    return index


def ps3_cover(client, game, matches):
    local_codes = [entry["canonical_value"] for entry in game["identifiers"] if entry["type"] == "disc_serial"]
    polish = polish_packaging(game)
    region = (game["region"] or "").casefold()
    order = ("E", "U", "J")
    if region in {"ntsc-u", "ntsc-u/c", "us", "usa"}:
        order = ("U", "E", "J")
    elif region in {"ntsc-j", "jp", "japan"}:
        order = ("J", "E", "U")
    codes = sorted(
        set(matches),
        key=lambda code: (code not in local_codes, order.index(code[2]) if code[2] in order else len(order), code),
    )
    for code in codes[:4]:
        default = {"U": "US", "J": "JA"}.get(code[2], "EN")
        prefer_pl = polish or region in {"pl", "poland", "polska"}
        languages = ("PL", default) if prefer_pl and (code in local_codes or code[2] == "E") else (default,)
        for language in languages:
            url = f"{GAMETDB_IMAGE_HOST}/ps3/cover/{language}/{code}.jpg"
            response = client.head(url)
            if response.status_code == 404:
                continue
            response.raise_for_status()
            if response.headers.get("content-type", "").split(";", 1)[0].strip().lower() == "image/jpeg":
                return url
    return None


def find_covers(client, games):
    by_platform = defaultdict(list)
    for game in games:
        platform = canonical_platform(game["platform"] or "")
        by_platform["PS1" if platform.casefold() == "playstation" else platform].append(game)
    for platform, group in by_platform.items():
        try:
            if platform == "PS3":
                index = ps3_index(client)
            elif platform in LIBRETRO_REPOS:
                index = libretro_index(client, LIBRETRO_REPOS[platform])
            else:
                yield from ((game, None, "unsupported") for game in group)
                continue
        except SOURCE_ERRORS:
            yield from ((game, None, "unavailable") for game in group)
            continue

        def find(game, index=index, platform=platform):
            title = game["title"]
            matches = index.get(cover_title_key(title))
            while not matches:
                shorter = TITLE_SUFFIX.sub("", title)
                if shorter == title:
                    break
                title = shorter
                matches = index.get(cover_title_key(title))
            try:
                url = (
                    ps3_cover(client, game, matches or ()) if platform == "PS3" else libretro_cover(game, matches)
                )
            except SOURCE_ERRORS:
                return game, None, "unavailable"
            return game, url, "found" if url else "not_found"

        if platform == "PS3":
            with ThreadPoolExecutor(max_workers=4) as executor:
                yield from executor.map(find, group)
        else:
            yield from map(find, group)
