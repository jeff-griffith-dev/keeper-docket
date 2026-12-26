"""
Keeper — intake service and Slack Bolt adapter (ADR-008).

Channels (Slack) are intake and status surfaces only:
- Extracts commitments anchored to the meeting date
- Stages a persistent proposal in SQLite
- Replies with a link to review and confirm in keeper-web

Nothing is written to Docket until a human confirms the proposal in keeper-web.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any

import httpx

from keeper import claude, docket, reconcile
from keeper.schema import parse_meeting_date_from_transcript
from keeper.staging import StagingStore

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def review_url_for(proposal_id: str) -> str:
    web_base = os.environ.get("KEEPER_WEB_URL", "http://localhost:3001").rstrip("/")
    return f"{web_base}/app/review?id={proposal_id}"


def stage_transcript(
    *,
    transcript: str,
    source_channel: str,
    store: StagingStore,
    series_id: str | None = None,
    meeting_date: str | None = None,
    channel_ref: str | None = None,
    extractor: Any = claude.extract_commitments,
    docket_client: Any = docket,
) -> dict[str, Any]:
    """
    Extract commitments from a transcript and persist a `pending_review` proposal.
    Fetches user and Draft Minutes context from Docket purely for non-binding
    review suggestions; never mutates Docket.
    """
    effective_date = meeting_date or parse_meeting_date_from_transcript(transcript)
    extraction = extractor(transcript=transcript, meeting_date=effective_date)
    if effective_date and not extraction.get("meeting_date"):
        extraction["meeting_date"] = effective_date

    users: list[dict[str, Any]] = []
    draft_minutes: dict[str, Any] | None = None
    try:
        users = docket_client.list_users()
        if series_id:
            draft_minutes = docket_client.get_draft_minutes(series_id)
        else:
            active_series = [s for s in docket_client.list_series() if s.get("status") == "Active"]
            if len(active_series) == 1:
                series_id = active_series[0]["id"]
                draft_minutes = docket_client.get_draft_minutes(series_id)
    except Exception as exc:
        # Staging must still succeed even if Docket is momentarily unreachable.
        logger.warning("Could not fetch Docket context for suggestions: %s", exc)

    review_items = reconcile.build_review_items(
        extraction,
        users=users,
        draft_minutes=draft_minutes,
    )

    return store.create_proposal(
        source_channel=source_channel,
        raw_transcript=transcript,
        extraction=extraction,
        review_items=review_items,
        meeting_date=extraction.get("meeting_date") or effective_date,
        series_id=series_id,
        channel_ref=channel_ref,
    )


def _post(client: Any, channel: str, thread_ts: str | None, text: str) -> None:
    client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=text)


def _handle_slack_transcript(
    transcript: str,
    channel: str,
    thread_ts: str,
    client: Any,
    store: StagingStore,
) -> None:
    _post(client, channel, thread_ts, "Reading the transcript and staging a proposal for review…")
    try:
        proposal = stage_transcript(
            transcript=transcript,
            source_channel="slack",
            channel_ref=f"{channel}:{thread_ts}",
            store=store,
        )
    except Exception as exc:
        logger.error("Staging failed: %s", exc)
        _post(client, channel, thread_ts, f":x: Couldn't extract/stage commitments. Error: {exc}")
        return

    summary = claude.summarize_staged_proposal(
        proposal["extraction"],
        proposal["id"],
        review_url_for(proposal["id"]),
    )
    _post(client, channel, thread_ts, summary)


def create_slack_app(store: StagingStore) -> Any:
    """Create and configure the Slack Bolt app using the persistent StagingStore."""
    from slack_bolt import App

    bolt_app = App(
        token=os.environ["SLACK_BOT_TOKEN"],
        signing_secret=os.environ["SLACK_SIGNING_SECRET"],
    )

    @bolt_app.event("app_mention")
    def handle_mention(event: dict[str, Any], client: Any, say: Any) -> None:
        channel = event["channel"]
        thread_ts = event.get("thread_ts") or event.get("ts")
        text = re.sub(r"<@[A-Z0-9]+>", "", event.get("text", "")).strip()

        if len(text) > 200:
            _handle_slack_transcript(text, channel, thread_ts, client, store)
        else:
            say(
                text=(
                    "Hi! I'm Keeper. Paste a meeting transcript and mention me, or share a "
                    ".txt / .md file. I'll extract commitments and stage a proposal for you "
                    "to review and confirm in Keeper before anything is written to Docket."
                ),
                thread_ts=thread_ts,
            )

    @bolt_app.event("message")
    def handle_message(event: dict[str, Any], client: Any) -> None:
        if event.get("bot_id"):
            return

        files = event.get("files", [])
        if not files:
            return

        channel = event["channel"]
        effective_thread_ts = event.get("thread_ts") or event.get("ts")

        for file in files:
            if file.get("mimetype") not in ("text/plain", "text/markdown"):
                _post(
                    client,
                    channel,
                    effective_thread_ts,
                    ":x: Please share a plain text (.txt) or markdown (.md) file.",
                )
                continue

            try:
                response = httpx.get(
                    file["url_private_download"],
                    headers={"Authorization": f"Bearer {os.environ['SLACK_BOT_TOKEN']}"},
                    timeout=30.0,
                )
                response.raise_for_status()
                transcript = response.text
            except Exception as exc:
                logger.error("File download failed: %s", exc)
                _post(
                    client,
                    channel,
                    effective_thread_ts,
                    f":x: Couldn't download the file. Error: {exc}",
                )
                continue

            _handle_slack_transcript(transcript, channel, effective_thread_ts, client, store)

    return bolt_app
