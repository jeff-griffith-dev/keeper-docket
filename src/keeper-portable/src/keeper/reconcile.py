"""
Builds editable review items from a raw extraction, adding non-binding
suggestions for user matching and Draft carried-forward item reconciliation.
"""
from __future__ import annotations

import uuid
from typing import Any

_STOP_WORDS = {
    "the", "a", "an", "and", "or", "to", "with", "for", "of", "in", "on", "by",
    "all", "it", "be", "is", "are", "was", "were", "will", "this", "that", "up",
    "out", "from", "at", "as",
}


def _keywords(text: str) -> set[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() or ch.isspace() else " " for ch in text)
    return {w for w in cleaned.split() if w and w not in _STOP_WORDS}


def match_user_suggestion(
    responsible_name: str,
    owner_type: str,
    users: list[dict[str, Any]],
) -> str | None:
    """
    Suggest a Docket userId ONLY for explicit person names with an unambiguous match.
    Role/unknown owners always return None so the reviewer must resolve them.
    """
    if owner_type != "person" or not responsible_name or not users:
        return None
    target = responsible_name.strip().lower()
    exact = [
        u for u in users
        if u.get("displayName", "").strip().lower() == target
        or u.get("email", "").split("@")[0].strip().lower() == target
    ]
    if len(exact) == 1:
        return exact[0]["id"]

    # First-name match only if unique
    first_matches = [
        u for u in users
        if u.get("displayName", "").strip().lower().split(" ")[0] == target
    ]
    if len(first_matches) == 1:
        return first_matches[0]["id"]

    return None


def find_draft_item_match(
    title: str,
    draft_items: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """
    Suggest an existing Open/Deferred item on the target Draft Minutes if
    keyword overlap indicates the transcript is referring to the same commitment.
    """
    if not draft_items:
        return None
    item_words = _keywords(title)
    if not item_words:
        return None

    best: dict[str, Any] | None = None
    best_overlap = 0
    for candidate in draft_items:
        cand_words = _keywords(candidate.get("title", ""))
        overlap = len(item_words & cand_words)
        if overlap >= 2 and overlap > best_overlap:
            best_overlap = overlap
            best = candidate
    return best


def flatten_draft_items(minutes_detail: dict[str, Any] | None) -> list[dict[str, Any]]:
    """
    Extract open/deferred action items from a Docket MinutesDetailResponse.
    """
    if not minutes_detail:
        return []
    result: list[dict[str, Any]] = []
    for topic in minutes_detail.get("topics", []):
        for item in topic.get("actionItems", []):
            if item.get("status") in ("Open", "Deferred"):
                result.append({
                    "id": item["id"],
                    "title": item["title"],
                    "topicId": topic["id"],
                    "topicTitle": topic["title"],
                    "topicType": topic["type"],
                    "status": item["status"],
                    "dueDate": item.get("dueDate"),
                    "priority": item.get("priority", 3),
                    "responsibleId": item.get("responsibleId"),
                    "sourceActionItemId": item.get("sourceActionItemId"),
                })
    return result


def build_review_items(
    extraction: dict[str, Any],
    *,
    users: list[dict[str, Any]] | None = None,
    draft_minutes: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Flatten an extraction into reviewer-editable proposal items.
    """
    user_list = users or []
    draft_items = flatten_draft_items(draft_minutes)
    review_items: list[dict[str, Any]] = []

    for topic in extraction.get("topics", []):
        for raw in topic.get("action_items", []):
            owner_type = raw.get("owner_type", "role_or_unknown")
            suggested_user_id = match_user_suggestion(
                raw["responsible_name"], owner_type, user_list
            )
            matched = find_draft_item_match(raw["title"], draft_items)
            review_items.append({
                "id": str(uuid.uuid4()),
                "accepted": True,
                "topicTitle": topic["title"],
                "topicType": topic["type"],
                "title": raw["title"],
                "responsibleName": raw["responsible_name"],
                "ownerType": owner_type,
                "responsibleId": suggested_user_id,
                "dueDate": raw.get("due_date"),
                "dueDateNote": raw.get("due_date_note"),
                "priority": raw.get("priority", 3),
                "absentHint": bool(raw.get("absent_hint", False)),
                "evidenceQuote": raw["evidence_quote"],
                "matchAction": "update_existing" if matched else "create_new",
                "matchedActionItemId": matched["id"] if matched else None,
                "matchedActionItemTitle": matched["title"] if matched else None,
                "sourceActionItemId": None,
            })

    return review_items
