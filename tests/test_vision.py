import base64
import importlib.util
import io
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from PIL import Image, ImageDraw

from app.identifiers import normalize_gtin
from app.vision import ImageInputError, prepare_image, read_vision, retail_barcodes, validate_vision


def photo(width=80, height=60, format="JPEG"):
    buffer = io.BytesIO()
    image = Image.new("RGB", (width, height), "#345678")
    image.save(buffer, format=format, exif=b"Exif\0\0" if format == "JPEG" else b"")
    return buffer.getvalue()


PS5 = {
    "title": "Sony PlayStation 5",
    "kind": "console",
    "platform": "PlayStation 5",
    "manufacturer": "Sony",
    "model_code": "CFI-1016A",
    "model_evidence": "MODEL NO. CFI-1016A",
    "serial_number": "PRIVATE-TEST",
    "serial_evidence": "S/N PRIVATE-TEST",
    "production_code": "TEST DATE",
    "photo_type": "label",
}


class VisionTests(unittest.TestCase):
    def test_prepare_image_resizes_and_removes_exif(self):
        data = photo(2000, 1000)
        with Image.open(io.BytesIO(prepare_image(data))) as image:
            self.assertEqual(image.size, (1800, 900))
            self.assertEqual(image.format, "JPEG")
            self.assertNotIn("exif", image.info)

    def test_prepare_image_uses_primary_mpo_frame(self):
        buffer = io.BytesIO()
        with Image.new("RGB", (80, 60), "red") as primary, Image.new("RGB", (20, 15), "blue") as auxiliary:
            primary.save(buffer, format="MPO", save_all=True, append_images=[auxiliary])
        with Image.open(buffer) as original:
            self.assertEqual(original.format, "MPO")
            self.assertEqual(original.n_frames, 2)
        with Image.open(io.BytesIO(prepare_image(buffer.getvalue()))) as prepared:
            self.assertEqual(prepared.format, "JPEG")
            self.assertEqual(prepared.size, (80, 60))

    def test_invalid_images_rejected(self):
        for value in (b"", b"not an image", photo(format="BMP")):
            with self.subTest(value=value[:10]), self.assertRaises(ImageInputError):
                prepare_image(value)
        with patch("app.vision.MAX_PIXELS", 1), self.assertRaises(ImageInputError):
            prepare_image(photo())
        with patch("app.vision.MAX_IMAGE_BYTES", 10), self.assertRaises(ImageInputError):
            prepare_image(photo())

    def test_label_model_and_serial_separated(self):
        result = validate_vision(PS5)
        self.assertEqual(result["product"]["model_code"], "CFI-1016A")
        self.assertEqual(result["product"]["platform"], "PS5")
        self.assertEqual(result["item"]["serial_number"], "PRIVATE-TEST")
        self.assertEqual(result["identifiers"], [])

    def test_missing_model_prompts_label_photo(self):
        result = validate_vision(
            {
                "title": "PlayStation 4",
                "kind": "console",
                "platform": "PS4",
                "serial_number": "PRIVATE-TEST",
                "serial_evidence": "S/N PRIVATE-TEST",
            }
        )
        self.assertIsNone(result["product"]["model_code"])
        self.assertTrue(any("MODEL" in warning for warning in result["warnings"]))

    def test_valid_model_requires_visible_evidence(self):
        result = validate_vision(dict(PS5, model_evidence="Sony PlayStation 5"))
        self.assertIsNone(result["product"]["model_code"])

    def test_serial_must_not_be_reused_as_public_identifier(self):
        result = validate_vision(
            dict(
                PS5,
                model_code="711719782612",
                model_evidence="MODEL 711719782612",
                gtin="711719782612",
                gtin_evidence="711719782612",
                serial_number="711719782612",
                serial_evidence="S/N 711719782612",
            )
        )
        self.assertIsNone(result["product"]["model_code"])
        self.assertEqual(result["identifiers"], [])
        self.assertEqual(result["item"]["serial_number"], "711719782612")

    def test_unsubstantiated_ai_serial_does_not_override_zxing(self):
        raw = {"kind": "game", "serial_number": "5030917146237", "decoded_gtins": ["5030917146237"]}
        result = validate_vision(dict(raw, serial_evidence="5030917146237"))
        self.assertIsNone(result["item"]["serial_number"])
        self.assertEqual(result["identifiers"][0]["value"], "5030917146237")
        labelled = validate_vision(dict(raw, serial_evidence="S/N 5030917146237"))
        self.assertEqual(labelled["identifiers"], [])

    def test_game_code_is_validated(self):
        game = {
            "kind": "game",
            "title": "Need for Speed: ProStreet",
            "title_evidence": "Need for Speed: ProStreet",
            "title_location": "front",
            "platform": "PS2",
            "gtin": "5035224064908",
            "gtin_evidence": "EAN: 5035224064908",
            "disc_code": "SLES-12345",
            "disc_evidence": "SLES-12345",
        }
        result = validate_vision(game)
        self.assertEqual(result["product"]["title"], game["title"])
        self.assertEqual([identifier["type"] for identifier in result["identifiers"]], ["gtin"])
        self.assertEqual(result["disc_code_suggestion"], "SLES-12345")
        self.assertFalse(any(identifier["verified"] for identifier in result["identifiers"]))
        invalid = validate_vision(dict(game, gtin="5035224064909"))
        self.assertEqual(invalid["identifiers"], [])
        self.assertEqual(invalid["disc_code_suggestion"], "SLES-12345")

    def test_sles_platform_conflicts_preserve_decoded_barcode(self):
        raw = {
            "kind": "game",
            "disc_code": "SLES-53108",
            "disc_evidence": "SLES 53108",
            "decoded_gtins": ["5060034552932"],
        }
        for platform in ("PS3", "PlayStation 4", "PS5"):
            result = validate_vision(dict(raw, platform=platform))
            self.assertIsNone(result["disc_code_suggestion"])
            self.assertIn("niespójne", " ".join(result["warnings"]))
            self.assertEqual(result["identifiers"][0]["value"], "5060034552932")
        for platform in ("PS1", "PS2", "PlayStation", None):
            result = validate_vision(dict(raw, platform=platform))
            self.assertEqual(result["disc_code_suggestion"], "SLES-53108")
            self.assertEqual([identifier["type"] for identifier in result["identifiers"]], ["gtin"])

    def test_game_title_needs_a_product_heading(self):
        for title in ("The Lost and Damned", "POKONAJ ŚMIERĆ"):
            result = validate_vision(
                {"kind": "game", "title": title, "title_evidence": title, "title_location": "back"}
            )
            self.assertIsNone(result["product"]["title"])

    def test_title_on_front_requires_a_different_image_from_the_barcode(self):
        raw = {
            "kind": "game",
            "title": "Wii Play",
            "title_evidence": "Wii Play",
            "title_location": "front",
            "image_count": 2,
            "barcoded_images": [1],
            "decoded_gtins": ["0045496900069"],
        }
        self.assertIsNone(validate_vision(dict(raw, title_image=1))["product"]["title"])
        self.assertIsNone(validate_vision(raw)["product"]["title"])
        self.assertEqual(validate_vision(dict(raw, title_image=2))["product"]["title"], "Wii Play")
        self.assertEqual(
            validate_vision(dict(raw, title_location="spine", title_image=1))["product"]["title"], "Wii Play"
        )

    def test_partial_cover_does_not_invent_title_model_or_edition(self):
        raw = {
            "kind": "game",
            "platform": "PlayStation",
            "title": "Cruis'n USA",
            "title_evidence": "Developed by Polyphony Digital Inc.",
            "edition": "Standard Edition",
            "model_code": "SLEH-0003",
            "model_evidence": "Optional Controller SLEH-0003",
            "disc_code": "2DISCS",
            "disc_evidence": "2DISCS",
            "gtin": "711719221921",
            "gtin_evidence": "711719221921",
            "decoded_gtins": ["711719221920"],
        }
        result = validate_vision(raw)
        for field in ("title", "edition", "model_code"):
            self.assertIsNone(result["product"][field])
        self.assertEqual(result["identifiers"], [{"type": "gtin", "value": "711719221920", "verified": False}])
        self.assertEqual(result["evidence"]["decoded_gtin"], "711719221920")
        self.assertNotIn("disc_code", result["evidence"])

    def test_equivalent_retail_codes_are_deduplicated_but_distinct_codes_are_ambiguous(self):
        result = validate_vision({"decoded_gtins": ["711719221920", "0711719221920"]})
        self.assertEqual(len(result["identifiers"]), 1)
        result = validate_vision(
            {
                "kind": "game",
                "platform": "PS2",
                "title": "Need for Speed",
                "title_evidence": "Need for Speed",
                "title_location": "front",
                "disc_code": "SLES-12345",
                "disc_evidence": "SLES-12345",
                "decoded_gtins": ["711719221920", "5035224064908"],
            }
        )
        self.assertEqual(result["identifiers"], [])
        self.assertIsNone(result["product"]["title"])
        self.assertIsNone(result["product"]["platform"])
        self.assertIsNone(result.get("disc_code_suggestion"))
        self.assertEqual(result["gtin_choices"], ["711719221920", "5035224064908"])
        self.assertIn("5035224064908", result["evidence"]["decoded_gtin"])

    def test_decoder_works_without_ollama_and_keeps_code_on_model_failure(self):
        mock_decoder = SimpleNamespace(
            BarcodeFormat=SimpleNamespace(UPCA=1, EAN13=2, EAN8=4),
            read_barcodes=lambda image, formats: [SimpleNamespace(text="711719221920")],
        )
        with patch.dict(sys.modules, {"zxingcpp": mock_decoder}):
            with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503))) as client:
                for url in ("", "http://ollama.test"):
                    raw = read_vision(client, url, "test-model", [photo()])
                    result = validate_vision(raw)
                    self.assertEqual(result["identifiers"][0]["value"], "711719221920")
                    self.assertTrue(result["warnings"])

    def test_barcode_tiles_require_two_agreeing_reads_inside_the_crop(self):
        def barcode(value, left):
            def point(x, y):
                return SimpleNamespace(x=x, y=y)

            return SimpleNamespace(
                text=value,
                position=SimpleNamespace(
                    top_left=point(left, 20),
                    top_right=point(120, 20),
                    bottom_left=point(left, 55),
                    bottom_right=point(120, 55),
                ),
            )

        valid = barcode("5060034552932", 20)
        edge = barcode("5035224064908", 0)
        unconfirmed = barcode("0045496900069", 20)
        decoder = SimpleNamespace(
            BarcodeFormat=SimpleNamespace(UPCA=1, EAN13=2, EAN8=4),
            read_barcodes=Mock(
                side_effect=[
                    [],
                    [valid, edge, unconfirmed],
                    [valid, edge],
                    *([[]] * 14),
                ]
            ),
        )
        with patch.dict(sys.modules, {"zxingcpp": decoder}):
            self.assertEqual(retail_barcodes(Image.new("RGB", (400, 400))), ["5060034552932"])

    def test_conflicting_reads_of_one_barcode_use_the_confirmed_value(self):
        def barcode(text, left, top, right, bottom):
            def point(x, y):
                return SimpleNamespace(x=x, y=y)

            return SimpleNamespace(
                text=text,
                position=SimpleNamespace(
                    top_left=point(left, top),
                    top_right=point(right, top),
                    bottom_left=point(left, bottom),
                    bottom_right=point(right, bottom),
                ),
            )

        correct = barcode("5035225109097", 50, 50, 250, 170)
        artifact = barcode("5035215100097", 52, 70, 249, 75)
        another = barcode("5035225073817", 50, 250, 250, 370)
        decoder = SimpleNamespace(
            BarcodeFormat=SimpleNamespace(UPCA=1, EAN13=2, EAN8=4),
            read_barcodes=Mock(side_effect=[[correct, another, artifact], [correct], [correct], []]),
        )
        with patch.dict(sys.modules, {"zxingcpp": decoder}):
            self.assertEqual(retail_barcodes(Image.new("RGB", (400, 400))), ["5035225109097", "5035225073817"])

    @unittest.skipUnless(importlib.util.find_spec("zxingcpp"), "zxing-cpp not installed")
    def test_actual_upca_barcode_decoding(self):
        # Render the bars of a valid UPC-A independently of the decoding library.
        digits = "711719221920"
        left = (
            "0001101",
            "0011001",
            "0010011",
            "0111101",
            "0100011",
            "0110001",
            "0101111",
            "0111011",
            "0110111",
            "0001011",
        )
        right = [pattern.translate(str.maketrans("01", "10")) for pattern in left]
        bars = "101" + "".join(left[int(d)] for d in digits[:6]) + "01010"
        bars += "".join(right[int(d)] for d in digits[6:]) + "101"
        image = Image.new("RGB", ((len(bars) + 24) * 4, 160), "white")
        draw = ImageDraw.Draw(image)
        for index, bar in enumerate(bars, 12):
            if bar == "1":
                draw.rectangle((index * 4, 12, index * 4 + 3, 140), fill="black")
        self.assertIn(normalize_gtin(digits), [normalize_gtin(code) for code in retail_barcodes(image)])

    def test_multiple_images_sent_only_to_ollama(self):
        def handler(request):
            self.assertEqual(request.url.host, "ollama.test")
            self.assertEqual(request.url.path, "/api/chat")
            body = json.loads(request.content)
            self.assertEqual(len(body["messages"][1]["images"]), 2)
            self.assertFalse(body["stream"])
            for value in body["messages"][1]["images"]:
                with Image.open(io.BytesIO(base64.b64decode(value))) as image:
                    self.assertEqual(image.format, "JPEG")
            return httpx.Response(200, json={"message": {"content": json.dumps(PS5)}})

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = read_vision(client, "http://ollama.test", "test-model", [photo(), photo()])
            self.assertEqual(result["model_code"], "CFI-1016A")
            with self.assertRaises(ImageInputError):
                read_vision(client, "http://ollama.test", "test-model", [photo()] * 5)
