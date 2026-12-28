import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.benchmark import evaluate, main


class BenchmarkTests(unittest.TestCase):
    def test_custom_cases_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases.json"
            path.write_text("[]", encoding="utf-8")
            with patch("sys.argv", ["benchmark", "--cases", str(path)]), patch("builtins.print") as output:
                main()
            self.assertEqual(json.loads(output.call_args.args[0])["total"], 0)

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
