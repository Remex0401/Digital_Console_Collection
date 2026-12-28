import json
import unittest
from pathlib import Path

from app.benchmark import evaluate
from app.lookup import LookupInput


class BenchmarkTests(unittest.TestCase):
    def test_reference_input_is_valid(self):
        cases = json.loads((Path(__file__).parent / "reference_cases.json").read_text(encoding="utf-8"))
        for case in cases:
            LookupInput(**case["request"])

    def test_distinguishes_unavailable_services(self):
        self.assertEqual(
            evaluate({"status": "unrecognized", "warnings": ["Ollama: ConnectError"]}, {})["outcome"],
            "unavailable",
        )
        self.assertEqual(evaluate({"status": "unrecognized", "warnings": []}, {})["outcome"], "unrecognized")

    def test_measures_top_exact_candidate(self):
        expected = {"kind": "console", "platform": "PS5", "titles": ["PlayStation 5"], "model_code": "CFI-1016A"}
        wrong = {
            "status": "probable",
            "kind": "console",
            "title": "PlayStation 4",
            "platform": "PS4",
            "model_code": None,
        }
        right = {
            "status": "exact",
            "kind": "console",
            "title": "Sony PlayStation 5",
            "platform": "PS5",
            "model_code": "CFI-1016A",
        }
        evaluation = evaluate({"status": "exact", "candidates": [wrong, right]}, expected)
        self.assertEqual(evaluation["outcome"], "correct")
        self.assertIs(evaluation["model_confirmed"], True)
