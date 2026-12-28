"""SQLite storage for product releases and separately owned copies."""

import json
import re
import sqlite3
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

from .backup import snapshot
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
    manual_not_applicable INTEGER NOT NULL DEFAULT 0 CHECK(manual_not_applicable IN (0, 1)),
    from_bundle INTEGER NOT NULL DEFAULT 0 CHECK(from_bundle IN (0, 1)),
    barcode_not_applicable INTEGER NOT NULL DEFAULT 0 CHECK(barcode_not_applicable IN (0, 1)),
    condition TEXT,
    serial_number TEXT,
    production_code TEXT,
    current_storage_gb INTEGER CHECK(current_storage_gb >= 0),
    purchase_price_grosz INTEGER CHECK(purchase_price_grosz >= 0),
    purchase_date TEXT,
    notes TEXT,
    wishlist_links TEXT NOT NULL DEFAULT '[]',
    own_photo_path TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;
CREATE INDEX IF NOT EXISTS collection_product ON collection(product_id);

CREATE TABLE IF NOT EXISTS item_photos (
    item_id INTEGER PRIMARY KEY REFERENCES collection(id) ON DELETE CASCADE,
    jpeg BLOB NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS public_covers (
    item_id INTEGER PRIMARY KEY REFERENCES item_photos(item_id) ON DELETE CASCADE,
    preview BLOB NOT NULL,
    token TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16))))
) STRICT;

CREATE TRIGGER IF NOT EXISTS unpublish_replaced_photo
AFTER UPDATE OF jpeg ON item_photos BEGIN
    DELETE FROM public_covers WHERE item_id=NEW.item_id;
END;

CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gtin TEXT NOT NULL,
    canonical_gtin TEXT NOT NULL UNIQUE,
    title TEXT,
    platform TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS draft_photos (
    draft_id INTEGER PRIMARY KEY REFERENCES drafts(id) ON DELETE CASCADE,
    jpeg BLOB NOT NULL
) STRICT;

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

PRODUCT_FIELDS = frozenset(
    (
        "kind",
        "title",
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
        "cover_path",
        "igdb_id",
    )
)
ITEM_FIELDS = frozenset(
    (
        "status",
        "has_disc",
        "has_box",
        "has_manual",
        "manual_not_applicable",
        "from_bundle",
        "condition",
        "serial_number",
        "production_code",
        "current_storage_gb",
        "purchase_price_grosz",
        "purchase_date",
        "notes",
        "wishlist_links",
        "barcode_not_applicable",
    )
)
IDENTIFIER_TYPES = frozenset(("ean13", "upc", "gtin", "disc_serial", "model_code", "manufacturer_product_code"))


def fields(data: dict, allowed: frozenset) -> dict:
    if data.keys() - allowed:
        raise ValueError(f"Nieznane pola: {', '.join(sorted(data.keys() - allowed))}")
    return data.copy()


def item_storage_fields(data: dict) -> dict:
    item = fields(data, ITEM_FIELDS)
    if "wishlist_links" in item:
        item["wishlist_links"] = json.dumps(item["wishlist_links"])
    return item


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


class CatalogConflict(ValueError):
    pass


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DROP TRIGGER IF EXISTS unpublish_reclassified_game")
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(collection)")}
            if "wishlist_links" not in columns:
                connection.execute("ALTER TABLE collection ADD COLUMN wishlist_links TEXT NOT NULL DEFAULT '[]'")
            for column in ("from_bundle", "manual_not_applicable", "barcode_not_applicable"):
                if column not in columns:
                    connection.execute(
                        f"ALTER TABLE collection ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0 CHECK({column} IN (0, 1))"
                    )

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.create_function("casefold", 1, lambda value: (value or "").casefold(), deterministic=True)
        connection.create_function("title_key", 1, title_key, deterministic=True)
        connection.create_function(
            "code_key", 1, lambda value: re.sub(r"[^A-Z0-9]", "", (value or "").upper()), deterministic=True
        )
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
        return connection.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(data.values())
        ).lastrowid

    def add_item(
        self,
        item: dict,
        *,
        product: dict | None = None,
        product_id: int | None = None,
        identifiers: list[dict] | None = None,
        sources: list[dict] | None = None,
        confirmed_gtin: str | None = None,
        draft_id: int | None = None,
    ) -> int:
        """Create a copy and optionally its product in one transaction."""
        if (product is None) == (product_id is None):
            raise ValueError("Podaj nowy produkt albo ID istniejącego produktu.")
        if product is None and (identifiers or sources):
            raise ValueError("Identyfikatory i źródła należy przypisywać do nowego produktu.")
        item = item_storage_fields(item)
        with self.connect() as connection:
            if draft_id is not None or confirmed_gtin is not None:
                connection.execute("BEGIN IMMEDIATE")
            if (
                draft_id is not None
                and not connection.execute("DELETE FROM drafts WHERE id=?", (draft_id,)).rowcount
            ):
                raise ValueError("Szkic został już uzupełniony lub usunięty.")
            if product is not None:
                product = fields(product, PRODUCT_FIELDS)
                if not product.get("title") or not product.get("kind"):
                    raise ValueError("Produkt wymaga nazwy i typu.")
                product_id = self._insert(connection, "products", product)
                for identifier in identifiers or []:
                    identifier = fields(identifier, frozenset(("type", "value", "source_url", "verified")))
                    identifier["canonical_value"] = canonical_identifier(identifier["type"], identifier["value"])
                    if identifier.get("verified") and identifier["type"] in ("gtin", "ean13", "upc"):
                        self._check_gtin(connection, product_id, identifier["canonical_value"])
                    self._insert(connection, "identifiers", {"product_id": product_id, **identifier})
                for source in sources or []:
                    source = fields(source, frozenset(("url", "title", "verified_at", "notes")))
                    self._insert(connection, "sources", {"product_id": product_id, **source})
            elif confirmed_gtin is not None:
                self._bind_gtin(connection, product_id, confirmed_gtin)
            return self._insert(connection, "collection", {"product_id": product_id, **item})

    def get_item(self, item_id: int) -> dict | None:
        with self.connect() as connection:
            connection.execute("BEGIN")
            item = connection.execute("SELECT * FROM collection WHERE id=?", (item_id,)).fetchone()
            if item is None:
                return None
            product_id = item["product_id"]
            product = connection.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
            identifiers = connection.execute(
                "SELECT * FROM identifiers WHERE product_id=? ORDER BY id", (product_id,)
            ).fetchall()
            sources = connection.execute(
                "SELECT * FROM sources WHERE product_id=? ORDER BY id", (product_id,)
            ).fetchall()
            photo = connection.execute("SELECT 1 FROM item_photos WHERE item_id=?", (item_id,)).fetchone()
            return {
                "item": dict(item, wishlist_links=json.loads(item["wishlist_links"])),
                "product": dict(product),
                "identifiers": [dict(row) for row in identifiers],
                "sources": [dict(row) for row in sources],
                "has_photo": photo is not None,
            }

    @staticmethod
    def _check_gtin(connection, product_id, canonical, replace_ids=()):
        codes = "canonical_value=? AND type IN ('gtin','ean13','upc')"
        assigned = {
            row[0]
            for row in connection.execute(
                f"SELECT DISTINCT product_id FROM identifiers WHERE {codes}", (canonical,)
            )
        }
        conflicts = assigned - {product_id}
        if conflicts != set(replace_ids):
            raise CatalogConflict("Kod jest przypisany do innego wydania. Sprawdź aktualne wyniki.")
        return product_id in assigned

    @staticmethod
    def _bind_gtin(connection, product_id, gtin, replace_ids=()):
        canonical = normalize_gtin(gtin)
        already_bound = Database._check_gtin(connection, product_id, canonical, replace_ids)
        codes = "canonical_value=? AND type IN ('gtin','ean13','upc')"
        if replace_ids:
            connection.execute(f"DELETE FROM identifiers WHERE {codes} AND product_id<>?", (canonical, product_id))
        if already_bound:
            connection.execute(
                f"UPDATE identifiers SET verified=1 WHERE {codes} AND product_id=?", (canonical, product_id)
            )
        else:
            Database._insert(
                connection,
                "identifiers",
                {
                    "product_id": product_id,
                    "type": "gtin",
                    "value": gtin,
                    "canonical_value": canonical,
                    "verified": True,
                },
            )

    def bind_gtin(self, product_id, gtin, replace_ids):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if not connection.execute("SELECT 1 FROM products WHERE id=?", (product_id,)).fetchone():
                return False
            self._bind_gtin(connection, product_id, gtin, replace_ids)
            return True

    def unbind_gtin(self, product_id, gtin):
        with self.connect() as connection:
            return (
                connection.execute(
                    "DELETE FROM identifiers WHERE product_id=? AND canonical_value=? AND type IN ('gtin','ean13','upc')",
                    (product_id, normalize_gtin(gtin)),
                ).rowcount
                > 0
            )

    def save_photo(self, item_id: int, jpeg: bytes, preview: bytes) -> None:
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO item_photos(item_id, jpeg) VALUES (?, ?)
                   ON CONFLICT(item_id) DO UPDATE SET jpeg=excluded.jpeg""",
                (item_id, jpeg),
            )
            connection.execute("INSERT INTO public_covers(item_id, preview) VALUES (?, ?)", (item_id, preview))

    def delete_photo(self, item_id: int) -> None:
        with self.connect() as connection:
            connection.execute("DELETE FROM item_photos WHERE item_id=?", (item_id,))

    def get_photo(self, item_id):
        with self.connect() as connection:
            row = connection.execute("SELECT jpeg FROM item_photos WHERE item_id=?", (item_id,)).fetchone()
            return row[0] if row else None

    def list_drafts(self):
        with self.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """SELECT id, gtin, title, platform,
                   EXISTS (SELECT 1 FROM draft_photos WHERE draft_id=drafts.id) AS has_photo
                   FROM drafts ORDER BY id"""
                )
            ]

    def save_draft(self, gtin, title, platform, jpeg=None):
        with self.connect() as connection:
            draft = dict(
                connection.execute(
                    """INSERT INTO drafts(gtin, canonical_gtin, title, platform) VALUES (?, ?, ?, ?)
                   ON CONFLICT(canonical_gtin) DO UPDATE SET
                       title=coalesce(excluded.title, drafts.title), platform=coalesce(excluded.platform, drafts.platform)
                   RETURNING id, gtin, title, platform""",
                    (gtin, normalize_gtin(gtin), title, platform),
                ).fetchone()
            )
            if jpeg is not None:
                connection.execute(
                    """INSERT INTO draft_photos VALUES (?,?)
                                      ON CONFLICT(draft_id) DO UPDATE SET jpeg=excluded.jpeg""",
                    (draft["id"], jpeg),
                )
            return draft

    def get_draft_photo(self, draft_id):
        with self.connect() as connection:
            row = connection.execute("SELECT jpeg FROM draft_photos WHERE draft_id=?", (draft_id,)).fetchone()
            return row[0] if row else None

    def delete_draft(self, draft_id):
        with self.connect() as connection:
            return connection.execute("DELETE FROM drafts WHERE id=?", (draft_id,)).rowcount > 0

    def backfill_photo_previews(self, make_preview: Callable[[bytes], bytes]) -> None:
        """Publish previews for photos saved before automatic publishing."""
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            missing = connection.execute(
                """SELECT f.item_id, f.jpeg FROM item_photos f
                   WHERE NOT EXISTS (SELECT 1 FROM public_covers pc WHERE pc.item_id=f.item_id)"""
            )
            connection.executemany(
                "INSERT INTO public_covers(item_id, preview) VALUES (?, ?)",
                ((item_id, make_preview(jpeg)) for item_id, jpeg in missing),
            )

    def photo_preview(self, token: str):
        with self.connect() as connection:
            row = connection.execute(
                """SELECT pc.preview FROM public_covers pc
                   JOIN collection c ON c.id=pc.item_id
                   WHERE pc.token=? AND c.status IN ('owned','wishlist')""",
                (token,),
            ).fetchone()
            return row[0] if row else None

    def public_releases(self, status: str) -> list[dict]:
        """One card per release in the requested public list."""
        with self.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """SELECT p.title, p.platform, p.kind, p.cover_path, p.model_code, p.packaging_language,
                          min(pc.token) AS photo_token, json_group_array(json(c.wishlist_links)) AS link_groups
                   FROM products p JOIN collection c ON c.product_id=p.id
                   LEFT JOIN public_covers pc ON pc.item_id=c.id
                   WHERE c.status=? GROUP BY p.id
                   ORDER BY casefold(p.title), p.platform, p.id""",
                    (status,),
                )
            ]

    def list_items(self, *, query: str = "", platform: str = "", kind: str = "", status: str = "") -> list[dict]:
        conditions, params = [], []
        query = query.strip()
        if query:
            try:
                gtin = normalize_gtin(query)
            except ValueError:
                gtin = ""
            conditions.append("""(instr(casefold(p.title || ' ' || coalesce(p.edition,'') || ' ' || coalesce(p.model_code,'')), casefold(?)) > 0
                                   OR code_key(p.model_code)=code_key(?) AND code_key(?)<>''
                                   OR EXISTS (SELECT 1 FROM identifiers i WHERE i.product_id=p.id
                                       AND i.canonical_value=CASE WHEN i.type IN ('gtin','ean13','upc') THEN ? ELSE code_key(?) END))""")
            params.extend((query, query, query, gtin, query))
        for column, value in (("p.platform", platform), ("p.kind", kind), ("c.status", status)):
            if value:
                conditions.append(f"{column}=?")
                params.append(value)
        statement = """SELECT c.id, c.product_id, c.status, c.condition, c.purchase_price_grosz,
                          c.has_disc, c.has_box, c.has_manual, c.manual_not_applicable, c.from_bundle,
                          c.barcode_not_applicable, json_array_length(c.wishlist_links) AS offer_count,
                          p.title, p.kind, p.platform, p.edition, p.region, p.packaging_language,
                          p.model_code, p.cover_path,
                          EXISTS (SELECT 1 FROM item_photos WHERE item_id=c.id) AS has_photo
                       FROM collection c JOIN products p ON c.product_id=p.id"""
        if conditions:
            statement += " WHERE " + " AND ".join(conditions)
        with self.connect() as connection:
            connection.execute("BEGIN")
            codes = {}
            for row in connection.execute(
                "SELECT product_id, type, value, canonical_value, verified FROM identifiers ORDER BY id"
            ):
                item = dict(row)
                codes.setdefault(item.pop("product_id"), []).append(item)
            return [
                dict(row, identifiers=codes.get(row["product_id"], []))
                for row in connection.execute(statement + " ORDER BY casefold(p.title), c.id", params)
            ]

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
            return [
                dict(row)
                for row in connection.execute(
                    f"""SELECT release.*, (SELECT count(*) FROM collection WHERE product_id=release.id AND status='owned') AS owned_count,
                    (SELECT id FROM collection WHERE product_id=release.id ORDER BY status, id LIMIT 1) AS item_id
                    FROM ({sql}) release ORDER BY release.id""",
                    params,
                )
            ]

    def find_products(self, title: str, platform: str = "") -> list[dict]:
        """Search cached releases, including those with no owned copy."""
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT p.*, (SELECT count(*) FROM collection WHERE product_id=p.id AND status='owned') AS owned_count,
                   (SELECT id FROM collection WHERE product_id=p.id ORDER BY status, id LIMIT 1) AS item_id
                   FROM products p WHERE title_key(?) <> '' AND instr(title_key(title), title_key(?)) > 0
                   AND (?='' OR platform=?) ORDER BY casefold(title), id""",
                (title, title, platform, platform),
            )
            return [dict(row) for row in rows]

    def export_rows(self):
        with self.connect() as connection:
            connection.execute("BEGIN")
            identifiers, sources = {}, {}
            for row in connection.execute("SELECT product_id, type, value FROM identifiers ORDER BY id"):
                identifiers.setdefault(row["product_id"], []).append(f"{row['type']}: {row['value']}")
            for row in connection.execute("SELECT product_id, url FROM sources ORDER BY id"):
                sources.setdefault(row["product_id"], []).append(row["url"])
            for row in connection.execute(
                "SELECT c.*, p.* FROM collection c JOIN products p ON p.id=c.product_id ORDER BY casefold(p.title), c.id"
            ):
                yield dict(
                    row,
                    identifiers="; ".join(identifiers.get(row["product_id"], [])),
                    sources="; ".join(sources.get(row["product_id"], [])),
                )

    def update_item(self, item_id: int, changes: dict) -> bool:
        return self._update("collection", item_id, item_storage_fields(changes))

    def update_product(self, product_id: int, changes: dict) -> bool:
        return self._update("products", product_id, fields(changes, PRODUCT_FIELDS))

    def fill_missing_cover(self, game: dict, url: str) -> bool:
        with self.connect() as connection:
            result = connection.execute(
                """UPDATE products SET cover_path=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=? AND kind='game' AND title=? AND platform IS ? AND edition IS ?
                     AND region IS ? AND packaging_language IS ? AND coalesce(cover_path, '')=''
                     AND EXISTS (SELECT 1 FROM collection WHERE product_id=products.id)""",
                (
                    url,
                    game["product_id"],
                    game["title"],
                    game["platform"],
                    game["edition"],
                    game["region"],
                    game["packaging_language"],
                ),
            )
            return result.rowcount == 1

    def _update(self, table: str, record_id: int, changes: dict) -> bool:
        if not changes:
            raise ValueError("Nie podano zmian.")
        with self.connect() as connection:
            return self._update_record(connection, table, record_id, changes)

    @staticmethod
    def _update_record(connection, table: str, record_id: int, changes: dict) -> bool:
        assignments = ", ".join(f"{column}=?" for column in changes)
        return (
            connection.execute(
                f"UPDATE {table} SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (*changes.values(), record_id),
            ).rowcount
            == 1
        )

    def edit_item(
        self,
        item_id: int,
        *,
        item: dict | None = None,
        product: dict | None = None,
        identifiers: list[dict] | None = None,
    ) -> bool:
        """Edit an item and its shared product atomically; preserve existing sources."""
        item = item_storage_fields(item or {})
        product = fields(product or {}, PRODUCT_FIELDS)
        if not item and not product and identifiers is None:
            raise ValueError("Nie podano zmian.")
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT product_id FROM collection WHERE id=?", (item_id,)).fetchone()
            if row is None:
                return False
            product_id = row["product_id"]
            if item:
                self._update_record(connection, "collection", item_id, item)
            if product:
                self._update_record(connection, "products", product_id, product)
            if identifiers is not None:
                previous = {
                    row[0]
                    for row in connection.execute(
                        """SELECT canonical_value FROM identifiers WHERE product_id=?
                       AND verified=1 AND type IN ('gtin','ean13','upc')""",
                        (product_id,),
                    )
                }
                connection.execute("DELETE FROM identifiers WHERE product_id=?", (product_id,))
                for identifier in identifiers:
                    identifier = fields(identifier, frozenset(("type", "value", "source_url", "verified")))
                    identifier["canonical_value"] = canonical_identifier(identifier["type"], identifier["value"])
                    if (
                        identifier.get("verified")
                        and identifier["type"] in ("gtin", "ean13", "upc")
                        and identifier["canonical_value"] not in previous
                    ):
                        self._check_gtin(connection, product_id, identifier["canonical_value"])
                    self._insert(connection, "identifiers", {"product_id": product_id, **identifier})
            return True

    def backup(self, path: str | Path) -> None:
        """Include committed WAL data in a consistent SQLite snapshot."""
        snapshot(self.path, Path(path))

    def delete_item(self, item_id: int) -> bool:
        # Keep the known release for future local lookups, even after deleting its last copy.
        with self.connect() as connection:
            return connection.execute("DELETE FROM collection WHERE id=?", (item_id,)).rowcount == 1
