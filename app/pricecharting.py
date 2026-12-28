"""Private PriceCharting lookups and USD to PLN conversion."""

import re
import time
from collections import OrderedDict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from threading import Lock

import httpx

from .identifiers import normalize_gtin
from .lookup import canonical_platform, normalized, title_key

API = "https://www.pricecharting.com/api"
NBP_USD = "https://api.nbp.pl/api/exchangerates/rates/a/usd/"
PRICE_KEYS = ("loose-price", "cib-price", "new-price", "graded-price", "box-only-price", "manual-only-price")
PRODUCT_ID = r"[0-9]{1,16}"


class PriceChartingError(Exception):
    pass


class PriceCharting:
    def __init__(self, token: str):
        self.token = token.strip()
        self._lock = Lock()
        self._next_request = 0.0
        self._cache = OrderedDict()

    def get(self, client, endpoint, **query):
        key = (endpoint, *query.items())
        with self._lock:
            cached = self._cache.get(key)
            if cached and time.monotonic() < cached[0]:
                self._cache.move_to_end(key)
                return cached[1]
            time.sleep(max(0, self._next_request - time.monotonic()))
            self._next_request = time.monotonic() + 1.05
            data = self._fetch(client, endpoint, query)
            self._cache[key] = (time.monotonic() + 3600, data)
            self._cache.move_to_end(key)
            if len(self._cache) > 128:
                self._cache.popitem(last=False)
            return data

    def _fetch(self, client, endpoint, query):
        try:
            response = client.get(f"{API}/{endpoint}", params={"t": self.token, **query})
            if response.status_code in (401, 403):
                raise PriceChartingError("PriceCharting odrzuciło dostęp. Sprawdź token i abonament.")
            if response.status_code == 429:
                raise PriceChartingError("PriceCharting zgłosiło limit zapytań. Spróbuj ponownie za chwilę.")
            data = response.json()
            if isinstance(data, dict):
                if 400 <= response.status_code < 500 and data.get("status") == "error":
                    message = str(data.get("error-message", "")).casefold()
                    if "token" in message or "subscription" in message:
                        raise PriceChartingError("PriceCharting odrzuciło dostęp. Sprawdź token i abonament.")
                    if response.status_code == 404 or re.search(
                        r"(not found|no match|could not find|couldn't find|unable to find)", message
                    ):
                        return None
                if response.is_success and data.get("status") == "success":
                    return data
        except (httpx.HTTPError, ValueError):
            pass
        raise PriceChartingError("Nie udało się pobrać danych z PriceCharting. Spróbuj ponownie za chwilę.")


def item_barcode(detail):
    if detail["item"]["from_bundle"]:
        return None
    all_codes = {}
    verified_codes = {}
    for identifier in detail["identifiers"]:
        if identifier["type"] not in ("gtin", "ean13", "upc"):
            continue
        value = identifier["value"]
        key = identifier["canonical_value"]
        # PriceCharting uses the same lookup argument for UPC-A and European EANs.
        value = key[-12:] if len(value) >= 12 and key.startswith("00") else value
        all_codes[key] = value
        if identifier["verified"]:
            verified_codes[key] = value
    codes = verified_codes or all_codes
    return next(iter(codes.values())) if len(codes) == 1 else None


def candidate(row, platform):
    if not isinstance(row, dict):
        return None
    product_id = row.get("id", "")
    title = row.get("product-name")
    console = row.get("console-name")
    if not isinstance(product_id, str) or not re.fullmatch(PRODUCT_ID, product_id):
        return None
    if not isinstance(title, str) or not title.strip() or not isinstance(console, str) or not console.strip():
        return None
    system = re.sub(r"^(?:pal|jp|japan|ntsc)\s+", "", console.strip(), flags=re.I)
    source_platform = "PS1" if system.casefold() == "playstation" else canonical_platform(system)
    if platform and normalized(source_platform) != normalized(platform):
        return None
    upc = row.get("upc")
    if not isinstance(upc, str) or not re.fullmatch(r"[0-9]{8}|[0-9]{12,14}", upc):
        upc = None
    return {
        "id": product_id,
        "title": title,
        "platform": console,
        "upc": upc,
        "url": f"https://www.pricecharting.com/game/{product_id}",
    }


def usd_rate(client):
    try:
        response = client.get(NBP_USD)
        response.raise_for_status()
        rate = response.json()["rates"][0]
        value = Decimal(str(rate["mid"]))
        if value.is_finite() and value > 0:
            return value, date.fromisoformat(rate["effectiveDate"]).isoformat()
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, InvalidOperation):
        pass
    return None, None


def quote(client, product, row, matched_by):
    price_values = {key: row.get(key) for key in PRICE_KEYS}
    prices = {
        key: {"usd_cents": value, "pln_grosz": None}
        for key, value in price_values.items()
        if type(value) is int and value > 0
    }
    rate, rate_date = usd_rate(client) if prices else (None, None)
    if rate is not None:
        for price in prices.values():
            price["pln_grosz"] = int((price["usd_cents"] * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return {"product": product, "prices": prices, "matched_by": matched_by, "rate_date": rate_date}


def valuation(provider, client, detail, product_id):
    release = detail["product"]
    platform = release["platform"]
    if product_id:
        row = provider.get(client, "product", id=product_id)
        product = candidate(row, platform)
        if product and product["id"] == product_id:
            return quote(client, product, row, "selected")
        return {"candidates": []}

    code = item_barcode(detail)
    if code:
        row = provider.get(client, "product", upc=code)
        product = candidate(row, platform)
        if (
            product
            and title_key(product["title"]) == title_key(release["title"])
            and (not product["upc"] or normalize_gtin(code) == product["upc"].zfill(14))
        ):
            return quote(client, product, row, "gtin")

    # Only public release attributes go to the provider. Copy details stay in GameVault.
    search_platform = {
        "PS1": "PlayStation",
        "PS2": "PlayStation 2",
        "PS3": "PlayStation 3",
        "PS4": "PlayStation 4",
        "PS5": "PlayStation 5",
        "PS Vita": "PlayStation Vita",
    }
    query = " ".join(
        filter(None, (release["title"], release["model_code"], search_platform.get(platform, platform)))
    )
    data = provider.get(client, "products", q=query)
    rows = data.get("products") if data is not None else []
    if not isinstance(rows, list):
        raise PriceChartingError("PriceCharting zwróciło nieprawidłową listę produktów.")
    products = {}
    for row in rows:
        if product := candidate(row, platform):
            products.setdefault(product["id"], product)
    return {"candidates": list(products.values())[:10]}
