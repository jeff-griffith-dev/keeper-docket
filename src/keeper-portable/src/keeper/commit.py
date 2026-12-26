"""
Confirmation-triggered writer from a reviewed Keeper proposal to Docket.
Uses Docket's public REST API only (ADR-002, ADR-008).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from keeper import docket as docket_client


def _meeting_date_to_iso(meeting_date: str) -> str:
    """Convert YYYY-MM-DD to noon UTC ISO timestamp so day never shifts across timezones."""
    dt = datetime.strptime(meeting_date, "%Y-%m-%d").replace(hour=12, tzinfo=timezone.utc)
    return dt.isoformat()


def _validate_ready_to_commit(proposal: dict[str, Any]) -> tuple[str, str, list[dict[str, Any]]]:
    if proposal["status"] != "pending_review":
        raise ValueError(f"Proposal is '{proposal['status']}', not 'pending_review'.")

    series_id = proposal.get("seriesId")
    if not series_id:
        raise ValueError("A target MeetingSeries must be selected before committing.")

    meeting_date = proposal.get("meetingDate")
    if not meeting_date:
        raise ValueError("A meeting date (YYYY-MM-DD) must be set before committing.")

    accepted = [
        item for item in proposal.get("review", {}).get("items", [])
        if item.get("accepted", True)
    ]
    if not accepted:
        raise ValueError("At least one item must be accepted before committing.")

    for item in accepted:
        if item.get("matchAction") == "update_existing":
            if not item.get("matchedActionItemId"):
                raise ValueError(
                    f"Item '{item.get('title')}' is set to update an existing item but has no matchedActionItemId."
                )
        else:
            if not item.get("responsibleId"):
                raise ValueError(
                    f"Item '{item.get('title')}' has no resolved responsibleId. "
                    "Assign a real Docket user or reject the item before committing."
                )
            if item.get("topicType") not in ("Adhoc", "Recurring"):
                raise ValueError(
                    f"Item '{item.get('title')}' has invalid topicType '{item.get('topicType')}'."
                )
            priority = item.get("priority", 3)
            if not isinstance(priority, int) or isinstance(priority, bool) or not (1 <= priority <= 5):
                raise ValueError(
                    f"Item '{item.get('title')}' has invalid priority '{priority}' (must be 1..5)."
                )

    return series_id, meeting_date, accepted


def commit_proposal(
    proposal: dict[str, Any],
    client: Any = docket_client,
) -> tuple[str, dict[str, Any]]:
    """
    Commit all accepted items in a reviewed proposal to Docket.
    Returns (minutes_id, result_summary).
    """
    series_id, meeting_date, accepted = _validate_ready_to_commit(proposal)

    # Reuse existing Draft Minutes if one exists (pre-creation gate), otherwise create one
    draft = client.get_draft_minutes(series_id)
    if draft is not None:
        minutes = draft
        created_minutes = False
    else:
        minutes = client.create_minutes(
            series_id=series_id,
            scheduled_for=_meeting_date_to_iso(meeting_date),
        )
        created_minutes = True

    minutes_id = minutes["id"]

    # Index existing topics on the Draft Minutes (case-insensitive)
    existing_topics = {
        t["title"].strip().lower(): t
        for t in minutes.get("topics", [])
    }

    created_items: list[str] = []
    updated_items: list[str] = []
    errors: list[dict[str, str]] = []

    for item in accepted:
        quote = item.get("evidenceQuote", "").strip()
        provenance_note = (
            f"Extracted from transcript ({meeting_date}): \"{quote}\""
            if quote
            else f"Confirmed from transcript ({meeting_date}) via Keeper."
        )

        try:
            if item.get("matchAction") == "update_existing":
                target_id = item["matchedActionItemId"]
                patch_fields: dict[str, Any] = {}
                if item.get("title"):
                    patch_fields["title"] = item["title"]
                if item.get("dueDate"):
                    patch_fields["dueDate"] = item["dueDate"]
                if item.get("priority") is not None:
                    patch_fields["priority"] = item["priority"]
                if patch_fields:
                    client.update_action_item(target_id, **patch_fields)
                client.append_note(target_id, provenance_note)
                updated_items.append(target_id)
            else:
                topic_key = item["topicTitle"].strip().lower()
                topic = existing_topics.get(topic_key)
                if topic is None:
                    topic = client.create_topic(
                        minutes_id=minutes_id,
                        title=item["topicTitle"].strip(),
                        topic_type=item["topicType"],
                    )
                    existing_topics[topic_key] = topic

                created = client.create_action_item(
                    topic_id=topic["id"],
                    title=item["title"],
                    responsible_id=item["responsibleId"],
                    due_date=item.get("dueDate"),
                    priority=item.get("priority", 3),
                    assigned_in_absentia=True if item.get("absentHint") else None,
                    source_action_item_id=item.get("sourceActionItemId"),
                )
                client.append_note(created["id"], provenance_note)
                created_items.append(created["id"])
        except Exception as exc:
            errors.append({"title": item.get("title", ""), "error": str(exc)})

    result = {
        "minutesId": minutes_id,
        "createdMinutes": created_minutes,
        "createdItemIds": created_items,
        "updatedItemIds": updated_items,
        "errors": errors,
    }
    return minutes_id, result
