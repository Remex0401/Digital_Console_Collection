import json
import unittest

import httpx

from app.identifiers import code_in_text, normalize_gtin
from app.lookup import LookupInput, resolve, validate_candidates

SOURCE = {
    "title": "Need for Speed: ProStreet PS2",
    "content": "PlayStation 2 game. EAN 5035224064908.",
    "url": "https://example.test/nfs",
}
NFS = {"title": "Need for Speed: ProStreet", "kind": "game", "platform": "PS2", "source_ids": [1]}


def model_response(*candidates):
    return httpx.Response(200, json={"message": {"content": json.dumps({"candidates": candidates})}})


class IdentifierTests(unittest.TestCase):
    def test_equivalent_upc_and_ean(self):
        self.assertEqual(normalize_gtin("711719782612"), normalize_gtin("0711719782612"))
        self.assertEqual(LookupInput(gtin="711719221920").search_queries(), ['"711719221920"', '"0711719221920"'])
        self.assertEqual(LookupInput(gtin="0711719221920").search_queries(), ['"0711719221920"', '"711719221920"'])

    def test_invalid_gtin(self):
        for value in ("5035224064909", "ABC123456789", "0123", "１２３４５６７８"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_gtin(value)

    def test_model_boundaries(self):
        self.assertTrue(code_in_text("CECH-2004A", "MODEL CECH2004A"))
        self.assertFalse(code_in_text("CECH-2004A", "CECH-2004AB"))

    def test_input_requires_public_product_identifier(self):
        for fields in ({}, {"name": "123456789012"}, {"name": "S/N ABC123"}, {"name": "https://example.test"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                LookupInput(**fields)

    def test_hardware_prefers_model(self):
        request = LookupInput(name="PlayStation 5", brand="Sony", model_code="cfi-1016a")
        self.assertEqual(
            request.search_queries(), ['Sony PlayStation 5 "CFI-1016A"', '"CFI-1016A"', "Sony PlayStation 5"]
        )


class ResolverTests(unittest.TestCase):
    def run_lookup(self, request, handler):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            return resolve(request, client, "http://search.test", "http://model.test", "test-model")

    def test_ean_with_evidence(self):
        def handler(request):
            if request.url.path == "/search":
                self.assertEqual(request.url.params["q"], '"5035224064908"')
                return httpx.Response(200, json={"results": [SOURCE]})
            body = json.loads(request.content)
            self.assertFalse(body["stream"])
            self.assertFalse(body["think"])
            self.assertEqual(body["options"]["num_ctx"], 8192)
            self.assertNotIn(SOURCE["url"], body["messages"][1]["content"])
            return model_response(NFS)

        result = self.run_lookup(LookupInput(gtin="5035224064908"), handler)
        self.assertEqual(result["status"], "exact")
        self.assertEqual(result["candidates"][0]["platform"], "PS2")
        self.assertEqual(result["sources"][0]["url"], SOURCE["url"])

    def test_model_match(self):
        source = {
            "title": "Sony PlayStation 5",
            "content": "PS5, MODEL CFI-1016A",
            "url": "https://example.test/ps5",
        }
        candidate = {
            "title": "Sony PlayStation 5",
            "kind": "console",
            "platform": "PlayStation 5",
            "source_ids": [1],
        }
        result = self.run_lookup(
            LookupInput(model_code="CFI-1016A"),
            lambda r: (
                httpx.Response(200, json={"results": [source]})
                if r.url.path == "/search"
                else model_response(candidate)
            ),
        )
        self.assertEqual(result["status"], "exact")
        self.assertEqual(result["candidates"][0]["model_code"], "CFI-1016A")

    def test_name_is_not_exact_edition(self):
        result = self.run_lookup(
            LookupInput(name="Need for Speed: ProStreet", platform="PS2"),
            lambda r: (
                httpx.Response(200, json={"results": [SOURCE]}) if r.url.path == "/search" else model_response(NFS)
            ),
        )
        self.assertEqual(result["status"], "probable")

    def test_fabricated_platform_or_source_is_rejected(self):
        for candidate in (dict(NFS, platform="PS3"), dict(NFS, source_ids=[999]), dict(NFS, title="Uncharted")):
            with self.subTest(candidate=candidate):
                sources = [{"id": 1, "title": SOURCE["title"], "snippet": SOURCE["content"], "url": SOURCE["url"]}]
                self.assertEqual(
                    validate_candidates({"candidates": [candidate]}, LookupInput(gtin="5035224064908"), sources),
                    [],
                )

    def test_model_is_not_inferred_without_identifier_evidence(self):
        source = {"title": "PlayStation 4", "content": "PS4 console", "url": "https://example.test/ps4"}
        candidate = {"title": "PlayStation 4", "kind": "console", "platform": "PS4", "source_ids": [1]}
        result = self.run_lookup(
            LookupInput(model_code="CUH-2016B"),
            lambda r: (
                httpx.Response(200, json={"results": [source]})
                if r.url.path == "/search"
                else model_response(candidate)
            ),
        )
        self.assertEqual(result["status"], "probable")
        self.assertIsNone(result["candidates"][0]["model_code"])

    def test_search_failure_does_not_call_ai(self):
        def handler(request):
            self.assertEqual(request.url.path, "/search")
            raise httpx.ConnectError("offline", request=request)

        result = self.run_lookup(LookupInput(gtin="5035224064908"), handler)
        self.assertEqual(result["status"], "unrecognized")
        self.assertIn("SearXNG", result["warnings"][0])

    def test_model_failure_keeps_search_sources(self):
        def handler(request):
            if request.url.path == "/search":
                return httpx.Response(200, json={"results": [SOURCE]})
            raise httpx.ReadTimeout("offline", request=request)

        result = self.run_lookup(LookupInput(gtin="5035224064908"), handler)
        self.assertEqual(result["status"], "unrecognized")
        self.assertEqual(len(result["sources"]), 1)
        self.assertIn("Ollama", result["warnings"][0])

    def test_conflicting_exact_candidates_are_not_certified(self):
        other = dict(
            SOURCE, title="Other game PS3", content="PS3 game EAN 5035224064908", url="https://example.test/other"
        )
        alternate = {"title": "Other game", "platform": "PS3", "kind": "game", "source_ids": [2]}
        result = self.run_lookup(
            LookupInput(gtin="5035224064908"),
            lambda r: (
                httpx.Response(200, json={"results": [SOURCE, other]})
                if r.url.path == "/search"
                else model_response(NFS, alternate)
            ),
        )
        self.assertEqual(result["status"], "unrecognized")
        self.assertTrue(all(c["status"] == "probable" for c in result["candidates"]))

    def test_fallback_search(self):
        queries = []
        source = {"title": "PlayStation 5", "content": "PS5 CFI-1016A", "url": "https://example.test/ps5"}
        candidate = {"title": "PlayStation 5", "kind": "console", "platform": "PS5", "source_ids": [1]}

        def handler(request):
            if request.url.path == "/search":
                query = request.url.params["q"]
                queries.append(query)
                return httpx.Response(200, json={"results": [source] if query == '"CFI-1016A"' else []})
            return model_response(candidate)

        result = self.run_lookup(LookupInput(brand="Sony", model_code="CFI-1016A"), handler)
        self.assertEqual(queries, ['Sony "CFI-1016A"', '"CFI-1016A"'])
        self.assertEqual(result["status"], "exact")

    def test_barcode_directory_does_not_stop_search_for_alternate_gtin(self):
        queries = []
        directory = {
            "title": "UPC Lookup",
            "content": "45496900069 045496900069 045496900076",
            "url": "https://example.test/lookup",
        }
        product = {
            "title": "Wii Play Nintendo Wii",
            "content": "UPC/EAN 045496900069 / 0045496900069",
            "url": "https://example.test/wii",
        }

        def handler(request):
            if request.url.path == "/search":
                queries.append(request.url.params["q"])
                results = [directory] if len(queries) == 1 else [directory, product]
                return httpx.Response(200, json={"results": results})
            return model_response({"title": "Wii Play", "kind": "game", "platform": "Wii", "source_ids": [1]})

        result = self.run_lookup(LookupInput(gtin="0045496900069"), handler)
        self.assertEqual(queries, ['"0045496900069"', '"045496900069"'])
        self.assertEqual([source["url"] for source in result["sources"]], [product["url"], directory["url"]])
        self.assertEqual(result["status"], "exact")


if __name__ == "__main__":
    unittest.main()
