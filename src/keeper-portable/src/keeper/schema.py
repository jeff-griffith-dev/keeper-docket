"""
Validation and date-parsing helpers for Keeper extraction payloads.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

VALID_TOPIC_TYPES = ("Adhoc", "Recurring")
VALID_OWNER_TYPES = ("person", "role_or_unknown")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_HEADER_RE = re.compile(r"(?im)^\s*Date\s*:\s*(.+?)\s*$")


def _is_iso_date(value: Any) -> bool:
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def parse_meeting_date_from_transcript(transcript: str) -> str | None:
    """
    Attempt to parse a `Date: ...` header from the transcript into YYYY-MM-DD.
    Returns None if not found or unrecognized.
    """
    match = _DATE_HEADER_RE.search(transcript)
    if not match:
        return None
    raw = match.group(1).strip()
    # Strip trailing ordinal suffixes (e.g., "26th" -> "26")
    raw_clean = re.sub(r"(\d+)(st|nd|rd|th)\b", r"\1", raw, flags=re.IGNORECASE)
    for fmt in (
        "%Y-%m-%d",
        "%B %d, %Y",
        "%B %d %Y",
        "%b %d, %Y",
        "%b %d %Y",
        "%m/%d/%Y",
        "%d %B %Y",
    ):
        try:
            return datetime.strptime(raw_clean, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def validate_extraction(data: Any) -> dict[str, Any]:
    """
    Validate an extraction dict against extract_commitments.v1.schema.json rules.
    Raises ValueError with a descriptive message if invalid.
    """
    if not isinstance(data, dict):
        raise ValueError("Extraction must be a JSON object.")

    for key in ("meeting_name", "meeting_date", "topics"):
        if key not in data:
            raise ValueError(f"Extraction missing required field '{key}'.")

    meeting_name = data["meeting_name"]
    if meeting_name is not None and not isinstance(meeting_name, str):
        raise ValueError("'meeting_name' must be a string or null.")

    meeting_date = data["meeting_date"]
    if meeting_date is not None and not _is_iso_date(meeting_date):
        raise ValueError(f"'meeting_date' must be YYYY-MM-DD or null, got {meeting_date!r}.")

    topics = data["topics"]
    if not isinstance(topics, list):
        raise ValueError("'topics' must be a list.")

    for ti, topic in enumerate(topics):
        if not isinstance(topic, dict):
            raise ValueError(f"topics[{ti}] must be an object.")
        if not isinstance(topic.get("title"), str) or not topic["title"].strip():
            raise ValueError(f"topics[{ti}].title must be a non-empty string.")
        topic_type = topic.get("type")
        if topic_type not in VALID_TOPIC_TYPES:
            raise ValueError(
                f"topics[{ti}].type must be one of {VALID_TOPIC_TYPES}, got {topic_type!r}."
            )
        items = topic.get("action_items")
        if not isinstance(items, list):
            raise ValueError(f"topics[{ti}].action_items must be a list.")
        for ii, item in enumerate(items):
            prefix = f"topics[{ti}].action_items[{ii}]"
            if not isinstance(item, dict):
                raise ValueError(f"{prefix} must be an object.")
            for str_field in ("title", "responsible_name", "evidence_quote"):
                val = item.get(str_field)
                if not isinstance(val, str) or not val.strip():
                    raise ValueError(f"{prefix}.{str_field} must be a non-empty string.")
            owner_type = item.get("owner_type")
            if owner_type not in VALID_OWNER_TYPES:
                raise ValueError(
                    f"{prefix}.owner_type must be one of {VALID_OWNER_TYPES}, got {owner_type!r}."
                )
            due_date = item.get("due_date")
            if due_date is not None and not _is_iso_date(due_date):
                raise ValueError(f"{prefix}.due_date must be YYYY-MM-DD or null, got {due_date!r}.")
            due_note = item.get("due_date_note")
            if due_note is not None and not isinstance(due_note, str):
                raise ValueError(f"{prefix}.due_date_note must be a string or null.")
            priority = item.get("priority")
            if not isinstance(priority, int) or isinstance(priority, bool) or not (1 <= priority <= 5):
                raise ValueError(f"{prefix}.priority must be an integer 1..5, got {priority!r}.")
            absent_hint = item.get("absent_hint")
            if not isinstance(absent_hint, bool):
                raise ValueError(f"{prefix}.absent_hint must be a boolean, got {absent_hint!r}.")

    return data
