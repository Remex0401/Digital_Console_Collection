import csv
import io
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

try:
    from fastapi.testclient import TestClient
    from app.main import create_app
except ModuleNotFoundError as error:
    if error.name not in {"fastapi", "pydantic", "starlette"}:
        raise
    TestClient = None


@unittest.skipIf(TestClient is None, "Install requirements.txt to run HTTP integration tests")
class APITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.client = TestClient(create_app(self.temp.name))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def add_game(self):
        response = self.client.post("/api/collection", json={"product": {"title": "Need for Speed: ProStreet", "kind": "game", "platform": "PS2"}, "item": {"purchase_price_grosz": 1500, "notes": "=1+1"}, "identifiers": [{"type": "ean13", "value": "5035224064908"}]})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_health_and_static_ui(self):
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        self.assertIn("Moja kolekcja", self.client.get("/").text)
        self.assertEqual(self.client.get("/app.js").status_code, 200)
        self.assertEqual(self.client.get("/style.css").status_code, 200)

    def test_crud_and_filters(self):
        detail = self.add_game()
        item_id = detail["item"]["id"]
        self.assertEqual(len(self.client.get("/api/collection?platform=PS2&kind=game").json()), 1)
        self.assertEqual(self.client.get("/api/collection?platform=PS5").json(), [])
        response = self.client.patch(f"/api/collection/{item_id}", json={"item": {"status": "wishlist", "notes": "edited"}})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["item"]["notes"], "edited")
        self.assertEqual(len(self.client.get("/api/collection?status=wishlist").json()), 1)
        self.assertEqual(self.client.delete(f"/api/collection/{item_id}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/collection/{item_id}").status_code, 404)

    def test_copy_and_local_lookup(self):
        detail = self.add_game()
        with patch("app.main.resolve", side_effect=AssertionError("Local match should not use external services")):
            result = self.client.post("/api/lookup", json={"gtin": "5035224064908", "online": True})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "exact")
        product = result.json()["local_candidates"][0]
        self.assertEqual(product["id"], detail["product"]["id"])
        copy = self.client.post("/api/collection", json={"product_id": product["id"], "item": {"notes": "second copy"}})
        self.assertEqual(copy.status_code, 201, copy.text)
        self.assertEqual(len(self.client.get("/api/collection").json()), 2)

    def test_invalid_requests(self):
        response = self.client.post("/api/collection", json={"product": {"title": "   ", "kind": "game"}})
        self.assertEqual(response.status_code, 422)
        response = self.client.post("/api/lookup", json={"gtin": "5035224064909"})
        self.assertEqual(response.status_code, 422)
        response = self.client.post("/api/lookup", json={"serial_number": "PRIVATE-TEST"})
        self.assertEqual(response.status_code, 422)
        response = self.client.post("/api/collection", json={"product": {"title": "Game", "kind": "game"}, "item": {"purchase_price_grosz": -1}})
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
        with sqlite3.connect(path) as connection:
            self.assertEqual(connection.execute("SELECT title FROM products").fetchone()[0], "Need for Speed: ProStreet")

    def test_cross_origin_mutation_is_rejected(self):
        detail = self.add_game()
        response = self.client.delete(f'/api/collection/{detail["item"]["id"]}', headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(len(self.client.get("/api/collection").json()), 1)

    def test_photo_returns_draft_without_saving_or_online_search(self):
        buffer = io.BytesIO()
        Image.new("RGB", (40, 40)).save(buffer, format="JPEG")
        raw = {"title": "PlayStation 5", "kind": "console", "platform": "PS5", "model_code": "CFI-1016A", "model_evidence": "MODEL NO. CFI-1016A"}
        with patch.dict(os.environ, {"OLLAMA_URL": "http://ollama.test"}), patch("app.main.read_vision", return_value=raw), patch("app.main.resolve", side_effect=AssertionError("Photo should not perform web lookup")):
            response = self.client.post("/api/identify-image", files=[("images", ("test.jpg", buffer.getvalue(), "image/jpeg"))])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["product"]["model_code"], "CFI-1016A")
        self.assertEqual(self.client.get("/api/collection").json(), [])

    def test_photo_errors_are_safe(self):
        with patch.dict(os.environ, {"OLLAMA_URL": ""}):
            response = self.client.post("/api/identify-image", files=[("images", ("fake.jpg", b"not an image", "image/jpeg"))])
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.client.post("/api/identify-image", json={}).status_code, 415)
