"""SQLite storage for product releases and separately owned copies."""

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .identifiers import normalize_code, normalize_gtin
from .lookup import title_key


SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN ('game', 'console', 'accessory', 'bundle')),
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    platform TEXT,
    edition TEXT,
    region TEXT,
    packaging_language TEXT,
    game_language TEXT,
    release_year INTEGER,
    publisher TEXT,
    manufacturer TEXT,
    model_code TEXT,
    factory_storage_gb INTEGER CHECK(factory_storage_gb >= 0),
    cover_path TEXT,
    igdb_id INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE IF NOT EXISTS identifiers (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    type TEXT NOT NULL CHECK(type IN ('ean13', 'upc', 'gtin', 'disc_serial', 'model_code', 'manufacturer_product_code')),
    value TEXT NOT NULL,
    canonical_value TEXT NOT NULL,
    source_url TEXT,
    verified INTEGER NOT NULL DEFAULT 0 CHECK(verified IN (0, 1)),
    UNIQUE(product_id, type, value)
) STRICT;
CREATE INDEX IF NOT EXISTS identifiers_lookup ON identifiers(type, canonical_value);

CREATE TABLE IF NOT EXISTS collection (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    status TEXT NOT NULL DEFAULT 'owned' CHECK(status IN ('owned', 'wishlist')),
    has_disc INTEGER CHECK(has_disc IN (0, 1)),
    has_box INTEGER CHECK(has_box IN (0, 1)),
    has_manual INTEGER CHECK(has_manual IN (0, 1)),
    from_bundle INTEGER NOT NULL DEFAULT 0 CHECK(from_bundle IN (0, 1)),
    condition TEXT,
    serial_number TEXT,
    production_code TEXT,
    current_storage_gb INTEGER CHECK(current_storage_gb >= 0),
    purchase_price_grosz INTEGER CHECK(purchase_price_grosz >= 0),
    purchase_date TEXT,
    notes TEXT,
    own_photo_path TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;
CREATE INDEX IF NOT EXISTS collection_product ON collection(product_id);

CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    title TEXT,
    verified_at TEXT,
    notes TEXT
) STRICT;
CREATE INDEX IF NOT EXISTS sources_product ON sources(product_id);
"""

PRODUCT_FIELDS = frozenset((
    "kind", "title", "platform", "edition", "region", "packaging_language", "game_language",
    "release_year", "publisher", "manufacturer", "model_code", "factory_storage_gb", "cover_path", "igdb_id",
))
ITEM_FIELDS = frozenset((
    "status", "has_disc", "has_box", "has_manual", "from_bundle", "condition", "serial_number", "production_code",
    "current_storage_gb", "purchase_price_grosz", "purchase_date", "notes", "own_photo_path",
))
IDENTIFIER_TYPES = frozenset(("ean13", "upc", "gtin", "disc_serial", "model_code", "manufacturer_product_code"))


def fields(data: dict, allowed: frozenset) -> dict:
    if data.keys() - allowed:
        raise ValueError(f"Nieznane pola: {', '.join(sorted(data.keys() - allowed))}")
    return data.copy()


def canonical_identifier(kind: str, value: str) -> str:
    if kind not in IDENTIFIER_TYPES:
        raise ValueError("Nieznany typ identyfikatora produktu.")
    if kind in ("gtin", "ean13", "upc"):
        if kind == "ean13" and len(value.strip()) != 13:
            raise ValueError("EAN-13 musi mieć 13 cyfr.")
        if kind == "upc" and len(value.strip()) != 12:
            raise ValueError("UPC-A musi mieć 12 cyfr.")
        return normalize_gtin(value)
    return re.sub(r"[^A-Z0-9]", "", normalize_code(value))


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
            connection.execute("BEGIN IMMEDIATE")
            if "from_bundle" not in {row["name"] for row in connection.execute("PRAGMA table_info(collection)")}:
                connection.execute("ALTER TABLE collection ADD COLUMN from_bundle INTEGER NOT NULL DEFAULT 0 CHECK(from_bundle IN (0, 1))")

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.create_function("casefold", 1, lambda value: (value or "").casefold(), deterministic=True)
        connection.create_function("title_key", 1, title_key, deterministic=True)
        connection.create_function("code_key", 1, lambda value: re.sub(r"[^A-Z0-9]", "", (value or "").upper()), deterministic=True)
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _insert(connection, table: str, data: dict) -> int:
        # All table and column names are selected by internal whitelists; values are bound.
        columns = ", ".join(data)
        placeholders = ", ".join("?" for _ in data)
        return connection.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(data.values())).lastrowid

    def add_item(self, item: dict, *, product: dict | None = None, product_id: int | None = None,
                 identifiers: list[dict] | None = None, sources: list[dict] | None = None,
                 confirmed_gtin: str | None = None) -> int:
        """Create a copy and optionally its product in one transaction."""
        if (product is None) == (product_id is None):
            raise ValueError("Podaj nowy produkt albo ID istniejącego produktu.")
        if product is None and (identifiers or sources):
            raise ValueError("Identyfikatory i źródła należy przypisywać do nowego produktu.")
        item = fields(item, ITEM_FIELDS)
        with self.connect() as connection:
            if product is not None:
                product = fields(product, PRODUCT_FIELDS)
                if not product.get("title") or not product.get("kind"):
                    raise ValueError("Produkt wymaga nazwy i typu.")
                product_id = self._insert(connection, "products", product)
                for identifier in identifiers or []:
                    identifier = fields(identifier, frozenset(("type", "value", "source_url", "verified")))
                    identifier["canonical_value"] = canonical_identifier(identifier["type"], identifier["value"])
                    self._insert(connection, "identifiers", {"product_id": product_id, **identifier})
                for source in sources or []:
                    source = fields(source, frozenset(("url", "title", "verified_at", "notes")))
                    self._insert(connection, "sources", {"product_id": product_id, **source})
            elif confirmed_gtin is not None:
                canonical = normalize_gtin(confirmed_gtin)
                result = connection.execute(
                    "UPDATE identifiers SET verified=1 WHERE product_id=? AND canonical_value=? AND type IN ('gtin','ean13','upc')",
                    (product_id, canonical),
                )
                if not result.rowcount:
                    self._insert(connection, "identifiers", {
                        "product_id": product_id, "type": "gtin", "value": confirmed_gtin,
                        "canonical_value": canonical, "verified": True,
                    })
            return self._insert(connection, "collection", {"product_id": product_id, **item})

    def get_item(self, item_id: int) -> dict | None:
        with self.connect() as connection:
            item = connection.execute("SELECT * FROM collection WHERE id=?", (item_id,)).fetchone()
            if item is None:
                return None
            product_id = item["product_id"]
            product = connection.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
            identifiers = connection.execute("SELECT * FROM identifiers WHERE product_id=? ORDER BY id", (product_id,)).fetchall()
            sources = connection.execute("SELECT * FROM sources WHERE product_id=? ORDER BY id", (product_id,)).fetchall()
            return {"item": dict(item), "product": dict(product), "identifiers": [dict(row) for row in identifiers], "sources": [dict(row) for row in sources]}

    def list_items(self, *, query: str = "", platform: str = "", kind: str = "", status: str = "") -> list[dict]:
        conditions, params = [], []
        if query:
            conditions.append("instr(casefold(p.title), casefold(?)) > 0")
            params.append(query)
        for column, value in (("p.platform", platform), ("p.kind", kind), ("c.status", status)):
            if value:
                conditions.append(f"{column}=?")
                params.append(value)
        statement = "SELECT c.*, p.title, p.kind, p.platform, p.edition, p.model_code, p.cover_path FROM collection c JOIN products p ON c.product_id=p.id"
        if conditions:
            statement += " WHERE " + " AND ".join(conditions)
        with self.connect() as connection:
            return [dict(row) for row in connection.execute(statement + " ORDER BY casefold(p.title), c.id", params)]

    def find_identifier(self, kind: str, value: str) -> list[dict]:
        canonical = canonical_identifier(kind, value)
        if kind in ("gtin", "ean13", "upc"):
            sql = "SELECT p.*, MAX(i.verified) AS identifier_verified FROM products p JOIN identifiers i ON p.id=i.product_id WHERE i.type IN ('gtin','ean13','upc') AND i.canonical_value=? GROUP BY p.id"
            params = (canonical,)
        elif kind == "model_code":
            sql = "SELECT p.*, COALESCE(MAX(i.verified), 0) AS identifier_verified FROM products p LEFT JOIN identifiers i ON p.id=i.product_id AND i.type=? AND i.canonical_value=? WHERE code_key(p.model_code)=? OR i.id IS NOT NULL GROUP BY p.id"
            params = (kind, canonical, canonical)
        else:
            sql = "SELECT p.*, MAX(i.verified) AS identifier_verified FROM products p JOIN identifiers i ON p.id=i.product_id WHERE i.type=? AND i.canonical_value=? GROUP BY p.id"
            params = (kind, canonical)
        with self.connect() as connection:
            return [dict(row) for row in connection.execute(sql + " ORDER BY p.id", params)]

    def find_products(self, title: str, platform: str = "") -> list[dict]:
        """Search cached releases, including those with no owned copy."""
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM products WHERE title_key(?) <> '' AND instr(title_key(title), title_key(?)) > 0 AND (?='' OR platform=?) ORDER BY casefold(title), id",
                (title, title, platform, platform),
            )
            return [dict(row) for row in rows]

    def update_item(self, item_id: int, changes: dict) -> bool:
        return self._update("collection", item_id, fields(changes, ITEM_FIELDS))

    def update_product(self, product_id: int, changes: dict) -> bool:
        return self._update("products", product_id, fields(changes, PRODUCT_FIELDS))

    def _update(self, table: str, record_id: int, changes: dict) -> bool:
        if not changes:
            raise ValueError("Nie podano zmian.")
        with self.connect() as connection:
            return self._update_record(connection, table, record_id, changes)

    @staticmethod
    def _update_record(connection, table: str, record_id: int, changes: dict) -> bool:
        assignments = ", ".join(f"{column}=?" for column in changes)
        return connection.execute(f"UPDATE {table} SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE id=?", (*changes.values(), record_id)).rowcount == 1

    def edit_item(self, item_id: int, *, item: dict | None = None, product: dict | None = None,
                  identifiers: list[dict] | None = None) -> bool:
        """Edit an item and its shared product atomically; preserve existing sources."""
        item = fields(item or {}, ITEM_FIELDS)
        product = fields(product or {}, PRODUCT_FIELDS)
        if not item and not product and identifiers is None:
            raise ValueError("Nie podano zmian.")
        with self.connect() as connection:
            row = connection.execute("SELECT product_id FROM collection WHERE id=?", (item_id,)).fetchone()
            if row is None:
                return False
            product_id = row["product_id"]
            if item:
                self._update_record(connection, "collection", item_id, item)
            if product:
                self._update_record(connection, "products", product_id, product)
            if identifiers is not None:
                connection.execute("DELETE FROM identifiers WHERE product_id=?", (product_id,))
                for identifier in identifiers:
                    identifier = fields(identifier, frozenset(("type", "value", "source_url", "verified")))
                    identifier["canonical_value"] = canonical_identifier(identifier["type"], identifier["value"])
                    self._insert(connection, "identifiers", {"product_id": product_id, **identifier})
            return True

    def backup(self, path: str | Path) -> None:
        """Include committed WAL data in a consistent SQLite snapshot."""
        with self.connect() as source:
            destination = sqlite3.connect(path)
            try:
                source.backup(destination)
            finally:
                destination.close()

    def delete_item(self, item_id: int) -> bool:
        # Keep the known release for future local lookups, even after deleting its last copy.
        with self.connect() as connection:
            return connection.execute("DELETE FROM collection WHERE id=?", (item_id,)).rowcount == 1
