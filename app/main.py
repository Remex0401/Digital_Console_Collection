"""GameVault HTTP API and same-origin web interface."""

import base64
import binascii
import csv
import io
import json
import os
import sqlite3
import tempfile
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated

import httpx
from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from .artwork import GAMETDB_IMAGE_HOST, IGDB_IMAGE_HOST, LIBRETRO_IMAGE_HOST, product_artwork
from .catalog import barcode_reference, catalog_lookup, disc_references, model_reference
from .covers import find_covers
from .db import CatalogConflict, Database
from .lookup import LookupInput, title_key
from .ollama import ModelOutputError
from .pricecharting import PriceCharting, PriceChartingError, valuation
from .schemas import BindGtin, CreateItem, DraftInput, EditItem, Kind, LookupBody, Status, ValuationBody
from .vision import (
    MAX_IMAGE_BYTES,
    MAX_IMAGES,
    MAX_UPLOAD_BYTES,
    ImageInputError,
    jpeg_preview,
    open_photo,
    read_vision,
    scan_barcodes,
    validate_vision,
)

STATIC_DIR = Path(__file__).parent / "static"
PUBLIC_PHOTO_EDGE = 480
MAX_JSON_BYTES = 1024 * 1024


def csv_cell(value):
    # Prevent spreadsheet formula evaluation when opening user-controlled text.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def create_app(data_dir: str | Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        directory = Path(data_dir or os.environ.get("DATA_DIR", "data"))
        app.state.db = Database(directory / "gamevault.sqlite3")
        app.state.db.backfill_photo_previews(lambda jpeg: jpeg_preview(open_photo(jpeg), PUBLIC_PHOTO_EDGE))
        app.state.pricecharting = PriceCharting(os.getenv("PRICECHARTING_API_TOKEN", ""))
        yield

    # Keep the application fully offline; Swagger UI would otherwise load an external CDN.
    app = FastAPI(title="GameVault", lifespan=lifespan, docs_url=None, redoc_url=None)
    cover_slots = BoundedSemaphore(1)
    vision_slots = BoundedSemaphore(1)
    app.state.cover_progress = None

    @contextmanager
    def limited_job(slots):
        if not slots.acquire(blocking=False):
            raise HTTPException(429, "Zadanie jest już w toku. Spróbuj ponownie za chwilę.")
        try:
            yield
        finally:
            slots.release()

    @app.middleware("http")
    async def privacy_headers(request: Request, call_next):
        path = request.url.path
        if request.method in ("POST", "PATCH", "PUT", "DELETE") and path.startswith("/api/"):
            if request.headers.get("sec-fetch-site") not in (None, "same-origin", "none"):
                return Response(status_code=403)
        if request.method in ("POST", "PATCH", "PUT") and path.startswith("/api/"):
            upload = request.method == "POST" and (
                path in ("/api/identify-image", "/api/scan-barcodes")
                or (path.startswith("/api/collection/") and path.endswith("/photo"))
            )
            content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type != ("multipart/form-data" if upload else "application/json"):
                return Response(status_code=415)
            # Unlike JSON, a multipart form can be submitted by a foreign page without
            # preflight. Require a custom header even when Fetch Metadata is missing.
            if upload and request.headers.get("x-gamevault-upload") != "1":
                return Response(status_code=403)
            try:
                content_length = int(request.headers.get("content-length", ""))
            except ValueError:
                return Response(status_code=411)
            if not 0 < content_length <= (MAX_UPLOAD_BYTES if upload else MAX_JSON_BYTES):
                return Response(status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'; "
            f"img-src 'self' data: blob: {IGDB_IMAGE_HOST} {GAMETDB_IMAGE_HOST} {LIBRETRO_IMAGE_HOST}; "
            "style-src 'self'; script-src 'self'"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path in ("/", "/index.html", "/app.js", "/style.css", "/theme.js"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    def database() -> Database:
        return app.state.db

    def item_or_404(item_id: int) -> dict:
        item = database().get_item(item_id)
        if item is None:
            raise HTTPException(404, "Nie znaleziono egzemplarza.")
        item["product"] = product_artwork(item["product"])
        item["valuation_available"] = bool(app.state.pricecharting.token)
        item["igdb_available"] = bool(os.getenv("IGDB_CLIENT_ID") and os.getenv("IGDB_ACCESS_TOKEN"))
        item["image_url"] = (
            f"/api/collection/{item_id}/photo" if item["has_photo"] else item["product"]["image_url"]
        )
        return item

    @app.get("/")
    @app.get("/wishlist")
    def gallery():
        return FileResponse(STATIC_DIR / "gallery.html")

    @app.get("/admin")
    def admin():
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/api/gallery")
    def gallery_items(status: Status = "owned"):
        # Never pass a product or copy dictionary through to anonymous clients.
        cards = []
        for release in database().public_releases(status):
            card = {key: release[key] for key in ("title", "platform", "kind")}
            token = release["photo_token"]
            card["image_url"] = f"/api/gallery/covers/{token}" if token else product_artwork(release)["image_url"]
            if status == "wishlist":
                links = dict.fromkeys(url for group in json.loads(release["link_groups"]) for url in group)
                if links:
                    card["wishlist_links"] = list(links)
                if release["packaging_language"]:
                    card["packaging_language"] = release["packaging_language"]
            cards.append(card)
        return cards

    @app.get("/api/gallery/covers/{token}")
    def gallery_photo(token: str):
        jpeg = database().photo_preview(token)
        if jpeg is None:
            raise HTTPException(404, "Brak publicznego zdjęcia.")
        return Response(jpeg, media_type="image/jpeg")

    @app.get("/api/health")
    def health():
        with database().connect() as connection:
            connection.execute("SELECT 1 FROM products LIMIT 1").fetchone()
        return {"status": "ok"}

    @app.get("/api/collection")
    def collection(
        query: Annotated[str, Query(max_length=200)] = "",
        platform: Annotated[str, Query(max_length=160)] = "",
        kind: Kind | None = None,
        status: Status | None = None,
    ):
        return [
            dict(item, image_url=f"/api/collection/{item['id']}/photo", image_kind="own")
            if item["has_photo"]
            else product_artwork(item)
            for item in database().list_items(query=query, platform=platform, kind=kind or "", status=status or "")
        ]

    @app.post("/api/collection/covers")
    def fill_covers():
        with limited_job(cover_slots):
            try:
                return fill_missing_covers()
            finally:
                app.state.cover_progress = None

    @app.get("/api/collection/covers/progress")
    def cover_progress():
        return app.state.cover_progress or {"processed": 0, "total": 0}

    def fill_missing_covers():
        db = database()
        games = {item["product_id"]: item for item in db.list_items(kind="game") if not item["cover_path"]}
        summary = {"saved": 0, "not_found": 0, "unsupported": 0, "unavailable": 0, "skipped": 0}
        if games:
            app.state.cover_progress = {"processed": 0, "total": len(games)}
            with httpx.Client(timeout=5) as client:
                for game, url, state in find_covers(client, games.values()):
                    if url:
                        state = "saved" if db.fill_missing_cover(game, url) else "skipped"
                    summary[state] += 1
                    app.state.cover_progress = {"processed": sum(summary.values()), "total": len(games)}
        return summary

    @app.post("/api/collection/{item_id}/cover")
    def suggest_cover(item_id: int):
        """Preview an alternative without changing the saved release or its photos."""
        detail = item_or_404(item_id)
        if detail["product"]["kind"] != "game":
            raise HTTPException(422, "Wyszukiwanie okładek dotyczy gier.")
        game = dict(detail["product"], identifiers=detail["identifiers"])
        with limited_job(cover_slots), httpx.Client(timeout=5) as client:
            _, url, state = next(find_covers(client, [game]))
        return {"cover_path": url, "state": state}

    @app.get("/api/collection/{item_id}")
    def get_item(item_id: int):
        return item_or_404(item_id)

    @app.get("/api/collection/{item_id}/photo")
    def get_photo(item_id: int):
        jpeg = database().get_photo(item_id)
        if jpeg is None:
            raise HTTPException(404, "Brak własnego zdjęcia.")
        return Response(jpeg, media_type="image/jpeg")

    @app.post("/api/collection/{item_id}/photo")
    def save_photo(item_id: int, image: Annotated[UploadFile, File()]):
        try:
            photo = open_photo(image.file.read(MAX_IMAGE_BYTES + 1))
            jpeg = jpeg_preview(photo, 960)
            preview = jpeg_preview(photo, PUBLIC_PHOTO_EDGE)
            database().save_photo(item_id, jpeg, preview)
        except ImageInputError as error:
            raise HTTPException(422, str(error)) from error
        except sqlite3.IntegrityError as error:
            raise HTTPException(404, "Nie znaleziono egzemplarza.") from error
        finally:
            image.file.close()
        return item_or_404(item_id)

    @app.delete("/api/collection/{item_id}/photo")
    def remove_photo(item_id: int):
        database().delete_photo(item_id)
        return item_or_404(item_id)

    @app.get("/api/drafts")
    def drafts():
        return database().list_drafts()

    @app.post("/api/drafts", status_code=201)
    def save_draft(body: DraftInput):
        try:
            jpeg = (
                jpeg_preview(open_photo(base64.b64decode(body.preview, validate=True)), 480)
                if body.preview
                else None
            )
        except (binascii.Error, ImageInputError) as error:
            raise HTTPException(422, "Wycinek kodu nie jest poprawnym obrazem.") from error
        return database().save_draft(body.gtin, body.title, body.platform, jpeg)

    @app.get("/api/drafts/{draft_id}/photo")
    def draft_photo(draft_id: int):
        jpeg = database().get_draft_photo(draft_id)
        if jpeg is None:
            raise HTTPException(404, "Brak wycinka kodu szkicu.")
        return Response(jpeg, media_type="image/jpeg")

    @app.delete("/api/drafts/{draft_id}", status_code=204)
    def delete_draft(draft_id: int):
        database().delete_draft(draft_id)
        return Response(status_code=204)

    @app.post("/api/products/{product_id}/gtin", status_code=204)
    def confirm_gtin(product_id: int, body: BindGtin):
        try:
            if not database().bind_gtin(product_id, body.gtin, body.replace_product_ids):
                raise HTTPException(404, "Nie znaleziono wydania.")
        except CatalogConflict as error:
            raise HTTPException(409, str(error)) from error
        return Response(status_code=204)

    @app.delete("/api/products/{product_id}/gtin/{gtin}", status_code=204)
    def remove_gtin(product_id: int, gtin: str):
        try:
            if not database().unbind_gtin(product_id, gtin):
                raise HTTPException(404, "Nie znaleziono kodu wydania.")
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return Response(status_code=204)

    @app.post("/api/collection/{item_id}/valuation")
    def item_valuation(item_id: int, body: ValuationBody):
        detail = item_or_404(item_id)
        provider = app.state.pricecharting
        if not provider.token:
            raise HTTPException(503, "Ustaw PRICECHARTING_API_TOKEN na serwerze GameVault, aby włączyć wycenę.")
        try:
            with httpx.Client(timeout=5) as client:
                return valuation(provider, client, detail, body.pricecharting_id)
        except PriceChartingError as error:
            raise HTTPException(502, str(error)) from None

    @app.post("/api/collection", status_code=201)
    def add_item(body: CreateItem):
        try:
            item_id = database().add_item(
                body.item.model_dump(mode="json", exclude_unset=True),
                product=body.product.model_dump(mode="json") if body.product else None,
                product_id=body.product_id,
                identifiers=[identifier.model_dump(mode="json") for identifier in body.identifiers],
                sources=[source.model_dump(mode="json") for source in body.sources],
                confirmed_gtin=body.confirmed_gtin,
                draft_id=body.draft_id,
            )
        except CatalogConflict as error:
            raise HTTPException(409, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except sqlite3.IntegrityError as error:
            raise HTTPException(409, "Nie można zapisać egzemplarza. Sprawdź identyfikatory i produkt.") from error
        return item_or_404(item_id)

    @app.patch("/api/collection/{item_id}")
    def edit_item(item_id: int, body: EditItem):
        try:
            changed = database().edit_item(
                item_id,
                item=body.item.model_dump(mode="json", exclude_unset=True) if body.item else None,
                product=body.product.model_dump(mode="json", exclude_unset=True) if body.product else None,
                identifiers=[identifier.model_dump(mode="json") for identifier in body.identifiers]
                if body.identifiers is not None
                else None,
            )
        except CatalogConflict as error:
            raise HTTPException(409, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except sqlite3.IntegrityError as error:
            raise HTTPException(409, "Zmiany są sprzeczne z danymi w katalogu.") from error
        if not changed:
            raise HTTPException(404, "Nie znaleziono egzemplarza.")
        return item_or_404(item_id)

    @app.delete("/api/collection/{item_id}", status_code=204)
    def delete_item(item_id: int):
        if not database().delete_item(item_id):
            raise HTTPException(404, "Nie znaleziono egzemplarza.")
        return Response(status_code=204)

    @app.post("/api/lookup")
    def lookup(body: LookupBody):
        started = time.monotonic()
        try:
            request = LookupInput(**body.model_dump(exclude={"online"}))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        db = database()
        code = request.gtin or request.model_code or request.disc_code
        kind = "gtin" if request.gtin else "model_code" if request.model_code else "disc_serial"
        known = db.find_identifier(kind, code) if code else []
        exact = [product for product in known if not request.platform or product["platform"] == request.platform]
        probable = db.find_products(request.name, request.platform) if request.name else []
        exact_ids = {product["id"] for product in exact}
        local = [
            dict(product_artwork(product), status="exact" if product["id"] in exact_ids else "probable")
            for product in exact + [p for p in probable if p["id"] not in exact_ids]
        ]
        verified = len(exact) == 1 and exact[0]["identifier_verified"]
        outcome = (
            "conflict"
            if len(exact) > 1 or (known and not exact)
            else "matched"
            if verified
            else "unresolved"
            if local
            else "not_found"
        )
        status = "exact" if exact else "probable" if local else "unrecognized"
        output = {
            "local_candidates": local,
            "candidates": [],
            "sources": [],
            "warnings": [],
            "status": status,
            "outcome": outcome,
            "scope": "local",
            "elapsed_s": 0.0,
            "checks": [{"source": "GameVault", "kind": "local", "state": outcome}],
            "assignments": [
                {
                    "id": product["id"],
                    "title": product["title"],
                    "platform": product["platform"],
                    "owned_count": product["owned_count"],
                }
                for product in known
            ],
        }
        if known and not exact:
            output["warnings"].append("Kod występuje w katalogu dla innej platformy.")
        if verified and len(known) == 1:
            return output
        reference = barcode_reference(request.gtin) if request.gtin else None
        if request.model_code:
            reference = model_reference(request.model_code)
        if request.disc_code:
            releases = disc_references(request.disc_code)
            if len(releases) > 1:
                options = [
                    product_artwork(candidate)
                    for candidate, source in releases
                    if not request.platform or candidate["platform"] == request.platform
                ]
                output.update(
                    candidates=options,
                    sources=[source for candidate, source in releases],
                    outcome="conflict",
                    status="probable" if options else status,
                )
                return output
            reference = releases[0] if releases else None
        if reference:
            candidate, source = reference
            conflict = request.platform and candidate["platform"] != request.platform
            same = (
                len(known) == 1
                and len(exact) == 1
                and title_key(exact[0]["title"]) == title_key(candidate["title"])
                and all(
                    not exact[0].get(field) or not candidate.get(field) or exact[0][field] == candidate[field]
                    for field in ("platform", "region", "edition", "model_code")
                )
            )
            if same and not conflict:
                local[0]["reference_title"] = source["title"]
            output.update(
                candidates=[] if conflict or same else [product_artwork(candidate)],
                sources=[source],
                status=status if conflict else "exact",
                outcome="conflict" if conflict or (known and not same) else "unresolved" if same else "matched",
            )
            reference_label = "Dane referencyjne"
            output["checks"].append({"source": reference_label, "kind": "local", "state": output["outcome"]})
            if conflict:
                output["warnings"].append("Identyfikator jest przypisany do innej platformy.")
            if output["outcome"] == "matched" or same or not body.online:
                return output
        if not body.online:
            return output
        output["scope"] = "online"
        try:
            with httpx.Client(timeout=12) as client:
                remote = catalog_lookup(client, request)
        except OSError:
            output["warnings"].append("Nie można uruchomić klienta HTTP. Dodawanie ręczne pozostaje dostępne.")
            output["outcome"] = "unavailable"
            return output
        remote["checks"] = output["checks"] + remote["checks"]
        if output["sources"]:
            offset = max(source["id"] for source in output["sources"])
            for source in remote["sources"]:
                source["id"] += offset
            for product in remote["candidates"]:
                product["source_ids"] = [source_id + offset for source_id in product["source_ids"]]
        remote["warnings"] = output["warnings"] + remote["warnings"]
        remote["sources"] = output["sources"] + remote["sources"]
        remote["candidates"] = output["candidates"] + [
            product_artwork(product) for product in remote["candidates"]
        ]
        if output["outcome"] == "conflict":
            remote["outcome"] = "conflict"
        elif local and remote["outcome"] == "not_found":
            remote["outcome"] = "unresolved"
        output.update(remote)
        output["elapsed_s"] = round(time.monotonic() - started, 3)
        if output["status"] == "unrecognized" and local:
            output["status"] = "probable"
        return output

    @app.post("/api/scan-barcodes")
    def scan_images(images: Annotated[list[UploadFile], File(description="Zdjęcia kodu EAN/UPC")]):
        try:
            if not 1 <= len(images) <= MAX_IMAGES:
                raise ImageInputError("Wybierz od jednego do czterech zdjęć.")
            return scan_barcodes([image.file.read(MAX_IMAGE_BYTES + 1) for image in images])
        except ImageInputError as error:
            raise HTTPException(422, str(error)) from error
        except ImportError:
            raise HTTPException(503, "Dekoder EAN/UPC jest niedostępny.") from None
        finally:
            for image in images:
                image.file.close()

    @app.post("/api/identify-image")
    def identify_image(images: Annotated[list[UploadFile], File(description="Zdjęcia tego samego egzemplarza")]):
        ollama_url = os.getenv("OLLAMA_URL", "")
        if not 1 <= len(images) <= MAX_IMAGES:
            raise HTTPException(422, "Wybierz od jednego do czterech zdjęć.")
        try:
            data = [image.file.read(MAX_IMAGE_BYTES + 1) for image in images]
            with limited_job(vision_slots), httpx.Client(timeout=180) as client:
                raw = read_vision(client, ollama_url, os.getenv("OLLAMA_MODEL", "qwen3-vl:8b"), data)
            return validate_vision(raw)
        except ImageInputError as error:
            raise HTTPException(422, str(error)) from error
        except (httpx.HTTPError, OSError):
            raise HTTPException(503, "Lokalny model wizyjny nie odpowiada. Sprawdź dostępność Ollamy.") from None
        except ModelOutputError as error:
            raise HTTPException(502, str(error)) from None
        except (ValueError, KeyError, TypeError):
            raise HTTPException(
                502, "Model nie zwrócił prawidłowych danych. Spróbuj wyraźniejszego zdjęcia."
            ) from None
        finally:
            for image in images:
                image.file.close()

    @app.get("/api/export.csv")
    def export_csv():
        columns = (
            "id",
            "title",
            "kind",
            "platform",
            "edition",
            "region",
            "packaging_language",
            "game_language",
            "release_year",
            "publisher",
            "manufacturer",
            "model_code",
            "factory_storage_gb",
            "status",
            "has_disc",
            "has_box",
            "has_manual",
            "condition",
            "serial_number",
            "production_code",
            "current_storage_gb",
            "purchase_price_grosz",
            "purchase_date",
            "notes",
            "identifiers",
            "sources",
            "from_bundle",
            "manual_not_applicable",
            "wishlist_links",
            "barcode_not_applicable",
        )
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for values in database().export_rows():
            writer.writerow({column: csv_cell(values.get(column)) for column in columns})
        return Response(
            stream.getvalue().encode("utf-8-sig"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="gamevault.csv"'},
        )

    @app.get("/api/backup.sqlite3")
    def backup():
        # Temporary file is removed after download. The active database is never copied directly.
        with tempfile.NamedTemporaryFile(prefix="gamevault-", suffix=".sqlite3", delete=False) as file:
            path = Path(file.name)
        try:
            database().backup(path)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return FileResponse(
            path,
            filename="gamevault-backup.sqlite3",
            media_type="application/vnd.sqlite3",
            background=BackgroundTask(path.unlink, missing_ok=True),
        )

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="web")
    return app


app = create_app()
