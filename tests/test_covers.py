import unittest

import httpx

from app.covers import libretro_cover, ps3_cover


class CoverTests(unittest.TestCase):
    def test_packaging_language_guides_libretro(self):
        choices = [("europe", "EU.png", "eu"), ("poland", "PL.png", "pl")]
        game = {"region": "PAL", "game_language": "Polski"}
        self.assertEqual(libretro_cover(game, choices), "eu")
        game["packaging_language"] = "Polski"
        self.assertEqual(libretro_cover(game, choices), "pl")

    def test_european_ps3_release_tries_polish_before_fallback(self):
        paths = []

        def respond(request):
            paths.append(request.url.path)
            if "/PL/" in request.url.path:
                return httpx.Response(404)
            return httpx.Response(200, headers={"content-type": "image/jpeg"})

        game = {"region": None, "packaging_language": "PL", "identifiers": []}
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            cover = ps3_cover(client, game, ["BLES01034"])
        self.assertEqual(paths, ["/ps3/cover/PL/BLES01034.jpg", "/ps3/cover/EN/BLES01034.jpg"])
        self.assertTrue(cover.endswith(paths[-1]))
