"""Run the initial reference cases against real configured services."""

import argparse
import json
import math
import time
from collections import Counter
from pathlib import Path
from statistics import median

import httpx

from .lookup import LookupInput, phrase_in_text, resolve, service_arguments


def evaluate(result: dict, expected: dict) -> dict:
    if result.get("outcome") in {"conflict", "not_found", "unavailable", "partial"}:
        return {"outcome": result["outcome"], "model_confirmed": None}
    if result["status"] == "unrecognized":
        unavailable = any(w.startswith(("SearXNG:", "Ollama:")) for w in result["warnings"])
        return {"outcome": "unavailable" if unavailable else "unrecognized", "model_confirmed": None}
    candidates = result.get("local_candidates", []) + result["candidates"]
    if not candidates or result.get("outcome") == "unresolved":
        return {"outcome": "unresolved", "model_confirmed": None}
    candidate = max(candidates, key=lambda c: c["status"] == "exact")
    correct = (
        candidate["kind"] == expected["kind"]
        and candidate["platform"] == expected["platform"]
        and any(phrase_in_text(title, candidate["title"]) for title in expected["titles"])
    )
    return {
        "outcome": "correct" if correct else "incorrect",
        "model_confirmed": (correct and candidate.get("model_code") == expected["model_code"])
        if "model_code" in expected
        else None,
        "region_matches": candidate.get("region") == expected["region"] if "region" in expected else None,
        "disc_code_matches": candidate.get("disc_code") == expected["disc_code"]
        if "disc_code" in expected
        else None,
        "candidate": candidate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Pomiar skuteczności resolvera na danych referencyjnych.")
    parser.add_argument(
        "--cases", type=Path, default=Path(__file__).resolve().parents[1] / "tests" / "reference_cases.json"
    )
    parser.add_argument("--gamevault-url", help="Adres aplikacji, której trasę /api/lookup ma mierzyć test.")
    parser.add_argument("--online", action="store_true", help="Włącz źródła online w próbie /api/lookup.")
    service_arguments(parser)
    args = parser.parse_args()
    if args.online and not args.gamevault_url:
        parser.error("--online wymaga --gamevault-url.")
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    trials = []
    with httpx.Client(timeout=12) as client:
        for case in cases:
            if args.gamevault_url:
                start = time.monotonic()
                try:
                    response = client.post(
                        args.gamevault_url.rstrip("/") + "/api/lookup",
                        json={**case["request"], "online": args.online},
                    )
                    result = response.raise_for_status().json()
                except (httpx.HTTPError, ValueError) as error:
                    result = {"outcome": "unavailable", "warnings": [type(error).__name__], "sources": []}
                result["elapsed_s"] = round(time.monotonic() - start, 3)
            else:
                result = resolve(
                    LookupInput(**case["request"]), client, args.searxng_url, args.ollama_url, args.ollama_model
                )
            trials.append(
                {
                    "request": case["request"],
                    "expected": case["expected"],
                    **evaluate(result, case["expected"]),
                    "elapsed_s": result["elapsed_s"],
                    "warnings": result["warnings"],
                    "sources": result["sources"],
                }
            )
    counts = Counter(trial["outcome"] for trial in trials)
    durations = sorted(trial["elapsed_s"] for trial in trials if trial["outcome"] != "unavailable")
    model_trials = [trial for trial in trials if "model_code" in trial["expected"]]
    report = {
        "total": len(trials),
        "outcomes": dict(counts),
        "title_platform_accuracy": counts["correct"] / len(trials) if trials else None,
        "models_confirmed": sum(trial["model_confirmed"] is True for trial in model_trials),
        "models_tested": len(model_trials),
        "regions_matched": sum(trial.get("region_matches") is True for trial in trials),
        "regions_tested": sum("region" in trial["expected"] for trial in trials),
        "median_s": median(durations) if durations else None,
        "p95_s": durations[math.ceil(0.95 * len(durations)) - 1] if durations else None,
        "trials": trials,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
