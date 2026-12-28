import os
import unittest
from unittest.mock import patch

import httpx

from app.catalog import catalog_lookup
from app.lookup import LookupInput


class CatalogTests(unittest.TestCase):
    def lookup(self, query, handler, **settings):
        with (
            patch.dict(os.environ, settings, clear=True),
            httpx.Client(transport=httpx.MockTransport(handler)) as client,
        ):
            return catalog_lookup(client, query)

    def test_listings_cannot_certify_barcode_product(self):
        def listing(request):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://example.test/offers",
                            "title": "Gry Kinect Xbox 360",
                            "content": "EAN (GTIN): 5035225102906. The Biggest Loser: Ultimate Workout.",
                        }
                    ]
                },
            )

        request = LookupInput(gtin="5035225102906", platform="PS3")
        result = self.lookup(request, listing, SEARXNG_URL="https://search.test")
        self.assertEqual(result["outcome"], "conflict")
        self.assertEqual(result["candidates"], [])
        self.assertEqual(len(result["sources"]), 1)

    def test_gtin_empty_database_is_distinct_from_limit_and_partial_failure(self):
        query = LookupInput(gtin="5035224064908")

        def check(request):
            self.assertEqual(request.url.params["upc"], query.gtin)
            return httpx.Response(200, json={"code": "OK", "items": []})

        empty = self.lookup(query, check, UPCITEMDB_ENABLED="1")
        self.assertEqual(empty["outcome"], "not_found")
        self.assertEqual(empty["checks"][0]["kind"], "database")
        limited = self.lookup(query, lambda request: httpx.Response(429), UPCITEMDB_ENABLED="1")
        self.assertEqual(limited["outcome"], "unavailable")
        self.assertEqual(limited["checks"][0]["http_status"], 429)

        def partial(request):
            if request.url.host == "api.upcitemdb.com":
                return httpx.Response(503)
            return httpx.Response(200, json={"results": []})

        result = self.lookup(query, partial, UPCITEMDB_ENABLED="1", SEARXNG_URL="https://search.test")
        self.assertEqual(result["outcome"], "partial")

    def test_cex_product_url_can_propose_an_editable_title_during_partial_outage(self):
        def handle(request):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://pl.webuy.com/product-detail/?id=711719243168",
                            "title": "Beyond: Two Souls - CeX (PL): - Buy, Sell, Exchange",
                            "content": "Cex info o produkcie Beyond: Two Souls.",
                        },
                        {
                            "url": "https://example.test/lookup",
                            "title": "UPC Lookup",
                            "content": "711719243168 711719243175",
                        },
                        {
                            "url": "https://pl.webuy.com/product-detail/?id=711719243175",
                            "title": "Another product - CeX",
                            "content": "EAN: 711719243168",
                        },
                    ],
                    "unresponsive_engines": [["test", "too many requests"]],
                },
            )

        result = self.lookup(LookupInput(gtin="0711719243168"), handle, SEARXNG_URL="https://search.test")
        self.assertEqual(result["outcome"], "partial")
        self.assertEqual(
            result["candidates"],
            [
                {
                    "title": "Beyond: Two Souls",
                    "kind": None,
                    "platform": None,
                    "status": "probable",
                    "source_ids": [1],
                },
            ],
        )

    def test_explicit_code_on_a_product_page_offers_an_unverified_candidate(self):
        def handle(request):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://example.test/produkt/american-chopper",
                            "title": "American Chopper PS2",
                            "content": "EAN: 5060034552932",
                        }
                    ]
                },
            )

        result = self.lookup(LookupInput(gtin="5060034552932"), handle, SEARXNG_URL="https://search.test")
        self.assertEqual(result["candidates"][0]["platform"], "PS2")
        self.assertEqual(result["candidates"][0]["status"], "probable")

    def test_igdb_fills_available_fields_and_normalizes_title_numbers(self):
        def handle(request):
            self.assertEqual(request.url.host, "api.igdb.com")
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 104,
                        "name": "Call of Duty: Black Ops III",
                        "platforms": [{"name": "PlayStation 4"}],
                        "first_release_date": 1420070400,
                        "version_title": "Zombies Chronicles Edition",
                        "cover": {"image_id": "co104"},
                        "involved_companies": [{"publisher": True, "company": {"name": "Activision"}}],
                    }
                ],
            )

        result = self.lookup(
            LookupInput(name="Black Ops 3", platform="PS4"),
            handle,
            IGDB_CLIENT_ID="test",
            IGDB_ACCESS_TOKEN="test",
        )
        self.assertEqual(len(result["candidates"]), 1)
        candidate = result["candidates"][0]
        self.assertEqual(
            (candidate["platform"], candidate["release_year"], candidate["publisher"]), ("PS4", 2015, "Activision")
        )
        self.assertEqual(
            candidate["cover_path"], "https://images.igdb.com/igdb/image/upload/t_cover_big/co104.jpg"
        )

    def test_no_model_needed_for_name_suggestions_with_web_sources(self):
        def handle(request):
            self.assertEqual(request.method, "GET")
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://example.test/bo3",
                            "title": "Call of Duty: Black Ops III – Shop",
                            "content": "PlayStation 4",
                        }
                    ]
                },
            )

        result = self.lookup(
            LookupInput(name="Black Ops 3", platform="PS4"), handle, SEARXNG_URL="https://search.test"
        )
        self.assertEqual(result["candidates"][0]["title"], "Call of Duty: Black Ops III – Shop")
        self.assertEqual(result["status"], "probable")
