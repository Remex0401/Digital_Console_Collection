"""Validate game cover URLs. Uploaded photos are stored separately in SQLite."""

import re

IGDB_IMAGE_HOST = "https://images.igdb.com"
GAMETDB_IMAGE_HOST = "https://art.gametdb.com"
LIBRETRO_IMAGE_HOST = "https://raw.githubusercontent.com"
IGDB_COVERS = re.compile(
    re.escape(IGDB_IMAGE_HOST) + r"/igdb/image/upload/t_cover_(?:small|big)(?:_2x)?/[A-Za-z0-9_]+\.jpg"
)
GAMETDB_COVERS = re.compile(re.escape(GAMETDB_IMAGE_HOST) + r"/ps3/cover/[A-Z]{2}/[A-Z]{4}[0-9]{5}\.jpg")
LIBRETRO_COVERS = re.compile(
    re.escape(LIBRETRO_IMAGE_HOST) + r"/libretro-thumbnails/[A-Za-z0-9_-]+/master/Named_Boxarts/"
    r"(?:[A-Za-z0-9._~-]|%[0-9A-Fa-f]{2})+\.png"
)


def igdb_cover(image_id):
    if isinstance(image_id, str) and re.fullmatch(r"[A-Za-z0-9_]{1,80}", image_id):
        return f"{IGDB_IMAGE_HOST}/igdb/image/upload/t_cover_big/{image_id}.jpg"
    return None


def validate_cover(value):
    if value is not None and not is_catalog_cover(value):
        raise ValueError("Podaj bezpośredni adres okładki z IGDB, GameTDB lub Libretro.")
    return value


def is_catalog_cover(value):
    return isinstance(value, str) and any(
        pattern.fullmatch(value) for pattern in (IGDB_COVERS, GAMETDB_COVERS, LIBRETRO_COVERS)
    )


def product_artwork(product):
    cover = product.get("cover_path")
    if is_catalog_cover(cover):
        return dict(product, image_url=cover, image_kind="cover")
    if isinstance(cover, str) and cover.startswith("/images/models/"):
        # Older installations may still have paths to discontinued sample assets.
        return dict(product, cover_path=None, image_url=None, image_kind=None)
    return dict(product, image_url=None, image_kind=None)
