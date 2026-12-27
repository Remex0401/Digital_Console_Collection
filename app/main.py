"""GameVault HTTP API and same-origin web interface."""

import csv
import io
import os
import sqlite3
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from .artwork import IGDB_IMAGE_HOST, product_artwork
from .db import Database
from .catalog import barcode_reference, catalog_lookup, model_reference
from .lookup import LookupInput
from .ollama import ModelOutputError
from .pricecharting import PriceCharting, PriceChartingError, valuation
from .schemas import CreateItem, EditItem, Kind, LookupBody, Status, ValuationBody
from .vision import MAX_IMAGE_BYTES, MAX_IMAGES, MAX_UPLOAD_BYTES, ImageInputError, read_vision, scan_barcodes, validate_vision


STATIC_DIR = Path(__file__).parent / "static"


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
        app.state.pricecharting = PriceCharting(os.getenv("PRICECHARTING_API_TOKEN", ""))
        yield

    # Keep the application fully offline; Swagger UI would otherwise load an external CDN.
    app = FastAPI(title="GameVault", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def privacy_headers(request: Request, call_next):
        # JSON-only mutations, except the dedicated bounded multipart photo upload.
        if request.method in ("POST", "PATCH", "PUT") and request.url.path.startswith("/api/"):
            content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
            if request.method == "POST" and request.url.path in ("/api/identify-image", "/api/scan-barcodes"):
                if content_type != "multipart/form-data":
                    return Response(status_code=415)
                try:
                    content_length = int(request.headers.get("content-length", ""))
                except ValueError:
                    return Response(status_code=411)
                if not 0 < content_length <= MAX_UPLOAD_BYTES:
                    return Response(status_code=413)
            elif content_type != "application/json":
                return Response(status_code=415)
        # No cross-origin writes, including DELETE. Same-origin browser requests and CLI clients work.
        if request.method in ("POST", "PATCH", "PUT", "DELETE") and request.url.path.startswith("/api/"):
            if request.headers.get("sec-fetch-site") not in (None, "same-origin", "none"):
                return Response(status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = f"default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'; img-src 'self' data: blob: {IGDB_IMAGE_HOST}; style-src 'self'; script-src 'self'"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def database() -> Database:
        return app.state.db

    def item_or_404(item_id: int) -> dict:
        item = database().get_item(item_id)
        if item is None:
            raise HTTPException(404, "Nie znaleziono egzemplarza.")
        item["product"] = product_artwork(item["product"])
        return item

    @app.get("/api/health")
    def health():
        with database().connect() as connection:
            connection.execute("SELECT 1 FROM products LIMIT 1").fetchone()
        return {"status": "ok"}

    @app.get("/api/collection")
    def collection(query: Annotated[str, Query(max_length=200)] = "", platform: Annotated[str, Query(max_length=160)] = "",
                   kind: Kind | None = None, status: Status | None = None):
        return [product_artwork(item) for item in database().list_items(query=query, platform=platform, kind=kind or "", status=status or "")]

    @app.get("/api/collection/{item_id}")
    def get_item(item_id: int):
        return item_or_404(item_id)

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
            )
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
                identifiers=[identifier.model_dump(mode="json") for identifier in body.identifiers] if body.identifiers is not None else None,
            )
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
        local = [dict(product_artwork(product), status="exact" if product["id"] in exact_ids else "probable")
                 for product in exact + [p for p in probable if p["id"] not in exact_ids]]
        verified = len(exact) == 1 and exact[0]["identifier_verified"]
        outcome = ("conflict" if len(exact) > 1 or (known and not exact) else
                   "matched" if verified else "unresolved" if local else "not_found")
        status = "exact" if exact else "probable" if local else "unrecognized"
        output = {"local_candidates": local, "candidates": [], "sources": [], "warnings": [],
                  "status": status, "outcome": outcome, "scope": "local", "elapsed_s": 0.0,
                  "checks": [{"source": "GameVault", "kind": "local", "state": outcome}]}
        if known and not exact:
            output["warnings"].append("Kod występuje w katalogu dla innej platformy.")
        if known:
            return output
        reference = barcode_reference(request.gtin) if request.gtin else None
        if request.model_code:
            reference = model_reference(request.model_code)
        if reference:
            candidate, source = reference
            conflict = request.platform and candidate["platform"] != request.platform
            output.update(candidates=[] if conflict else [product_artwork(candidate)], sources=[source],
                          status="unrecognized" if conflict else "exact", outcome="conflict" if conflict else "matched")
            reference_label = "Lista modeli" if request.model_code else "Potwierdzone EAN/UPC"
            output["checks"].append({"source": reference_label, "kind": "local", "state": output["outcome"]})
            if conflict:
                output["warnings"].append("Identyfikator jest przypisany do innej platformy.")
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
        remote["candidates"] = [product_artwork(product) for product in remote["candidates"]]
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
            with httpx.Client(timeout=180) as client:
                raw = read_vision(client, ollama_url, os.getenv("OLLAMA_MODEL", "qwen3-vl:8b"), data)
            return validate_vision(raw)
        except ImageInputError as error:
            raise HTTPException(422, str(error)) from error
        except (httpx.HTTPError, OSError):
            raise HTTPException(503, "Lokalny model wizyjny nie odpowiada. Sprawdź dostępność Ollamy.") from None
        except ModelOutputError as error:
            raise HTTPException(502, str(error)) from None
        except (ValueError, KeyError, TypeError):
            raise HTTPException(502, "Model nie zwrócił prawidłowych danych. Spróbuj wyraźniejszego zdjęcia.") from None
        finally:
            for image in images:
                image.file.close()

    @app.get("/api/export.csv")
    def export_csv():
        columns = ("id", "title", "kind", "platform", "edition", "region", "packaging_language", "game_language", "release_year", "publisher", "manufacturer", "model_code", "factory_storage_gb", "status", "has_disc", "has_box", "has_manual", "condition", "serial_number", "production_code", "current_storage_gb", "purchase_price_grosz", "purchase_date", "notes", "identifiers", "sources", "from_bundle")
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for row in database().list_items():
            detail = database().get_item(row["id"])
            if detail is None:
                continue
            values = {**detail["product"], **detail["item"]}
            values["identifiers"] = "; ".join(f'{identifier["type"]}: {identifier["value"]}' for identifier in detail["identifiers"])
            values["sources"] = "; ".join(source["url"] for source in detail["sources"])
            writer.writerow({column: csv_cell(values.get(column)) for column in columns})
        return Response(stream.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="gamevault.csv"'})

    @app.get("/api/backup.sqlite3")
    def backup():
        # Temporary file is removed after download. The active database is never copied directly.
        file = tempfile.NamedTemporaryFile(prefix="gamevault-", suffix=".sqlite3", delete=False)
        path = Path(file.name)
        file.close()
        try:
            database().backup(path)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return FileResponse(path, filename="gamevault-backup.sqlite3", media_type="application/vnd.sqlite3", background=BackgroundTask(path.unlink, missing_ok=True))

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="web")
    return app


app = create_app()
