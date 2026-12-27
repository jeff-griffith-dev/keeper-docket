"""
Deterministic "What's New" personal briefing aggregator (INT-002).

Combines Docket public REST API reads (acting as the user) with Keeper's local
personal state (last-checked watermark, watched follow-up items, personal
self-reminders, and pending review proposals).

Purely deterministic — zero LLM calls — designed as a stack-neutral contract
for keeper-web today, future agentic surfaces (Slack/Teams/LLM), and Goal Line 2.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from keeper import docket as docket_mod
from keeper.staging import StagingStore

logger = logging.getLogger(__name__)

FIRST_VISIT_WINDOW_DAYS = 7
_ISO_FRAC_RE = re.compile(r"(\.\d{6})\d+")


def parse_iso_utc(raw: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp (including .NET 7-digit fractional seconds and Z) into UTC."""
    if not raw:
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    # Trim sub-microsecond precision (.NET DateTimeOffset can emit 7 digits)
    text = _ISO_FRAC_RE.sub(r"\1", text)
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_local_date(raw: str | None) -> date | None:
    """Parse YYYY-MM-DD strictly without timezone shifts."""
    if not raw:
        return None
    part = raw.strip().split("T")[0]
    try:
        return date.fromisoformat(part)
    except ValueError:
        return None


def classify_urgency(due_date_str: str | None, today: date) -> str:
    """Classify an item into overdue | dueToday | dueThisWeek | onTrack | noDate."""
    due = parse_local_date(due_date_str)
    if due is None:
        return "noDate"
    diff = (due - today).days
    if diff < 0:
        return "overdue"
    if diff == 0:
        return "dueToday"
    if diff <= 7:
        return "dueThisWeek"
    return "onTrack"


def _note_preview(note: dict[str, Any] | None, users_map: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    if not note:
        return None
    author_obj = note.get("author") or {}
    author_id = note.get("authorId") or author_obj.get("id")
    author_name = (
        author_obj.get("displayName")
        or (users_map.get(author_id, {}).get("displayName") if author_id else None)
        or "Unknown"
    )
    return {
        "id": note.get("id"),
        "text": note.get("text", ""),
        "phase": note.get("phase"),
        "authorId": author_id,
        "authorName": author_name,
        "createdAt": note.get("createdAt"),
    }


def _safe_is_after(ts_str: str | None, cutoff: datetime | None) -> bool:
    if cutoff is None:
        return False
    dt = parse_iso_utc(ts_str)
    if dt is None:
        return False
    return dt > cutoff


def build_briefing(
    user_id: str,
    *,
    store: StagingStore,
    docket_client: Any = docket_mod,
    today: date | str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    Build the deterministic "What's New" personal briefing payload for `user_id`.
    """
    now_utc = now.astimezone(timezone.utc) if now is not None else datetime.now(timezone.utc)
    if isinstance(today, str):
        today_date = parse_local_date(today) or now_utc.date()
    elif isinstance(today, date):
        today_date = today
    else:
        today_date = date.today()

    last_checked_str = store.get_last_checked_at(user_id)
    last_checked_dt = parse_iso_utc(last_checked_str)
    first_visit = last_checked_dt is None
    cutoff_dt = last_checked_dt if last_checked_dt is not None else (
        now_utc - timedelta(days=FIRST_VISIT_WINDOW_DAYS)
    )

    # ── Fetch users map & active user profile ─────────────────────
    users_map: dict[str, dict[str, Any]] = {}
    try:
        for u in docket_client.list_users(acting_user_id=user_id):
            users_map[u["id"]] = u
    except Exception as exc:
        logger.warning("Could not list Docket users for briefing: %s", exc)

    user_profile = users_map.get(user_id)
    if user_profile is None:
        try:
            user_profile = docket_client.get_user(user_id, acting_user_id=user_id)
            users_map[user_id] = user_profile
        except Exception:
            user_profile = {"id": user_id, "displayName": user_id[:8], "email": None}

    # ── Load personal SQLite state ────────────────────────────────
    active_reminders = store.list_reminders(user_id)
    reminders_by_item: dict[str, dict[str, Any]] = {
        r["actionItemId"]: r for r in active_reminders
    }
    watches = store.list_watches(user_id)
    pending_proposals_raw = store.list_proposals(status="pending_review")

    whats_new: list[dict[str, Any]] = []

    # ── 1. My Open Items ──────────────────────────────────────────
    raw_open_items = docket_client.get_open_items(user_id, acting_user_id=user_id)

    buckets: dict[str, list[dict[str, Any]]] = {
        "overdue": [],
        "dueToday": [],
        "dueThisWeek": [],
        "onTrack": [],
        "noDate": [],
    }
    in_absentia_count = 0
    item_index: dict[str, dict[str, Any]] = {}

    for raw in raw_open_items:
        item_id = raw["id"]
        detail: dict[str, Any] | None = None
        try:
            detail = docket_client.get_action_item(item_id, acting_user_id=user_id)
        except Exception as exc:
            logger.warning("Could not fetch detail for open item %s: %s", item_id, exc)

        notes = (detail.get("notes") if detail else None) or []
        labels = (detail.get("labels") if detail else None) or []
        source_id = detail.get("sourceActionItemId") if detail else None
        updated_at = (detail.get("updatedAt") if detail else None) or raw.get("createdAt")
        created_at = raw.get("createdAt") or (detail.get("createdAt") if detail else None)
        is_carried = bool(source_id)
        in_absentia = bool(raw.get("assignedInAbsentia"))
        if in_absentia:
            in_absentia_count += 1

        is_created_new = _safe_is_after(created_at, cutoff_dt) or (first_visit and in_absentia)

        # Notes added after cutoff by someone else
        new_notes = [
            n for n in notes
            if _safe_is_after(n.get("createdAt"), cutoff_dt)
            and (n.get("authorId") or (n.get("author") or {}).get("id")) != user_id
        ]
        latest_note = _note_preview(notes[-1], users_map) if notes else None

        if is_created_new:
            if in_absentia:
                kind = "assigned_in_absentia"
                summary = f"Assigned while you were absent: {raw['title']}"
            elif is_carried:
                kind = "carried_forward"
                summary = f"Carried forward: {raw['title']}"
            else:
                kind = "new_assignment"
                summary = f"New commitment: {raw['title']}"
            whats_new.append({
                "kind": kind,
                "timestamp": created_at or now_utc.isoformat(),
                "summary": summary,
                "detail": f"{raw.get('seriesName', '')} · {raw.get('topicTitle', '')}".strip(" ·") or None,
                "actionItemId": item_id,
                "proposalId": None,
                "minutesId": raw.get("minutesId"),
                "seriesName": raw.get("seriesName"),
            })

        for nn in new_notes:
            preview = _note_preview(nn, users_map)
            assert preview is not None
            whats_new.append({
                "kind": "new_note",
                "timestamp": preview["createdAt"] or now_utc.isoformat(),
                "summary": f"New note from {preview['authorName']} on: {raw['title']}",
                "detail": preview["text"],
                "actionItemId": item_id,
                "proposalId": None,
                "minutesId": raw.get("minutesId"),
                "seriesName": raw.get("seriesName"),
            })

        urgency = classify_urgency(raw.get("dueDate"), today_date)
        active_rem = reminders_by_item.get(item_id)

        enriched = {
            "id": item_id,
            "title": raw["title"],
            "responsibleId": raw["responsibleId"],
            "responsibleName": user_profile.get("displayName", user_id[:8]),
            "dueDate": raw.get("dueDate"),
            "priority": raw.get("priority", 3),
            "status": raw.get("status", "Open"),
            "assignedInAbsentia": in_absentia,
            "isCarriedForward": is_carried,
            "sourceActionItemId": source_id,
            "seriesId": raw.get("seriesId"),
            "seriesName": raw.get("seriesName"),
            "minutesId": raw.get("minutesId"),
            "topicTitle": raw.get("topicTitle"),
            "createdAt": created_at,
            "updatedAt": updated_at,
            "urgency": urgency,
            "isNew": is_created_new or len(new_notes) > 0,
            "newNotesCount": len(new_notes),
            "latestNote": latest_note,
            "labels": labels,
            "activeReminder": active_rem,
        }
        buckets[urgency].append(enriched)
        item_index[item_id] = enriched

    # ── 2. Watched Follow-Up Items ────────────────────────────────
    watching_list: list[dict[str, Any]] = []
    for w in watches:
        aid = w["actionItemId"]
        detail = None
        inaccessible = False
        try:
            detail = docket_client.get_action_item(aid, acting_user_id=user_id)
        except Exception as exc:
            logger.warning("Watched item %s unavailable for user %s: %s", aid, user_id, exc)
            inaccessible = True

        series_name = w.get("seriesName")
        topic_title = w.get("topicTitle")
        minutes_id = w.get("minutesId")

        if detail is not None and (not series_name or not topic_title or not minutes_id):
            try:
                hist = docket_client.get_action_item_history(aid, acting_user_id=user_id)
                if hist:
                    cur_node = next((n for n in hist if n.get("id") == aid), hist[-1])
                    series_name = series_name or cur_node.get("seriesName")
                    topic_title = topic_title or cur_node.get("topicTitle")
                    minutes_id = minutes_id or cur_node.get("minutesId")
            except Exception:
                pass

        if inaccessible or detail is None:
            watching_list.append({
                "actionItemId": aid,
                "title": "(Item unavailable or access removed)",
                "status": "Unknown",
                "ownerId": None,
                "ownerName": "Unknown",
                "dueDate": None,
                "priority": 3,
                "urgency": "noDate",
                "seriesId": w.get("seriesId"),
                "seriesName": series_name,
                "topicTitle": topic_title,
                "minutesId": minutes_id,
                "watchNote": w.get("note"),
                "latestNote": None,
                "hasUpdate": False,
                "inaccessible": True,
                "activeReminder": reminders_by_item.get(aid),
            })
            continue

        owner_id = detail.get("responsibleId")
        owner_name = (
            users_map.get(owner_id, {}).get("displayName") if owner_id else None
        ) or (owner_id[:8] if owner_id else "Unassigned")

        live_status = detail.get("status", "Open")
        notes = detail.get("notes") or []
        latest_note = _note_preview(notes[-1], users_map) if notes else None
        updated_at = detail.get("updatedAt") or detail.get("createdAt")

        status_changed = (
            w.get("lastKnownStatus") is not None
            and live_status != w["lastKnownStatus"]
            and (first_visit or _safe_is_after(updated_at, cutoff_dt))
        )
        new_watch_notes = [
            n for n in notes
            if _safe_is_after(n.get("createdAt"), cutoff_dt)
            and (n.get("authorId") or (n.get("author") or {}).get("id")) != user_id
            and aid not in item_index  # avoid duplicating if user watches own item
        ]

        if status_changed:
            whats_new.append({
                "kind": "watched_status_change",
                "timestamp": updated_at or now_utc.isoformat(),
                "summary": f"{owner_name} updated '{detail['title']}' to {live_status}",
                "detail": w.get("note") or (f"{series_name} · {topic_title}".strip(" ·") or None),
                "actionItemId": aid,
                "proposalId": None,
                "minutesId": minutes_id,
                "seriesName": series_name,
            })

        for nn in new_watch_notes:
            preview = _note_preview(nn, users_map)
            assert preview is not None
            whats_new.append({
                "kind": "new_note",
                "timestamp": preview["createdAt"] or now_utc.isoformat(),
                "summary": f"Note from {preview['authorName']} on watched item: {detail['title']}",
                "detail": preview["text"],
                "actionItemId": aid,
                "proposalId": None,
                "minutesId": minutes_id,
                "seriesName": series_name,
            })

        watched_entry = {
            "actionItemId": aid,
            "title": detail["title"],
            "status": live_status,
            "ownerId": owner_id,
            "ownerName": owner_name,
            "dueDate": detail.get("dueDate"),
            "priority": detail.get("priority", 3),
            "urgency": classify_urgency(detail.get("dueDate"), today_date),
            "seriesId": w.get("seriesId"),
            "seriesName": series_name,
            "topicTitle": topic_title,
            "minutesId": minutes_id,
            "watchNote": w.get("note"),
            "latestNote": latest_note,
            "hasUpdate": status_changed or len(new_watch_notes) > 0,
            "inaccessible": False,
            "activeReminder": reminders_by_item.get(aid),
        }
        watching_list.append(watched_entry)
        if aid not in item_index:
            item_index[aid] = {
                "id": aid,
                "title": detail["title"],
                "status": live_status,
                "dueDate": detail.get("dueDate"),
                "seriesName": series_name,
                "minutesId": minutes_id,
                "responsibleName": owner_name,
            }

    # ── 3. Pending Review Proposals ───────────────────────────────
    pending_proposals: list[dict[str, Any]] = []
    for p in pending_proposals_raw:
        review_items = (p.get("review") or {}).get("items") or []
        accepted_items = [it for it in review_items if it.get("accepted", True)]
        unresolved_count = sum(
            1 for it in accepted_items
            if it.get("matchAction") != "update_existing" and not it.get("responsibleId")
        )
        extraction = p.get("extraction") or {}
        meeting_name = extraction.get("meeting_name") or "Untitled Meeting"
        is_new_prop = first_visit or _safe_is_after(p.get("createdAt"), cutoff_dt)

        pending_proposals.append({
            "id": p["id"],
            "meetingName": meeting_name,
            "meetingDate": p.get("meetingDate"),
            "sourceChannel": p.get("sourceChannel"),
            "itemCount": len(accepted_items),
            "unresolvedOwnerCount": unresolved_count,
            "createdAt": p.get("createdAt"),
            "isNew": is_new_prop,
        })

        if is_new_prop:
            whats_new.append({
                "kind": "pending_proposal",
                "timestamp": p.get("createdAt") or now_utc.isoformat(),
                "summary": f"Transcript awaiting review: {meeting_name} ({len(accepted_items)} item(s))",
                "detail": (
                    f"{unresolved_count} unresolved owner(s)"
                    if unresolved_count
                    else f"From {p.get('sourceChannel', 'web')}"
                ),
                "actionItemId": None,
                "proposalId": p["id"],
                "minutesId": None,
                "seriesName": meeting_name,
            })

    # ── 4. Personal Self-Reminders ────────────────────────────────
    due_now: list[dict[str, Any]] = []
    upcoming: list[dict[str, Any]] = []
    for rem in active_reminders:
        aid = rem["actionItemId"]
        ctx = item_index.get(aid)
        if ctx is None:
            try:
                det = docket_client.get_action_item(aid, acting_user_id=user_id)
                owner_id = det.get("responsibleId")
                ctx = {
                    "id": aid,
                    "title": det.get("title", "Action item"),
                    "status": det.get("status"),
                    "dueDate": det.get("dueDate"),
                    "seriesName": None,
                    "minutesId": None,
                    "responsibleName": users_map.get(owner_id, {}).get("displayName") if owner_id else None,
                }
            except Exception:
                ctx = {
                    "id": aid,
                    "title": "Action item",
                    "status": None,
                    "dueDate": None,
                    "seriesName": None,
                    "minutesId": None,
                    "responsibleName": None,
                }

        rem_date = parse_local_date(rem["remindOn"])
        is_due = rem_date is not None and rem_date <= today_date
        enriched_rem = {
            **rem,
            "isDue": is_due,
            "itemTitle": ctx.get("title"),
            "itemStatus": ctx.get("status"),
            "itemDueDate": ctx.get("dueDate"),
            "seriesName": ctx.get("seriesName"),
            "minutesId": ctx.get("minutesId"),
            "ownerName": ctx.get("responsibleName"),
        }
        if is_due:
            due_now.append(enriched_rem)
        else:
            upcoming.append(enriched_rem)

    # Sort whatsNew newest-first deterministically
    whats_new.sort(key=lambda e: parse_iso_utc(e.get("timestamp")) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)

    summary = {
        "newCount": len(whats_new),
        "overdueCount": len(buckets["overdue"]),
        "dueTodayCount": len(buckets["dueToday"]),
        "dueThisWeekCount": len(buckets["dueThisWeek"]),
        "openCount": len(raw_open_items),
        "inAbsentiaCount": in_absentia_count,
        "pendingProposalCount": len(pending_proposals),
        "dueReminderCount": len(due_now),
        "watchedCount": len(watching_list),
    }

    return {
        "schemaVersion": "1.0",
        "generatedAt": now_utc.isoformat(),
        "today": today_date.isoformat(),
        "user": {
            "id": user_profile.get("id", user_id),
            "displayName": user_profile.get("displayName", user_id[:8]),
            "email": user_profile.get("email"),
        },
        "lastCheckedAt": last_checked_str,
        "summary": summary,
        "whatsNew": whats_new,
        "reminders": {
            "dueNow": due_now,
            "upcoming": upcoming,
        },
        "pendingProposals": pending_proposals,
        "myItems": buckets,
        "watching": watching_list,
    }
