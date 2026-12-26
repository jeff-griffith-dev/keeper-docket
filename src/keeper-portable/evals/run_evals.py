"""
Extraction eval runner for Keeper (INT-001).
Scores extraction outputs against labeled fixtures in evals/fixtures/.

Usage:
  python evals/run_evals.py            # calls live Anthropic API
  python evals/run_evals.py --dry-run  # validates fixture files only
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from keeper import claude
from keeper.schema import validate_extraction

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _flatten_items(extraction: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for topic in extraction.get("topics", []):
        for item in topic.get("action_items", []):
            items.append({**item, "_topic_type": topic["type"]})
    return items


def score_fixture(
    transcript: str,
    expected: dict[str, Any],
    extraction: dict[str, Any],
) -> dict[str, Any]:
    """Score one validated extraction against its expected fixture."""
    validate_extraction(extraction)
    actual_items = _flatten_items(extraction)
    expected_items = expected.get("expected_items", [])

    matched_actual_idx: set[int] = set()
    hits = 0
    date_ok = 0
    owner_type_ok = 0
    owner_name_ok = 0
    details: list[str] = []

    for exp in expected_items:
        kws = [k.lower() for k in exp["keywords"]]
        found_idx = None
        for idx, act in enumerate(actual_items):
            if idx in matched_actual_idx:
                continue
            hay = act["title"].lower()
            if all(kw in hay for kw in kws):
                found_idx = idx
                break
        if found_idx is None:
            details.append(f"MISS: expected keywords {kws} ({exp['responsible_name']})")
            continue

        matched_actual_idx.add(found_idx)
        act = actual_items[found_idx]
        hits += 1

        if exp["responsible_name"].lower() in act["responsible_name"].lower():
            owner_name_ok += 1
        else:
            details.append(f"OWNER MISMATCH: expected {exp['responsible_name']!r}, got {act['responsible_name']!r}")

        if act["owner_type"] == exp["owner_type"]:
            owner_type_ok += 1
        else:
            details.append(f"OWNER_TYPE MISMATCH: {act['title']!r} expected {exp['owner_type']!r}, got {act['owner_type']!r}")

        if "due_date_any" in exp:
            if act["due_date"] in exp["due_date_any"]:
                date_ok += 1
            else:
                details.append(f"DATE MISMATCH: {act['title']!r} expected one of {exp['due_date_any']!r}, got {act['due_date']!r}")
        else:
            if act["due_date"] == exp["due_date"]:
                date_ok += 1
            else:
                details.append(f"DATE MISMATCH: {act['title']!r} expected {exp['due_date']!r}, got {act['due_date']!r}")

    # Quote grounding check
    lower_transcript = transcript.lower()
    grounded = sum(1 for a in actual_items if a["evidence_quote"].strip().lower() in lower_transcript)

    # Forbidden vague items
    forbidden_hits = []
    for fkw in expected.get("forbidden_keywords", []):
        low = [k.lower() for k in fkw]
        for act in actual_items:
            if all(k in act["title"].lower() for k in low):
                forbidden_hits.append(act["title"])
                details.append(f"FORBIDDEN EXTRACTED: {act['title']!r}")

    recall = hits / len(expected_items) if expected_items else 1.0
    precision = hits / len(actual_items) if actual_items else (1.0 if not expected_items else 0.0)

    return {
        "fixture": expected["fixture"],
        "expectedCount": len(expected_items),
        "actualCount": len(actual_items),
        "hits": hits,
        "recall": round(recall, 3),
        "precision": round(precision, 3),
        "ownerNameCorrect": owner_name_ok,
        "ownerTypeCorrect": owner_type_ok,
        "dateCorrect": date_ok,
        "quotesGrounded": grounded,
        "forbiddenHits": forbidden_hits,
        "details": details,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Keeper extraction evals")
    parser.add_argument("--dry-run", action="store_true", help="Validate fixtures without calling Claude")
    args = parser.parse_args()

    fixture_files = sorted(FIXTURES_DIR.glob("*.expected.json"))
    if not fixture_files:
        print("No fixtures found.")
        return 1

    if args.dry_run:
        for exp_path in fixture_files:
            expected = json.loads(exp_path.read_text(encoding="utf-8"))
            txt_path = exp_path.with_name(exp_path.name.replace(".expected.json", ".txt"))
            assert txt_path.exists(), f"Missing transcript for {exp_path}"
            print(f"OK fixture: {expected['fixture']} ({len(expected.get('expected_items', []))} expected items)")
        return 0

    all_passed = True
    for exp_path in fixture_files:
        expected = json.loads(exp_path.read_text(encoding="utf-8"))
        txt_path = exp_path.with_name(exp_path.name.replace(".expected.json", ".txt"))
        transcript = txt_path.read_text(encoding="utf-8")
        extraction = claude.extract_commitments(
            transcript=transcript,
            meeting_date=expected.get("meeting_date"),
        )
        result = score_fixture(transcript, expected, extraction)
        print(json.dumps(result, indent=2))
        if result["details"]:
            all_passed = False

    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
