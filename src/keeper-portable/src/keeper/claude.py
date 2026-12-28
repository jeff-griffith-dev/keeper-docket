"""
Claude API wrapper for Keeper.
Loads the versioned prompt file and validates model output against the v1 schema.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from keeper.schema import parse_meeting_date_from_transcript, validate_extraction

PROMPT_PATH = Path(__file__).resolve().parents[3] / "core" / "prompts" / "extract_commitments.v1.md"
DEFAULT_MODEL = "claude-sonnet-4-6"


def load_system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def _strip_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            lines = lines[1:-1]
        else:
            lines = lines[1:]
        text = "\n".join(lines).strip()
    return text


def _get_client() -> Any:
    import anthropic

    return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])


def extract_commitments(
    transcript: str,
    meeting_date: str | None = None,
    client: Any | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """
    Send a transcript to Claude anchored to meeting_date and validate JSON output.
    """
    resolved_date = meeting_date or parse_meeting_date_from_transcript(transcript)
    date_context = (
        f"meeting_date: {resolved_date}"
        if resolved_date
        else "meeting_date: unknown (do not guess relative dates without an anchor; use null)"
    )

    api_client = client if client is not None else _get_client()
    chosen_model = model or os.environ.get("KEEPER_MODEL", DEFAULT_MODEL)

    response = api_client.messages.create(
        model=chosen_model,
        max_tokens=4096,
        system=load_system_prompt(),
        messages=[
            {
                "role": "user",
                "content": (
                    f"{date_context}\n\n"
                    f"Extract all commitments from this transcript:\n\n{transcript}"
                ),
            }
        ],
    )

    raw = _strip_fences(response.content[0].text)
    parsed = json.loads(raw)
    return validate_extraction(parsed)


def summarize_staged_proposal(
    extraction: dict[str, Any],
    proposal_id: str,
    review_url: str,
) -> str:
    """
    Channel-safe Slack summary for a staged proposal (ADR-008).
    Nothing has been written to Docket yet.
    """
    topics = extraction.get("topics", [])
    total_items = sum(len(t.get("action_items", [])) for t in topics)
    meeting_name = extraction.get("meeting_name") or "this meeting"
    meeting_date = extraction.get("meeting_date") or "date pending"

    if total_items == 0:
        return (
            f"I read the transcript for *{meeting_name}* ({meeting_date}) "
            "and didn't find any explicit commitments to stage."
        )

    unresolved_owners = [
        item["responsible_name"]
        for t in topics
        for item in t.get("action_items", [])
        if item.get("owner_type") == "role_or_unknown"
    ]

    lines = [
        f"Staged *{total_items}* commitment(s) from *{meeting_name}* ({meeting_date}) for review:",
        "",
    ]
    for topic in topics:
        items = topic.get("action_items", [])
        if not items:
            continue
        lines.append(f"*{topic['title']}* _({topic['type']})_")
        for item in items:
            due = f" _(due {item['due_date']})_" if item.get("due_date") else ""
            flag = " :warning:" if item.get("owner_type") == "role_or_unknown" else ""
            lines.append(f"  • {item['responsible_name']}{flag}: {item['title']}{due}")
        lines.append("")

    if unresolved_owners:
        names = ", ".join(sorted(set(unresolved_owners)))
        lines.append(f":warning: Owner needs review: {names}")

    lines.append(
        f"_Nothing has been written to Docket yet. Review and confirm in Keeper: {review_url} "
        f"(Proposal `{proposal_id[:8]}`)_"
    )
    return "\n".join(lines)
