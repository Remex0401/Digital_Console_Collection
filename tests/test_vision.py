import base64
import io
import json
import unittest
from unittest.mock import patch

import httpx
from PIL import Image

from app.vision import ImageInputError, prepare_image, read_vision, validate_vision


def photo(width=80, height=60, format="JPEG"):
    buffer = io.BytesIO()
    image = Image.new("RGB", (width, height), "#345678")
    image.save(buffer, format=format, exif=b"Exif\0\0" if format == "JPEG" else b"")
    return buffer.getvalue()


PS5 = {
    "title": "Sony PlayStation 5", "kind": "console", "platform": "PlayStation 5", "manufacturer": "Sony",
    "model_code": "CFI-1016A", "model_evidence": "MODEL NO. CFI-1016A", "serial_number": "PRIVATE-TEST",
    "serial_evidence": "S/N PRIVATE-TEST", "production_code": "TEST DATE", "photo_type": "label",
}


class VisionTests(unittest.TestCase):
    def test_prepare_image_resizes_and_removes_exif(self):
        data = photo(2000, 1000)
        with Image.open(io.BytesIO(prepare_image(data))) as image:
            self.assertEqual(image.size, (1800, 900))
            self.assertEqual(image.format, "JPEG")
            self.assertNotIn("exif", image.info)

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
        result = validate_vision({"title": "PlayStation 4", "kind": "console", "platform": "PS4", "serial_number": "PRIVATE-TEST", "serial_evidence": "S/N PRIVATE-TEST"})
        self.assertIsNone(result["product"]["model_code"])
        self.assertTrue(any("MODEL" in warning for warning in result["warnings"]))

    def test_valid_model_requires_visible_evidence(self):
        result = validate_vision(dict(PS5, model_evidence="Sony PlayStation 5"))
        self.assertIsNone(result["product"]["model_code"])

    def test_serial_must_not_be_reused_as_public_identifier(self):
        result = validate_vision(dict(PS5, model_code="711719782612", model_evidence="MODEL 711719782612", gtin="711719782612", gtin_evidence="711719782612", serial_number="711719782612", serial_evidence="S/N 711719782612"))
        self.assertIsNone(result["product"]["model_code"])
        self.assertEqual(result["identifiers"], [])
        self.assertEqual(result["item"]["serial_number"], "711719782612")

    def test_game_code_is_validated(self):
        game = {"kind": "game", "title": "Need for Speed: ProStreet", "platform": "PS2", "gtin": "5035224064908", "gtin_evidence": "EAN: 5035224064908", "disc_code": "SLES-12345", "disc_evidence": "SLES-12345"}
        result = validate_vision(game)
        self.assertEqual([identifier["type"] for identifier in result["identifiers"]], ["gtin", "disc_serial"])
        self.assertFalse(any(identifier["verified"] for identifier in result["identifiers"]))
        invalid = validate_vision(dict(game, gtin="5035224064909"))
        self.assertEqual([identifier["type"] for identifier in invalid["identifiers"]], ["disc_serial"])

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
