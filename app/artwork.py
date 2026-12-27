"""Reference photos and safe cover URLs for catalog entries."""

import re
from pathlib import Path


IGDB_IMAGE_HOST = "https://images.igdb.com"
IGDB_COVERS = re.compile(
    re.escape(IGDB_IMAGE_HOST) + r"/igdb/image/upload/t_cover_(?:small|big)(?:_2x)?/[A-Za-z0-9_]+\.jpg"
)
MODEL_PHOTOS = {
    "SCPH7502": "ps1",
    "CECH2004A": "ps3-slim",
    "CECHZCM1E": "ps-move",
    "CUH2016B": "ps4-slim",
    "CFI1016A": "ps5-disc",
    "CECHYAZRA1E": "sharp-shooter",
}
MODEL_PHOTO_DIR = Path(__file__).parent / "static" / "images" / "models"
MODEL_PHOTO_URLS = {f"/images/models/{asset}.webp" for asset in MODEL_PHOTOS.values()}


def igdb_cover(image_id):
    if isinstance(image_id, str) and re.fullmatch(r"[A-Za-z0-9_]{1,80}", image_id):
        return f"{IGDB_IMAGE_HOST}/igdb/image/upload/t_cover_big/{image_id}.jpg"
    return None


def validate_cover(value):
    if value is not None and value not in MODEL_PHOTO_URLS and not IGDB_COVERS.fullmatch(value):
        raise ValueError("Podaj bezpośredni adres okładki z images.igdb.com lub zdjęcia z lokalnego katalogu.")
    return value


def product_artwork(product):
    cover = product.get("cover_path")
    if isinstance(cover, str) and IGDB_COVERS.fullmatch(cover):
        return dict(product, image_url=cover, image_kind="cover")
    if isinstance(cover, str) and cover in MODEL_PHOTO_URLS and (MODEL_PHOTO_DIR / Path(cover).name).is_file():
        return dict(product, image_url=cover, image_kind="reference")
    model = re.sub(r"[^A-Z0-9]", "", (product.get("model_code") or "").upper())
    asset = MODEL_PHOTOS.get(model)
    if product.get("kind") in ("console", "accessory") and asset and (MODEL_PHOTO_DIR / f"{asset}.webp").is_file():
        return dict(product, image_url=f"/images/models/{asset}.webp", image_kind="reference")
    return dict(product, image_url=None, image_kind=None)
