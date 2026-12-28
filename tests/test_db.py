import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.backup import snapshot
from app.db import Database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.db"
        self.db = Database(self.path)

    def test_persistence_and_independent_copies(self):
        first = self.db.add_item(
            {"notes": "pierwsza kopia", "purchase_price_grosz": 1000},
            product={"kind": "game", "title": "Need for Speed: ProStreet", "platform": "PS2"},
            identifiers=[{"type": "ean13", "value": "5035224064908"}],
        )
        product_id = self.db.get_item(first)["product"]["id"]
        second = self.db.add_item({"notes": "druga kopia"}, product_id=product_id)
        reopened = Database(self.path)
        self.assertEqual(len(reopened.list_items()), 2)
        self.assertEqual(reopened.get_item(second)["product"]["id"], product_id)
        self.assertTrue(reopened.update_item(first, {"notes": "zmiana"}))
        self.assertEqual(reopened.get_item(first)["item"]["notes"], "zmiana")
        self.assertEqual(reopened.get_item(second)["item"]["notes"], "druga kopia")

    def test_filters_and_wishlist(self):
        owned = self.db.add_item({}, product={"kind": "game", "title": "Żółta Gra", "platform": "PS1"})
        self.db.add_item(
            {"status": "wishlist"}, product={"kind": "console", "title": "Sony PlayStation 5", "platform": "PS5"}
        )
        self.assertEqual([row["id"] for row in self.db.list_items(query="żÓłTA")], [owned])
        self.assertEqual(len(self.db.list_items(platform="PS5", kind="console", status="wishlist")), 1)
        self.assertEqual(self.db.list_items(query="%"), [])

    def test_rollback_on_invalid_price(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.add_item(
                {"purchase_price_grosz": -1},
                product={"kind": "game", "title": "invalid"},
                identifiers=[{"type": "ean13", "value": "5035224064908"}],
            )
        with self.db.connect() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM products").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT count(*) FROM identifiers").fetchone()[0], 0)

    def test_gtin_match_across_formats_and_editions(self):
        for edition in ("A", "B"):
            self.db.add_item(
                {},
                product={"kind": "accessory", "title": "VR", "edition": edition},
                identifiers=[{"type": "upc", "value": "711719782612"}],
            )
        self.assertEqual(len(self.db.find_identifier("ean13", "0711719782612")), 2)

    def test_model_and_serial_are_distinct(self):
        item_id = self.db.add_item(
            {"serial_number": "PRIVATE-TEST"},
            product={"kind": "console", "title": "PS5", "model_code": "CFI-1016A"},
        )
        self.assertEqual(len(self.db.find_identifier("model_code", "CFI1016A")), 1)
        self.assertEqual(self.db.find_identifier("model_code", "PRIVATE-TEST"), [])
        self.assertEqual(self.db.get_item(item_id)["item"]["serial_number"], "PRIVATE-TEST")

    def test_foreign_keys_and_delete(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.add_item({}, product_id=999)
        item_id = self.db.add_item({}, product={"kind": "console", "title": "PS5", "model_code": "CFI-1016A"})
        self.assertTrue(self.db.delete_item(item_id))
        self.assertFalse(self.db.delete_item(item_id))
        self.assertIsNone(self.db.get_item(item_id))
        self.assertEqual(len(self.db.find_identifier("model_code", "CFI-1016A")), 1)
        self.assertEqual(len(self.db.find_products("ps5")), 1)
        self.assertEqual(self.db.find_products("ps5", "PS2"), [])

    def test_rejects_non_whitelisted_columns(self):
        with self.assertRaises(ValueError):
            self.db.add_item({"id": 500}, product={"kind": "game", "title": "Test"})

    def test_product_update_is_shared(self):
        first = self.db.add_item({}, product={"kind": "game", "title": "Original"})
        product_id = self.db.get_item(first)["product"]["id"]
        second = self.db.add_item({}, product_id=product_id)
        self.assertTrue(self.db.update_product(product_id, {"title": "Corrected"}))
        self.assertEqual(self.db.get_item(second)["product"]["title"], "Corrected")

    def test_edit_is_atomic(self):
        item = self.db.add_item(
            {"notes": "before"},
            product={"kind": "game", "title": "Original"},
            identifiers=[{"type": "ean13", "value": "5035224064908"}],
        )
        with self.assertRaises(ValueError):
            self.db.edit_item(
                item,
                item={"notes": "after"},
                product={"title": "After"},
                identifiers=[{"type": "ean13", "value": "5035224064909"}],
            )
        detail = self.db.get_item(item)
        self.assertEqual(detail["item"]["notes"], "before")
        self.assertEqual(detail["product"]["title"], "Original")
        self.assertEqual(detail["identifiers"][0]["value"], "5035224064908")

    def test_backup_contains_committed_data(self):
        item = self.db.add_item({"serial_number": "PRIVATE-TEST"}, product={"kind": "console", "title": "PS5"})
        backup = Path(self.temp.name) / "backup.sqlite3"
        self.db.backup(backup)
        restored = Database(backup)
        self.assertEqual(restored.get_item(item)["item"]["serial_number"], "PRIVATE-TEST")

    def test_backup_refuses_missing_database(self):
        source = Path(self.temp.name) / "missing.sqlite3"
        with self.assertRaises(sqlite3.OperationalError):
            snapshot(source, Path(self.temp.name) / "empty.sqlite3")
        self.assertFalse(source.exists())

    def test_backup_sees_wal_but_skips_uncommitted_data(self):
        with self.db.connect() as live:
            live.execute("INSERT INTO products(kind, title) VALUES ('game', 'Committed')")
            live.commit()
            live.execute("INSERT INTO products(kind, title) VALUES ('game', 'Pending')")
            backup = self.path.with_name("copy.sqlite3")
            self.db.backup(backup)
            with Database(backup).connect() as restored:
                self.assertEqual([row[0] for row in restored.execute("SELECT title FROM products")], ["Committed"])

    def test_barcode_exception_migration_preserves_existing_copies(self):
        item = self.db.add_item({"notes": "keep"}, product={"kind": "game", "title": "Game"})
        with self.db.connect() as db:
            db.execute("ALTER TABLE collection DROP COLUMN barcode_not_applicable")
        reopened = Database(self.path)
        self.assertEqual(reopened.get_item(item)["item"]["notes"], "keep")
        self.assertEqual(reopened.list_items()[0]["barcode_not_applicable"], 0)
        reopened.update_item(item, {"barcode_not_applicable": True})
        self.assertEqual(Database(self.path).list_items()[0]["barcode_not_applicable"], 1)
