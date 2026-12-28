"""
Stack-neutral extraction eval runner for Keeper (INT-001 / INT-003).
Scores extraction outputs against labeled fixtures in src/core/evals/fixtures/.

Usage:
  python src/core/evals/run_evals.py --dry-run
  python src/core/evals/run_evals.py --target portable
  python src/core/evals/run_evals.py --target http --url http://localhost:3002
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

CORE_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = CORE_DIR.parent
PORTABLE_ROOT = SRC_DIR / "keeper-portable"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

_VALID_TOPIC_TYPES = ("Adhoc", "Recurring")
_VALID_OWNER_TYPES = ("person", "role_or_unknown")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_iso_date(value: Any) -> bool:
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def validate_extraction_payload(data: Any) -> dict[str, Any]:
    """Self-contained v1 schema validation so --target http needs zero stack imports."""
    if not isinstance(data, dict):
        raise ValueError("Extraction must be a JSON object.")
    for key in ("meeting_name", "meeting_date", "topics"):
        if key not in data:
            raise ValueError(f"Extraction missing required field '{key}'.")
    if data["meeting_name"] is not None and not isinstance(data["meeting_name"], str):
        raise ValueError("'meeting_name' must be a string or null.")
    if data["meeting_date"] is not None and not _is_iso_date(data["meeting_date"]):
        raise ValueError(f"'meeting_date' must be YYYY-MM-DD or null, got {data['meeting_date']!r}.")
    if not isinstance(data["topics"], list):
        raise ValueError("'topics' must be a list.")

    for ti, topic in enumerate(data["topics"]):
        if not isinstance(topic, dict):
            raise ValueError(f"topics[{ti}] must be an object.")
        if not isinstance(topic.get("title"), str) or not topic["title"].strip():
            raise ValueError(f"topics[{ti}].title must be a non-empty string.")
        if topic.get("type") not in _VALID_TOPIC_TYPES:
            raise ValueError(f"topics[{ti}].type invalid: {topic.get('type')!r}.")
        items = topic.get("action_items")
        if not isinstance(items, list):
            raise ValueError(f"topics[{ti}].action_items must be a list.")
        for ii, item in enumerate(items):
            prefix = f"topics[{ti}].action_items[{ii}]"
            if not isinstance(item, dict):
                raise ValueError(f"{prefix} must be an object.")
            for sf in ("title", "responsible_name", "evidence_quote"):
                if not isinstance(item.get(sf), str) or not item[sf].strip():
                    raise ValueError(f"{prefix}.{sf} must be a non-empty string.")
            if item.get("owner_type") not in _VALID_OWNER_TYPES:
                raise ValueError(f"{prefix}.owner_type invalid: {item.get('owner_type')!r}.")
            if item.get("due_date") is not None and not _is_iso_date(item["due_date"]):
                raise ValueError(f"{prefix}.due_date invalid: {item.get('due_date')!r}.")
            if item.get("due_date_note") is not None and not isinstance(item["due_date_note"], str):
                raise ValueError(f"{prefix}.due_date_note must be string or null.")
            prio = item.get("priority")
            if not isinstance(prio, int) or isinstance(prio, bool) or not (1 <= prio <= 5):
                raise ValueError(f"{prefix}.priority invalid: {prio!r}.")
            if not isinstance(item.get("absent_hint"), bool):
                raise ValueError(f"{prefix}.absent_hint must be bool.")
    return data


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
    validate_extraction_payload(extraction)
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

    lower_transcript = transcript.lower()
    grounded = sum(1 for a in actual_items if a["evidence_quote"].strip().lower() in lower_transcript)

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


def _extract_via_portable(transcript: str, meeting_date: str | None) -> dict[str, Any]:
    sys.path.insert(0, str(PORTABLE_ROOT / "src"))
    from dotenv import load_dotenv

    load_dotenv(PORTABLE_ROOT / ".env")
    from keeper import claude

    return claude.extract_commitments(transcript=transcript, meeting_date=meeting_date)


def _http_json(url: str, method: str, payload: dict[str, Any] | None = None, timeout: float = 120.0) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} from {method} {url}: {body}") from exc


def _extract_via_http(base_url: str, transcript: str, meeting_date: str | None) -> dict[str, Any]:
    root = base_url.rstrip("/")
    body: dict[str, Any] = {
        "transcript": transcript,
        "sourceChannel": "eval",
    }
    if meeting_date:
        body["meetingDate"] = meeting_date

    proposal = _http_json(f"{root}/proposals", "POST", body)
    proposal_id = proposal.get("id")
    try:
        return proposal["extraction"]
    finally:
        if proposal_id:
            try:
                _http_json(f"{root}/proposals/{proposal_id}/discard", "POST")
            except Exception:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Keeper extraction evals")
    parser.add_argument("--dry-run", action="store_true", help="Validate fixtures without calling an LLM")
    parser.add_argument(
        "--target",
        choices=("portable", "http"),
        default="portable",
        help="Execution target: 'portable' (direct Python Claude) or 'http' (any Keeper HTTP server)",
    )
    parser.add_argument(
        "--url",
        default="http://localhost:3002",
        help="Keeper HTTP base URL when --target http is used (default: http://localhost:3002)",
    )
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
        if args.target == "http":
            extraction = _extract_via_http(args.url, transcript, expected.get("meeting_date"))
        else:
            extraction = _extract_via_portable(transcript, expected.get("meeting_date"))
        result = score_fixture(transcript, expected, extraction)
        print(json.dumps(result, indent=2))
        if result["details"]:
            all_passed = False

    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
