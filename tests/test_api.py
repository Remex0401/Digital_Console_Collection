import base64
import csv
import io
import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app

TEST_CODES = {
    "05030917086922": (
        {"title": "Example release", "platform": "PS3", "region": "Polska", "disc_code": "BLES-01034"},
        {"title": "Example", "url": "https://example.test/release"},
    ),
    "00711719243168": (
        {"title": "Sample Game", "platform": "PS3"},
        {"title": "Example", "url": "https://example.test/game"},
    ),
}


class APITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.client = TestClient(create_app(self.temp.name))
        self.client.headers["X-GameVault-Upload"] = "1"
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def add_game(self):
        response = self.client.post(
            "/api/collection",
            json={
                "product": {"title": "Need for Speed: ProStreet", "kind": "game", "platform": "PS2"},
                "item": {"purchase_price_grosz": 1500, "notes": "=1+1"},
                "identifiers": [{"type": "ean13", "value": "5035224064908"}],
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_health_and_static_ui(self):
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        gallery = self.client.get("/").text
        self.assertIn("Moja kolekcja", gallery)
        self.assertIn('href="/admin"', gallery)
        self.assertNotIn("/app.js", gallery)
        self.assertIn("/app.js", self.client.get("/admin").text)
        self.assertEqual(self.client.get("/app.js").status_code, 200)
        self.assertEqual(self.client.get("/style.css").status_code, 200)

    def test_public_gallery_lists_once_per_release_and_only_public_fields(self):
        detail = self.add_game()
        item_id = detail["item"]["id"]
        second = self.client.post(
            "/api/collection",
            json={
                "product_id": detail["product"]["id"],
                "item": {"notes": "private"},
            },
        )
        self.assertEqual(second.status_code, 201)
        photo = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(photo, format="JPEG")
        upload = self.client.post(
            f"/api/collection/{item_id}/photo", files={"image": ("cover.jpg", photo.getvalue(), "image/jpeg")}
        )
        self.assertEqual(upload.status_code, 200)
        url = self.client.get("/api/gallery").json()[0]["image_url"]
        self.assertRegex(url, r"^/api/gallery/covers/[a-f0-9]{32}$")
        expected = [{"title": "Need for Speed: ProStreet", "platform": "PS2", "kind": "game", "image_url": url}]
        self.assertEqual(self.client.get("/api/gallery").json(), expected)
        self.assertEqual(self.client.delete(f"/api/collection/{second.json()['item']['id']}").status_code, 204)
        self.assertEqual(self.client.get("/api/gallery").json(), expected)
        change = self.client.patch(f"/api/collection/{item_id}", json={"item": {"status": "wishlist"}})
        self.assertEqual(change.status_code, 200)
        self.assertEqual(self.client.get("/api/gallery").json(), [])
        self.assertEqual(self.client.get("/api/gallery?status=wishlist").json(), expected)
        self.assertEqual(self.client.get("/api/gallery?status=all").status_code, 422)
        self.assertIn('href="/wishlist"', self.client.get("/wishlist").text)

    def test_wishlist_links_are_public_only_on_the_wishlist(self):
        url = "https://shop.example/games/1"
        detail = self.client.post(
            "/api/collection",
            json={
                "product": {"title": "Game", "kind": "game", "packaging_language": "Polski"},
                "item": {"status": "wishlist", "wishlist_links": [url, url], "serial_number": "private"},
            },
        ).json()
        path = f"/api/collection/{detail['item']['id']}"
        second = self.client.post(
            "/api/collection",
            json={
                "product_id": detail["product"]["id"],
                "item": {"status": "wishlist", "wishlist_links": [url]},
            },
        ).json()
        gallery = "/api/gallery?status=wishlist"
        self.assertEqual(
            self.client.get(gallery).json(),
            [
                {
                    "title": "Game",
                    "kind": "game",
                    "platform": None,
                    "image_url": None,
                    "packaging_language": "Polski",
                    "wishlist_links": [url],
                }
            ],
        )
        self.client.delete(f"/api/collection/{second['item']['id']}")
        self.assertEqual(self.client.patch(path, json={"item": {"status": "owned"}}).status_code, 200)
        self.assertEqual(self.client.get(gallery).json(), [])
        self.assertEqual(
            set(self.client.get("/api/gallery").json()[0]), {"title", "kind", "platform", "image_url"}
        )
        self.assertEqual(self.client.get(path).json()["item"]["wishlist_links"], [url])
        rows = csv.DictReader(io.StringIO(self.client.get("/api/export.csv").content.decode("utf-8-sig")))
        self.assertEqual(json.loads(next(rows)["wishlist_links"]), [url])
        self.client.patch(path, json={"item": {"status": "wishlist", "wishlist_links": []}})
        self.assertNotIn("wishlist_links", self.client.get(gallery).json()[0])

    def test_invalid_wishlist_links_rejected(self):
        for links in (
            ["javascript:void(0)"],
            ["https://user:pass@example.org/"],
            [f"https://shop.example/{n}" for n in range(11)],
        ):
            with self.subTest(links=links):
                result = self.client.post(
                    "/api/collection",
                    json={
                        "product": {"title": "Game", "kind": "game"},
                        "item": {"status": "wishlist", "wishlist_links": links},
                    },
                )
                self.assertEqual(result.status_code, 422)
        self.assertEqual(self.client.get("/api/gallery?status=wishlist").json(), [])

    def test_photo_replacement_is_public_and_old_urls_are_revoked(self):
        detail = self.add_game()
        path = f"/api/collection/{detail['item']['id']}"
        photo = io.BytesIO()
        Image.new("RGB", (850, 600), "blue").save(photo, format="JPEG")
        files = {"image": ("photo.jpg", photo.getvalue(), "image/jpeg")}
        previous = None
        for _ in range(2):
            self.assertEqual(self.client.post(path + "/photo", files=files).status_code, 200)
            url = self.client.get("/api/gallery").json()[0]["image_url"]
            thumbnail = self.client.get(url)
            self.assertEqual(thumbnail.headers["content-type"], "image/jpeg")
            self.assertEqual(max(Image.open(io.BytesIO(thumbnail.content)).size), 480)
            if previous:
                self.assertEqual(self.client.get(previous).status_code, 404)
            previous = url
        self.assertEqual(self.client.delete(path + "/photo").status_code, 200)
        self.assertEqual(self.client.get(previous).status_code, 404)
        self.assertIsNone(self.client.get("/api/gallery").json()[0]["image_url"])

    def test_legacy_hardware_photo_is_published_on_startup(self):
        item = self.client.post(
            "/api/collection",
            json={
                "product": {"title": "PlayStation", "kind": "console"},
                "item": {"status": "wishlist", "serial_number": "private"},
            },
        ).json()["item"]
        path = f"/api/collection/{item['id']}"
        photo = io.BytesIO()
        Image.new("RGB", (10, 10), "green").save(photo, format="JPEG")
        upload = self.client.post(path + "/photo", files={"image": ("hw.jpg", photo.getvalue(), "image/jpeg")})
        self.assertEqual(upload.status_code, 200)
        initial = self.client.get("/api/gallery?status=wishlist").json()[0]
        self.assertEqual(self.client.get(initial["image_url"]).status_code, 200)
        with closing(sqlite3.connect(Path(self.temp.name) / "gamevault.sqlite3")) as connection, connection:
            connection.execute("DELETE FROM public_covers WHERE item_id=?", (item["id"],))
        with TestClient(create_app(self.temp.name)) as restarted:
            self.assertEqual(restarted.get("/api/gallery").json(), [])
            public = restarted.get("/api/gallery?status=wishlist").json()[0]
            self.assertEqual(set(public), {"title", "kind", "platform", "image_url"})
            self.assertEqual(restarted.get(public["image_url"]).status_code, 200)

    def test_crud_and_filters(self):
        detail = self.add_game()
        item_id = detail["item"]["id"]
        self.assertEqual(len(self.client.get("/api/collection?platform=PS2&kind=game").json()), 1)
        self.assertEqual(self.client.get("/api/collection?platform=PS5").json(), [])
        response = self.client.patch(
            f"/api/collection/{item_id}", json={"item": {"status": "wishlist", "notes": "edited"}}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["item"]["notes"], "edited")
        self.assertEqual(len(self.client.get("/api/collection?status=wishlist").json()), 1)
        self.assertEqual(self.client.delete(f"/api/collection/{item_id}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/collection/{item_id}").status_code, 404)

    def test_existing_copy_can_receive_a_scanned_code_without_duplication(self):
        first = self.add_game()
        second = self.client.post(
            "/api/collection",
            json={
                "product": {"title": "Another release", "kind": "game"},
                "item": {"status": "wishlist", "wishlist_links": ["https://example.org/game"]},
            },
        ).json()
        path = f"/api/collection/{second['item']['id']}"

        def bind(value):
            return self.client.patch(
                path, json={"identifiers": [{"type": "gtin", "value": value, "verified": True}]}
            )

        self.assertEqual(bind(first["identifiers"][0]["value"]).status_code, 409)
        self.assertEqual(self.client.get(path).json()["identifiers"], [])
        self.assertEqual(bind("711719221920").status_code, 200)
        found = self.client.post("/api/lookup", json={"gtin": "0711719221920"}).json()
        self.assertEqual(found["outcome"], "matched")
        self.assertEqual(found["local_candidates"][0]["id"], second["product"]["id"])
        items = self.client.get("/api/collection").json()
        self.assertEqual(len(items), 2)
        self.assertEqual(sum(row["offer_count"] for row in items), 1)
        self.assertNotIn("offer_count", self.client.get("/api/gallery?status=wishlist").json()[0])

    def test_single_cover_batch_reports_progress_and_releases_the_slot(self):
        game = self.add_game()
        entered, finish = Event(), Event()
        batch = "/api/collection/covers"

        def find(client, games):
            entered.set()
            finish.wait(5)
            yield next(iter(games)), None, "not_found"

        with patch("app.main.find_covers", find), ThreadPoolExecutor(1) as pool:
            task = pool.submit(self.client.post, batch, json={})
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(self.client.get(batch + "/progress").json(), {"processed": 0, "total": 1})
                self.assertEqual(self.client.post(batch, json={}).status_code, 429)
                path = f"/api/collection/{game['item']['id']}/cover"
                self.assertEqual(self.client.post(path, json={}).status_code, 429)
            finally:
                finish.set()
            self.assertEqual(task.result().json()["not_found"], 1)
            self.assertEqual(self.client.get(batch + "/progress").json()["total"], 0)
            self.assertEqual(self.client.post(batch, json={}).status_code, 200)

    def test_cover_suggestion_does_not_change_the_release(self):
        detail = self.add_game()
        path = f"/api/collection/{detail['item']['id']}"
        url = "https://art.gametdb.com/ps3/cover/PL/BLES01034.jpg"
        with patch("app.main.find_covers", return_value=iter([(None, url, "found")])):
            result = self.client.post(path + "/cover", json={})
        self.assertEqual(result.json(), {"cover_path": url, "state": "found"})
        self.assertIsNone(self.client.get(path).json()["product"]["cover_path"])
        self.assertEqual(self.client.get("/api/gallery").json()[0]["image_url"], None)

    def test_no_barcode_flag_is_private(self):
        detail = self.add_game()
        result = self.client.post(
            "/api/collection",
            json={
                "product_id": detail["product"]["id"],
                "item": {"barcode_not_applicable": True},
                "confirmed_gtin": "711719221920",
            },
        )
        self.assertEqual(result.status_code, 422)
        self.assertNotIn("barcode_not_applicable", self.client.get("/api/gallery").json()[0])

    def test_copy_and_local_lookup(self):
        detail = self.add_game()
        pid = detail["product"]["id"]
        self.assertEqual(
            self.client.post(f"/api/products/{pid}/gtin", json={"gtin": "5035224064908"}).status_code, 204
        )
        with patch(
            "app.main.catalog_lookup", side_effect=AssertionError("Local match should not use external services")
        ):
            result = self.client.post("/api/lookup", json={"gtin": "5035224064908", "online": True})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "exact")
        self.assertTrue(result.json()["local_candidates"][0]["identifier_verified"])
        product = result.json()["local_candidates"][0]
        self.assertEqual(product["id"], detail["product"]["id"])
        copy = self.client.post(
            "/api/collection", json={"product_id": product["id"], "item": {"notes": "second copy"}}
        )
        self.assertEqual(copy.status_code, 201, copy.text)
        self.assertEqual(len(self.client.get("/api/collection").json()), 2)

    @patch.dict("app.catalog.GAME_BARCODES", TEST_CODES, clear=True)
    def test_unverified_gtin_allows_online_and_preserves_reference_conflict(self):
        response = self.client.post(
            "/api/collection",
            json={
                "product": {"title": "Błędne wydanie", "kind": "game", "platform": "PS3"},
                "identifiers": [{"type": "ean13", "value": "5030917086922"}],
            },
        )
        self.assertEqual(response.status_code, 201)
        remote = {
            "candidates": [],
            "checks": [],
            "sources": [],
            "warnings": [],
            "status": "unrecognized",
            "outcome": "not_found",
        }
        with patch("app.main.catalog_lookup", return_value=remote) as lookup:
            result = self.client.post("/api/lookup", json={"gtin": "5030917086922", "online": True}).json()
        lookup.assert_called_once()
        self.assertEqual(result["outcome"], "conflict")
        self.assertEqual(result["local_candidates"][0]["title"], "Błędne wydanie")
        self.assertEqual(result["candidates"][0]["title"], "Example release")

    def test_move_gtin_without_adding_a_copy_and_keep_draft_atomic(self):
        gtin = "0045496900069"
        photo = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(photo, format="JPEG")
        draft = self.client.post(
            "/api/drafts",
            json={
                "gtin": gtin,
                "preview": base64.b64encode(photo.getvalue()).decode("ascii"),
            },
        ).json()
        preview = f"/api/drafts/{draft['id']}/photo"
        self.assertEqual(self.client.get(preview).status_code, 200)
        self.assertEqual(self.client.post("/api/drafts", json={"gtin": "045496900069"}).json()["id"], draft["id"])
        wrong = self.client.post(
            "/api/collection",
            json={
                "product": {"title": "Błędne", "kind": "game"},
                "identifiers": [{"type": "upc", "value": "045496900069"}],
            },
        ).json()
        right = self.client.post(
            "/api/collection", json={"product": {"title": "Wii Play", "kind": "game", "platform": "Wii"}}
        ).json()
        product_id = right["product"]["id"]
        create = {"product_id": product_id, "draft_id": draft["id"], "confirmed_gtin": gtin}
        self.assertEqual(self.client.post("/api/collection", json=create).status_code, 409)
        self.assertEqual(len(self.client.get("/api/drafts").json()), 1)
        self.assertEqual(
            self.client.post(
                f"/api/products/{product_id}/gtin",
                json={"gtin": gtin, "replace_product_ids": [wrong["product"]["id"]]},
            ).status_code,
            204,
        )
        self.assertEqual(len(self.client.get("/api/collection").json()), 2)
        self.assertEqual(self.client.post("/api/lookup", json={"gtin": gtin}).json()["outcome"], "matched")
        self.assertEqual(self.client.post("/api/collection", json=create).status_code, 201)
        self.assertEqual(self.client.get("/api/drafts").json(), [])
        self.assertEqual(self.client.get(preview).status_code, 404)
        self.assertEqual(self.client.post("/api/collection", json=create).status_code, 422)
        rows = self.client.get("/api/collection?query=045496900069").json()
        self.assertEqual(len(rows), 2)
        self.assertNotIn("notes", rows[0])

    def test_own_photo_is_reencoded_included_in_backup_and_removable(self):
        item = self.add_game()
        item_id = item["item"]["id"]
        path = f"/api/collection/{item_id}/photo"
        image = io.BytesIO()
        exif = Image.Exif()
        exif[0x010F] = "Private camera"
        Image.new("RGB", (4, 4), "red").save(image, format="JPEG", exif=exif)
        add = self.client.post(path, files={"image": ("photo.jpg", image.getvalue(), "image/jpeg")})
        self.assertEqual(add.status_code, 200, add.text)
        self.assertEqual(self.client.get("/api/collection").json()[0]["image_url"], path)
        self.assertFalse(Image.open(io.BytesIO(self.client.get(path).content)).getexif())
        with tempfile.TemporaryDirectory() as restored:
            Path(restored, "gamevault.sqlite3").write_bytes(self.client.get("/api/backup.sqlite3").content)
            with TestClient(create_app(restored)) as client:
                self.assertEqual(client.get(path).content, self.client.get(path).content)
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertEqual(self.client.get(path).status_code, 404)

    @patch.dict("app.catalog.GAME_BARCODES", TEST_CODES, clear=True)
    def test_disc_reference_does_not_assign_a_regional_retail_barcode(self):
        data = self.client.post("/api/lookup", json={"disc_code": "BLES-01034"}).json()
        self.assertEqual(data["outcome"], "matched")
        result = data["candidates"][0]
        self.assertEqual(result["title"], "Example release")
        self.assertIsNone(result["region"])
        self.assertNotIn("gtin", result)

    def test_invalid_requests(self):
        response = self.client.post("/api/collection", json={"product": {"title": "   ", "kind": "game"}})
        self.assertEqual(response.status_code, 422)
        response = self.client.post("/api/lookup", json={"gtin": "5035224064909"})
        self.assertEqual(response.status_code, 422)
        response = self.client.post("/api/lookup", json={"serial_number": "PRIVATE-TEST"})
        self.assertEqual(response.status_code, 422)
        response = self.client.post(
            "/api/collection",
            json={"product": {"title": "Game", "kind": "game"}, "item": {"purchase_price_grosz": -1}},
        )
        self.assertEqual(response.status_code, 422)

    def test_online_not_configured_does_not_break_manual_use(self):
        with patch.dict(os.environ, {"OLLAMA_URL": "", "SEARXNG_URL": ""}):
            result = self.client.post("/api/lookup", json={"name": "PS5", "online": True})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "unrecognized")
        self.assertTrue(result.json()["warnings"])
        self.add_game()

    def test_csv_and_backup(self):
        self.add_game()
        response = self.client.get("/api/export.csv")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(rows[0]["notes"], "'=1+1")
        backup = self.client.get("/api/backup.sqlite3")
        self.assertEqual(backup.status_code, 200)
        path = Path(self.temp.name) / "restored.sqlite3"
        path.write_bytes(backup.content)
        with closing(sqlite3.connect(path)) as connection:
            self.assertEqual(
                connection.execute("SELECT title FROM products").fetchone()[0], "Need for Speed: ProStreet"
            )

    def test_cross_origin_mutation_is_rejected(self):
        detail = self.add_game()
        response = self.client.delete(
            f"/api/collection/{detail['item']['id']}", headers={"Sec-Fetch-Site": "cross-site"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(len(self.client.get("/api/collection").json()), 1)

    def test_multipart_requires_custom_header_without_fetch_metadata(self):
        del self.client.headers["X-GameVault-Upload"]
        for path in ("/api/scan-barcodes", "/api/identify-image", "/api/collection/1/photo"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, files={"image": ("a.jpg", b"sample")}).status_code, 403)
                response = self.client.post(
                    path,
                    files={"image": ("a.jpg", b"sample")},
                    headers={"X-GameVault-Upload": "1", "Sec-Fetch-Site": "cross-site"},
                )
                self.assertEqual(response.status_code, 403)

    def test_api_body_limits_before_parsing(self):
        with patch("app.main.MAX_JSON_BYTES", 8):
            self.assertEqual(self.client.post("/api/lookup", json={"name": "Game"}).status_code, 413)
        with patch("app.main.MAX_UPLOAD_BYTES", 8):
            self.assertEqual(
                self.client.post("/api/scan-barcodes", files={"images": ("a.jpg", b"sample")}).status_code, 413
            )
        result = self.client.post(
            "/api/lookup", content=iter([b"{}"]), headers={"Content-Type": "application/json"}
        )
        self.assertEqual(result.status_code, 411)

    def test_photo_returns_draft_without_saving_or_online_search(self):
        buffer = io.BytesIO()
        Image.new("RGB", (40, 40)).save(buffer, format="JPEG")
        raw = {
            "title": "PlayStation 5",
            "kind": "console",
            "platform": "PS5",
            "model_code": "CFI-1016A",
            "model_evidence": "MODEL NO. CFI-1016A",
        }
        with (
            patch.dict(os.environ, {"OLLAMA_URL": "http://ollama.test"}),
            patch("app.main.read_vision", return_value=raw),
            patch("app.main.catalog_lookup", side_effect=AssertionError("Photo should not perform web lookup")),
        ):
            response = self.client.post(
                "/api/identify-image", files=[("images", ("test.jpg", buffer.getvalue(), "image/jpeg"))]
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["product"]["model_code"], "CFI-1016A")
        self.assertEqual(self.client.get("/api/collection").json(), [])

    def test_photo_errors_are_safe(self):
        with patch.dict(os.environ, {"OLLAMA_URL": ""}):
            response = self.client.post(
                "/api/identify-image", files=[("images", ("fake.jpg", b"not an image", "image/jpeg"))]
            )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.post("/api/identify-image", json={}).status_code, 415)

    def test_pricecharting_quote_includes_categories_and_converts_to_pln(self):
        detail = self.add_game()
        path = f"/api/collection/{detail['item']['id']}/valuation"
        calls = []

        def prices(request):
            calls.append((request.url.host, request.url.path))
            if request.url.host == "api.nbp.pl":
                return httpx.Response(200, json={"rates": [{"mid": 4.0125, "effectiveDate": "2026-12-24"}]})
            self.assertEqual(request.url.params.get("upc"), "5035224064908")
            self.assertEqual(request.url.params.get("t"), "test-token")
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "id": "123",
                    "product-name": "Need for Speed: ProStreet",
                    "console-name": "PAL Playstation 2",
                    "loose-price": 1160,
                    "cib-price": 1200,
                    "new-price": 1500,
                    "graded-price": 1800,
                    "box-only-price": 0,
                    "manual-only-price": 250,
                },
            )

        self.client.app.state.pricecharting.token = "test-token"
        transport = httpx.MockTransport(prices)
        with patch(
            "app.main.httpx.Client",
            side_effect=[httpx.Client(transport=transport), httpx.Client(transport=transport)],
        ):
            response = self.client.post(path, json={})
            repeat = self.client.post(path, json={})
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data, repeat.json())
        self.assertEqual(data["matched_by"], "gtin")
        self.assertEqual(data["rate_date"], "2026-12-24")
        self.assertEqual(data["prices"]["manual-only-price"], {"usd_cents": 250, "pln_grosz": 1003})
        self.assertNotIn("box-only-price", data["prices"])
        self.assertEqual(data["product"]["url"], "https://www.pricecharting.com/game/123")
        self.assertEqual(calls.count(("www.pricecharting.com", "/api/product")), 1)
        self.assertNotIn("test-token", response.text)

    def test_pricecharting_requires_a_choice_for_a_different_release(self):
        detail = self.add_game()
        path = f"/api/collection/{detail['item']['id']}/valuation"
        pal = {
            "id": "123",
            "product-name": "Need for Speed: ProStreet",
            "console-name": "PAL Playstation 2",
            "upc": "0045496900069",
        }
        other_platform = {**pal, "id": "124", "console-name": "Xbox 360"}

        def prices(request):
            if request.url.host == "api.nbp.pl":
                return httpx.Response(503)
            params = dict(request.url.params)
            if request.url.path == "/api/products":
                self.assertEqual(params, {"t": "test-token", "q": "Need for Speed: ProStreet PlayStation 2"})
                return httpx.Response(200, json={"status": "success", "products": [pal, other_platform]})
            return httpx.Response(200, json={"status": "success", **pal, "loose-price": 950})

        self.client.app.state.pricecharting.token = "test-token"
        transport = httpx.MockTransport(prices)
        with (
            patch(
                "app.main.httpx.Client",
                side_effect=[httpx.Client(transport=transport), httpx.Client(transport=transport)],
            ),
            patch("app.pricecharting.time.sleep"),
        ):
            results = self.client.post(path, json={}).json()
            selected = self.client.post(path, json={"pricecharting_id": "123"}).json()
        self.assertEqual([product["id"] for product in results["candidates"]], ["123"])
        self.assertNotIn("prices", results)
        self.assertEqual(selected["matched_by"], "selected")
        self.assertEqual(selected["prices"]["loose-price"], {"usd_cents": 950, "pln_grosz": None})

    def test_pricecharting_without_token_and_bad_product_id(self):
        detail = self.add_game()
        path = f"/api/collection/{detail['item']['id']}/valuation"
        self.client.app.state.pricecharting.token = ""
        with patch("app.main.httpx.Client", side_effect=AssertionError("No request should leave GameVault")):
            self.assertEqual(self.client.post(path, json={}).status_code, 503)
            self.assertEqual(
                self.client.post(path, json={"pricecharting_id": "https://example.test/1"}).status_code, 422
            )

    def test_zxing_route_and_local_lookup_have_separate_empty_states(self):
        with (
            patch("app.main.scan_barcodes", return_value={"codes": [{"value": "0045496900069"}]}),
            patch("app.main.read_vision", side_effect=AssertionError("Scanning must not call Ollama")),
        ):
            response = self.client.post(
                "/api/scan-barcodes", files=[("images", ("test.jpg", b"sample", "image/jpeg"))]
            )
        self.assertEqual(response.json()["codes"][0]["value"], "0045496900069")
        result = self.client.post("/api/lookup", json={"gtin": "0045496900069"}).json()
        self.assertEqual((result["scope"], result["outcome"]), ("local", "not_found"))
        self.assertEqual(self.client.post("/api/scan-barcodes", json={}).status_code, 415)

    @patch.dict("app.catalog.GAME_BARCODES", TEST_CODES, clear=True)
    def test_configured_barcode_offers_a_form_candidate_offline(self):
        with patch("app.main.catalog_lookup", side_effect=AssertionError("Confirmed code should work offline")):
            for value in ("0711719243168", "711719243168"):
                result = self.client.post("/api/lookup", json={"gtin": value, "online": True}).json()
                self.assertEqual(result["scope"], "local")
                self.assertEqual(result["outcome"], "matched")
                candidate = result["candidates"][0]
                self.assertEqual(
                    (candidate["title"], candidate["platform"], candidate["kind"]),
                    ("Sample Game", "PS3", "game"),
                )
        self.assertEqual(self.client.get("/api/collection").json(), [])

    @patch.dict("app.catalog.GAME_BARCODES", TEST_CODES, clear=True)
    def test_confirmed_regional_barcode_includes_release_details(self):
        code = "5030917086922"
        with patch("app.main.catalog_lookup", side_effect=AssertionError("Confirmed code should work offline")):
            result = self.client.post("/api/lookup", json={"gtin": code, "online": True}).json()
            conflict = self.client.post("/api/lookup", json={"gtin": code, "platform": "PS4"}).json()

        self.assertEqual((result["scope"], result["outcome"]), ("local", "matched"))
        (candidate,) = result["candidates"]
        self.assertEqual(
            (candidate["title"], candidate["platform"], candidate["region"], candidate["disc_code"]),
            ("Example release", "PS3", "Polska", "BLES-01034"),
        )
        self.assertEqual(candidate["source_ids"], [result["sources"][0]["id"]])
        self.assertEqual((conflict["outcome"], conflict["candidates"]), ("conflict", []))
        self.assertEqual(self.client.get("/api/collection").json(), [])

    def test_collection_and_wishlist_artwork(self):
        cover = "https://images.igdb.com/igdb/image/upload/t_cover_big/co104.jpg"
        game = {"title": "Call of Duty", "kind": "game", "cover_path": cover}
        response = self.client.post("/api/collection", json={"product": game, "item": {"status": "wishlist"}})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["product"]["image_url"], cover)
        self.assertEqual(self.client.get("/api/collection?status=wishlist").json()[0]["image_url"], cover)
        item_id = response.json()["item"]["id"]
        response = self.client.patch(f"/api/collection/{item_id}", json={"product": {**game, "cover_path": None}})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()["product"]["image_url"])
        game["cover_path"] = "https://images.igdb.com.example.test/cover.jpg"
        self.assertEqual(self.client.post("/api/collection", json={"product": game}).status_code, 422)

        model = self.client.post(
            "/api/collection",
            json={
                "product": {"title": "Sony PlayStation 3 Slim", "kind": "console", "model_code": "CECH-2004A"},
            },
        ).json()["product"]
        self.assertIsNone(model["image_kind"])
        self.assertIsNone(model["image_url"])

    def test_retired_images_are_not_served_or_accepted(self):
        product = {"title": "Test controller", "kind": "accessory"}
        new_item = self.client.post("/api/collection", json={"product": product}).json()
        item_id = new_item["item"]["id"]
        photo = "/images/models/sharp-shooter.webp"
        result = self.client.patch(
            f"/api/collection/{item_id}", json={"product": {**product, "cover_path": photo}}
        )
        self.assertEqual(result.status_code, 422)
        self.assertEqual(self.client.get(photo).status_code, 404)
        self.client.app.state.db.update_product(new_item["product"]["id"], {"cover_path": photo})
        self.assertIsNone(self.client.get("/api/gallery").json()[0]["image_url"])
        self.assertIsNone(self.client.get("/api/collection").json()[0]["cover_path"])

    def test_optional_private_catalog(self):
        from app.catalog import load_reference_catalog

        self.assertEqual(load_reference_catalog(None), ({}, {}))
        path = Path(self.temp.name) / "catalog.json"
        path.write_text(
            json.dumps(
                {
                    "models": {
                        "TEST100": ["TEST-100", "Example device", "console", "PS3", "https://example.test"]
                    },
                    "game_barcodes": TEST_CODES,
                }
            ),
            encoding="utf-8",
        )
        models, codes = load_reference_catalog(str(path))
        self.assertEqual(codes["00711719243168"][0]["title"], "Sample Game")
        with patch.dict("app.catalog.MODELS", models, clear=True):
            result = self.client.post("/api/lookup", json={"model_code": "TEST 100"}).json()
            self.assertEqual(result["outcome"], "matched")
            self.assertEqual(result["candidates"][0]["model_code"], "TEST-100")

    def test_empty_install_and_cover_lookup_by_title(self):
        for url in ("/api/collection", "/api/gallery", "/api/gallery?status=wishlist"):
            self.assertEqual(self.client.get(url).json(), [])
        url = "https://raw.githubusercontent.com/libretro-thumbnails/Sony_-_PlayStation_2/master/Named_Boxarts/Sample%20Game.png"
        product = {"title": "Sample Game", "kind": "game", "platform": "PS2"}
        self.assertEqual(self.client.post("/api/collection", json={"product": product}).status_code, 201)
        with patch(
            "app.covers.libretro_index", return_value={"sample game": [("europe", "Sample Game.png", url)]}
        ):
            self.assertEqual(self.client.post("/api/collection/covers", json={}).json()["saved"], 1)
        self.assertEqual(self.client.get("/api/gallery").json()[0]["image_url"], url)

    def test_save_bundle_without_code_and_confirm_gtin_for_existing_release(self):
        bundle = self.client.post(
            "/api/collection",
            json={
                "product": {"title": "Call of Duty: Black Ops III", "kind": "game", "platform": "PS4"},
                "item": {"from_bundle": True},
            },
        ).json()
        self.assertTrue(bundle["item"]["from_bundle"])
        self.assertEqual(bundle["identifiers"], [])
        lookup = self.client.post("/api/lookup", json={"name": "Black Ops 3", "platform": "PS4"}).json()
        self.assertEqual(lookup["local_candidates"][0]["id"], bundle["product"]["id"])

        created = self.client.post(
            "/api/collection",
            json={
                "product_id": bundle["product"]["id"],
                "confirmed_gtin": "0045496900069",
            },
        )
        self.assertEqual(created.status_code, 201)
        lookup = self.client.post("/api/lookup", json={"gtin": "045496900069"}).json()
        self.assertEqual(lookup["outcome"], "matched")
        self.assertTrue(lookup["local_candidates"][0]["identifier_verified"])
