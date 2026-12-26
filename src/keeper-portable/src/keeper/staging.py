"""
Persistent SQLite staging store for Keeper proposals (ADR-008).
Replaces the in-memory `_pending` dict so staged proposals survive restarts.
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

VALID_STATUSES = ("pending_review", "committed", "discarded")


def default_db_path() -> Path:
    configured = os.environ.get("KEEPER_STAGING_DB")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[2] / "keeper-staging.db"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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
