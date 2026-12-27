"""
Persistent SQLite store for Keeper staging proposals (ADR-008) and
personal "What's New" state (INT-002: last-checked watermark, watched items,
personal self-reminders). Keeps Docket's schema untouched (ADR-002).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

VALID_STATUSES = ("pending_review", "committed", "discarded")
VALID_REMINDER_STATUSES = ("active", "dismissed")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def default_db_path() -> Path:
    configured = os.environ.get("KEEPER_STAGING_DB")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[2] / "keeper-staging.db"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_date_str(value: str) -> str:
    cleaned = (value or "").strip()
    if not _DATE_RE.match(cleaned):
        raise ValueError(f"Invalid date '{value}'. Expected YYYY-MM-DD.")
    datetime.strptime(cleaned, "%Y-%m-%d")
    return cleaned


class StagingStore:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS proposals (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    source_channel TEXT NOT NULL,
                    channel_ref TEXT,
                    series_id TEXT,
                    meeting_date TEXT,
                    raw_transcript TEXT NOT NULL,
                    extraction_json TEXT NOT NULL,
                    review_json TEXT NOT NULL,
                    committed_minutes_id TEXT,
                    commit_result_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_briefing_state (
                    user_id TEXT PRIMARY KEY,
                    last_checked_at TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS watched_items (
                    user_id TEXT NOT NULL,
                    action_item_id TEXT NOT NULL,
                    note TEXT,
                    last_known_status TEXT,
                    series_id TEXT,
                    series_name TEXT,
                    minutes_id TEXT,
                    topic_title TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, action_item_id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    action_item_id TEXT NOT NULL,
                    remind_on TEXT NOT NULL,
                    note TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    # ── Proposals (INT-001) ───────────────────────────────────────

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "status": row["status"],
            "sourceChannel": row["source_channel"],
            "channelRef": row["channel_ref"],
            "seriesId": row["series_id"],
            "meetingDate": row["meeting_date"],
            "rawTranscript": row["raw_transcript"],
            "extraction": json.loads(row["extraction_json"]),
            "review": json.loads(row["review_json"]),
            "committedMinutesId": row["committed_minutes_id"],
            "commitResult": json.loads(row["commit_result_json"]) if row["commit_result_json"] else None,
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def create_proposal(
        self,
        *,
        source_channel: str,
        raw_transcript: str,
        extraction: dict[str, Any],
        review_items: list[dict[str, Any]],
        meeting_date: str | None = None,
        series_id: str | None = None,
        channel_ref: str | None = None,
    ) -> dict[str, Any]:
        proposal_id = str(uuid.uuid4())
        now = _now_iso()
        effective_date = meeting_date or extraction.get("meeting_date")
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO proposals (
                    id, status, source_channel, channel_ref, series_id, meeting_date,
                    raw_transcript, extraction_json, review_json, created_at, updated_at
                ) VALUES (?, 'pending_review', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    proposal_id,
                    source_channel,
                    channel_ref,
                    series_id,
                    effective_date,
                    raw_transcript,
                    json.dumps(extraction),
                    json.dumps({"items": review_items}),
                    now,
                    now,
                ),
            )
        return self.get_proposal(proposal_id)  # type: ignore[return-value]

    def get_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM proposals WHERE id = ?",
                (proposal_id,),
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def list_proposals(self, status: str | None = None) -> list[dict[str, Any]]:
        with self._conn() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM proposals WHERE status = ? ORDER BY created_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM proposals ORDER BY created_at DESC"
                ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def update_proposal(
        self,
        proposal_id: str,
        *,
        series_id: str | None = None,
        set_series_id: bool = False,
        meeting_date: str | None = None,
        set_meeting_date: bool = False,
        review: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        current = self.get_proposal(proposal_id)
        if not current:
            return None
        if current["status"] != "pending_review":
            raise ValueError(f"Proposal {proposal_id} is '{current['status']}' and cannot be edited.")

        new_series = series_id if set_series_id else current["seriesId"]
        new_date = meeting_date if set_meeting_date else current["meetingDate"]
        new_review = review if review is not None else current["review"]
        now = _now_iso()

        with self._conn() as conn:
            conn.execute(
                """
                UPDATE proposals
                SET series_id = ?, meeting_date = ?, review_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_series, new_date, json.dumps(new_review), now, proposal_id),
            )
        return self.get_proposal(proposal_id)

    def mark_committed(
        self,
        proposal_id: str,
        minutes_id: str,
        commit_result: dict[str, Any],
    ) -> dict[str, Any] | None:
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE proposals
                SET status = 'committed',
                    committed_minutes_id = ?,
                    commit_result_json = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (minutes_id, json.dumps(commit_result), now, proposal_id),
            )
        return self.get_proposal(proposal_id)

    def discard_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        current = self.get_proposal(proposal_id)
        if not current:
            return None
        if current["status"] != "pending_review":
            raise ValueError(f"Proposal {proposal_id} is '{current['status']}' and cannot be discarded.")
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                "UPDATE proposals SET status = 'discarded', updated_at = ? WHERE id = ?",
                (now, proposal_id),
            )
        return self.get_proposal(proposal_id)

    # ── Briefing Watermark (INT-002) ──────────────────────────────

    def get_last_checked_at(self, user_id: str) -> str | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT last_checked_at FROM user_briefing_state WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return row["last_checked_at"] if row else None

    def ack_briefing(self, user_id: str, *, at: str | None = None) -> dict[str, Any]:
        ts = at or _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO user_briefing_state (user_id, last_checked_at, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    last_checked_at = excluded.last_checked_at,
                    updated_at = excluded.updated_at
                """,
                (user_id, ts, ts),
            )
        return {"userId": user_id, "lastCheckedAt": ts}

    # ── Watched Follow-Up Items (INT-002) ─────────────────────────

    @staticmethod
    def _watch_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "userId": row["user_id"],
            "actionItemId": row["action_item_id"],
            "note": row["note"],
            "lastKnownStatus": row["last_known_status"],
            "seriesId": row["series_id"],
            "seriesName": row["series_name"],
            "minutesId": row["minutes_id"],
            "topicTitle": row["topic_title"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def list_watches(self, user_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM watched_items WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
        return [self._watch_row_to_dict(r) for r in rows]

    def get_watch(self, user_id: str, action_item_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM watched_items WHERE user_id = ? AND action_item_id = ?",
                (user_id, action_item_id),
            ).fetchone()
        return self._watch_row_to_dict(row) if row else None

    def add_watch(
        self,
        user_id: str,
        action_item_id: str,
        *,
        note: str | None = None,
        last_known_status: str | None = None,
        series_id: str | None = None,
        series_name: str | None = None,
        minutes_id: str | None = None,
        topic_title: str | None = None,
    ) -> dict[str, Any]:
        if not action_item_id or not action_item_id.strip():
            raise ValueError("actionItemId is required.")
        aid = action_item_id.strip()
        cleaned_note = note.strip() if isinstance(note, str) and note.strip() else None
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO watched_items (
                    user_id, action_item_id, note, last_known_status,
                    series_id, series_name, minutes_id, topic_title,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, action_item_id) DO UPDATE SET
                    note = COALESCE(excluded.note, watched_items.note),
                    last_known_status = COALESCE(excluded.last_known_status, watched_items.last_known_status),
                    series_id = COALESCE(excluded.series_id, watched_items.series_id),
                    series_name = COALESCE(excluded.series_name, watched_items.series_name),
                    minutes_id = COALESCE(excluded.minutes_id, watched_items.minutes_id),
                    topic_title = COALESCE(excluded.topic_title, watched_items.topic_title),
                    updated_at = excluded.updated_at
                """,
                (
                    user_id, aid, cleaned_note, last_known_status,
                    series_id, series_name, minutes_id, topic_title,
                    now, now,
                ),
            )
        return self.get_watch(user_id, aid)  # type: ignore[return-value]

    def remove_watch(self, user_id: str, action_item_id: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute(
                "DELETE FROM watched_items WHERE user_id = ? AND action_item_id = ?",
                (user_id, action_item_id),
            )
        return cur.rowcount > 0

    # ── Personal Self-Reminders (INT-002) ─────────────────────────

    @staticmethod
    def _reminder_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "userId": row["user_id"],
            "actionItemId": row["action_item_id"],
            "remindOn": row["remind_on"],
            "note": row["note"],
            "status": row["status"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def list_reminders(
        self,
        user_id: str,
        *,
        include_dismissed: bool = False,
    ) -> list[dict[str, Any]]:
        with self._conn() as conn:
            if include_dismissed:
                rows = conn.execute(
                    "SELECT * FROM reminders WHERE user_id = ? ORDER BY remind_on ASC, created_at ASC",
                    (user_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM reminders
                    WHERE user_id = ? AND status = 'active'
                    ORDER BY remind_on ASC, created_at ASC
                    """,
                    (user_id,),
                ).fetchall()
        return [self._reminder_row_to_dict(r) for r in rows]

    def get_reminder(self, reminder_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM reminders WHERE id = ?",
                (reminder_id,),
            ).fetchone()
        return self._reminder_row_to_dict(row) if row else None

    def upsert_reminder(
        self,
        user_id: str,
        action_item_id: str,
        remind_on: str,
        *,
        note: str | None = None,
    ) -> dict[str, Any]:
        if not action_item_id or not action_item_id.strip():
            raise ValueError("actionItemId is required.")
        aid = action_item_id.strip()
        valid_date = _validate_date_str(remind_on)
        cleaned_note = note.strip() if isinstance(note, str) and note.strip() else None
        now = _now_iso()

        with self._conn() as conn:
            existing = conn.execute(
                """
                SELECT id FROM reminders
                WHERE user_id = ? AND action_item_id = ? AND status = 'active'
                ORDER BY created_at DESC LIMIT 1
                """,
                (user_id, aid),
            ).fetchone()
            if existing:
                rid = existing["id"]
                conn.execute(
                    """
                    UPDATE reminders
                    SET remind_on = ?, note = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (valid_date, cleaned_note, now, rid),
                )
            else:
                rid = str(uuid.uuid4())
                conn.execute(
                    """
                    INSERT INTO reminders (
                        id, user_id, action_item_id, remind_on, note, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
                    """,
                    (rid, user_id, aid, valid_date, cleaned_note, now, now),
                )
        return self.get_reminder(rid)  # type: ignore[return-value]

    def dismiss_reminder(self, user_id: str, reminder_id: str) -> dict[str, Any] | None:
        now = _now_iso()
        with self._conn() as conn:
            cur = conn.execute(
                """
                UPDATE reminders
                SET status = 'dismissed', updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (now, reminder_id, user_id),
            )
            if cur.rowcount == 0:
                return None
        return self.get_reminder(reminder_id)
