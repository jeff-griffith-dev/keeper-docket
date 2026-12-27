"""
Keeper HTTP server entry point.

Exposes:
  GET    /health
  GET    /proposals
  POST   /proposals
  GET    /proposals/<proposal_id>
  PATCH  /proposals/<proposal_id>
  POST   /proposals/<proposal_id>/commit
  POST   /proposals/<proposal_id>/discard
  GET    /whats-new
  POST   /whats-new/ack
  GET    /watches
  POST   /watches
  DELETE /watches/<action_item_id>
  GET    /reminders
  POST   /reminders
  DELETE /reminders/<reminder_id>
  POST   /slack/events   (enabled when SLACK_BOT_TOKEN & SLACK_SIGNING_SECRET are set)
"""
from __future__ import annotations

import os
import sys
from typing import Any

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from dotenv import load_dotenv

load_dotenv()

from flask import Flask, jsonify, request

from keeper import briefing as briefing_mod
from keeper import commit as commit_mod
from keeper import docket, reconcile
from keeper.app import create_slack_app, stage_transcript
from keeper.docket import DEFAULT_STUB_USER_ID
from keeper.staging import StagingStore


def _resolve_acting_user_id() -> str:
    hdr = (request.headers.get("X-Dev-User-Id") or "").strip()
    if hdr:
        return hdr
    qp = (request.args.get("userId") or "").strip()
    if qp:
        return qp
    return (os.environ.get("DOCKET_STUB_USER_ID") or DEFAULT_STUB_USER_ID).strip()


def create_flask_app(
    store: StagingStore | None = None,
    *,
    extractor: Any = None,
    docket_client: Any = docket,
    enable_slack: bool | None = None,
) -> Flask:
    flask_app = Flask(__name__)
    staging = store if store is not None else StagingStore()

    slack_configured = bool(
        os.environ.get("SLACK_BOT_TOKEN") and os.environ.get("SLACK_SIGNING_SECRET")
    )
    use_slack = slack_configured if enable_slack is None else enable_slack

    if use_slack:
        from slack_bolt.adapter.flask import SlackRequestHandler

        bolt_app = create_slack_app(staging)
        handler = SlackRequestHandler(bolt_app)

        @flask_app.route("/slack/events", methods=["POST"])
        def slack_events():
            return handler.handle(request)

    @flask_app.route("/health", methods=["GET"])
    def health():
        return jsonify({
            "status": "ok",
            "service": "keeper",
            "slackEnabled": use_slack,
            "stagingDb": str(staging.db_path),
        })

    # ── Staging Proposals (INT-001) ───────────────────────────────

    @flask_app.route("/proposals", methods=["GET"])
    def list_proposals():
        status = request.args.get("status")
        return jsonify(staging.list_proposals(status=status))

    @flask_app.route("/proposals", methods=["POST"])
    def create_proposal():
        body = request.get_json(silent=True) or {}
        transcript = (body.get("transcript") or "").strip()
        if not transcript:
            return jsonify({"title": "ARGUMENT_MISSING", "detail": "transcript is required"}), 400

        kwargs: dict[str, Any] = {
            "transcript": transcript,
            "source_channel": body.get("sourceChannel", "web"),
            "series_id": body.get("seriesId"),
            "meeting_date": body.get("meetingDate"),
            "channel_ref": body.get("channelRef"),
            "store": staging,
            "docket_client": docket_client,
        }
        if extractor is not None:
            kwargs["extractor"] = extractor

        try:
            proposal = stage_transcript(**kwargs)
            return jsonify(proposal), 201
        except Exception as exc:
            return jsonify({"title": "EXTRACTION_FAILED", "detail": str(exc)}), 422

    @flask_app.route("/proposals/<proposal_id>", methods=["GET"])
    def get_proposal(proposal_id: str):
        proposal = staging.get_proposal(proposal_id)
        if not proposal:
            return jsonify({"title": "NOT_FOUND", "detail": f"Proposal {proposal_id} not found"}), 404
        return jsonify(proposal)

    @flask_app.route("/proposals/<proposal_id>", methods=["PATCH"])
    def patch_proposal(proposal_id: str):
        body = request.get_json(silent=True) or {}
        re_reconcile = False

        current = staging.get_proposal(proposal_id)
        if not current:
            return jsonify({"title": "NOT_FOUND", "detail": f"Proposal {proposal_id} not found"}), 404

        set_series = "seriesId" in body
        set_date = "meetingDate" in body
        new_series = body.get("seriesId") if set_series else current["seriesId"]
        review = body.get("review")

        if set_series and new_series and review is None:
            re_reconcile = True

        if re_reconcile:
            try:
                users = docket_client.list_users()
                draft_minutes = docket_client.get_draft_minutes(new_series)
                review_items = reconcile.build_review_items(
                    current["extraction"],
                    users=users,
                    draft_minutes=draft_minutes,
                )
                review = {"items": review_items}
            except Exception:
                review = current["review"]

        try:
            updated = staging.update_proposal(
                proposal_id,
                series_id=body.get("seriesId"),
                set_series_id=set_series,
                meeting_date=body.get("meetingDate"),
                set_meeting_date=set_date,
                review=review,
            )
            return jsonify(updated)
        except ValueError as exc:
            return jsonify({"title": "INVALID_STATE", "detail": str(exc)}), 409

    @flask_app.route("/proposals/<proposal_id>/commit", methods=["POST"])
    def commit_proposal(proposal_id: str):
        proposal = staging.get_proposal(proposal_id)
        if not proposal:
            return jsonify({"title": "NOT_FOUND", "detail": f"Proposal {proposal_id} not found"}), 404
        try:
            minutes_id, result = commit_mod.commit_proposal(proposal, client=docket_client)
        except ValueError as exc:
            return jsonify({"title": "COMMIT_VALIDATION_FAILED", "detail": str(exc)}), 422
        except Exception as exc:
            return jsonify({"title": "COMMIT_FAILED", "detail": str(exc)}), 502

        if result["errors"]:
            # Leave pending_review so reviewer can inspect and retry cleanly.
            return jsonify({"proposal": proposal, "result": result}), 207

        updated = staging.mark_committed(proposal_id, minutes_id, result)
        return jsonify({"proposal": updated, "result": result})

    @flask_app.route("/proposals/<proposal_id>/discard", methods=["POST"])
    def discard_proposal(proposal_id: str):
        try:
            updated = staging.discard_proposal(proposal_id)
        except ValueError as exc:
            return jsonify({"title": "INVALID_STATE", "detail": str(exc)}), 409
        if not updated:
            return jsonify({"title": "NOT_FOUND", "detail": f"Proposal {proposal_id} not found"}), 404
        return jsonify(updated)

    # ── "What's New" Personal Briefing, Watches & Reminders (INT-002) ──

    @flask_app.route("/whats-new", methods=["GET"])
    def get_whats_new():
        user_id = _resolve_acting_user_id()
        today_param = request.args.get("today")
        try:
            payload = briefing_mod.build_briefing(
                user_id,
                store=staging,
                docket_client=docket_client,
                today=today_param,
            )
            return jsonify(payload)
        except Exception as exc:
            return jsonify({"title": "BRIEFING_FAILED", "detail": str(exc)}), 502

    @flask_app.route("/whats-new/ack", methods=["POST"])
    def ack_whats_new():
        user_id = _resolve_acting_user_id()
        body = request.get_json(silent=True) or {}
        res = staging.ack_briefing(user_id, at=body.get("at"))
        return jsonify(res)

    @flask_app.route("/watches", methods=["GET"])
    def list_watches():
        user_id = _resolve_acting_user_id()
        return jsonify(staging.list_watches(user_id))

    @flask_app.route("/watches", methods=["POST"])
    def create_watch():
        user_id = _resolve_acting_user_id()
        body = request.get_json(silent=True) or {}
        action_item_id = (body.get("actionItemId") or "").strip()
        if not action_item_id:
            return jsonify({"title": "ARGUMENT_MISSING", "detail": "actionItemId is required"}), 400

        last_known_status = body.get("lastKnownStatus")
        if not last_known_status:
            try:
                live = docket_client.get_action_item(action_item_id, acting_user_id=user_id)
                last_known_status = live.get("status")
            except Exception:
                last_known_status = None

        try:
            watch = staging.add_watch(
                user_id,
                action_item_id,
                note=body.get("note"),
                last_known_status=last_known_status,
                series_id=body.get("seriesId"),
                series_name=body.get("seriesName"),
                minutes_id=body.get("minutesId"),
                topic_title=body.get("topicTitle"),
            )
            return jsonify(watch), 201
        except ValueError as exc:
            return jsonify({"title": "INVALID_ARGUMENT", "detail": str(exc)}), 400

    @flask_app.route("/watches/<action_item_id>", methods=["DELETE"])
    def delete_watch(action_item_id: str):
        user_id = _resolve_acting_user_id()
        removed = staging.remove_watch(user_id, action_item_id)
        if not removed:
            return jsonify({"title": "NOT_FOUND", "detail": f"Watch for {action_item_id} not found"}), 404
        return ("", 204)

    @flask_app.route("/reminders", methods=["GET"])
    def list_reminders():
        user_id = _resolve_acting_user_id()
        include_dismissed = request.args.get("includeDismissed", "").lower() == "true"
        return jsonify(staging.list_reminders(user_id, include_dismissed=include_dismissed))

    @flask_app.route("/reminders", methods=["POST"])
    def create_reminder():
        user_id = _resolve_acting_user_id()
        body = request.get_json(silent=True) or {}
        action_item_id = (body.get("actionItemId") or "").strip()
        remind_on = (body.get("remindOn") or "").strip()
        if not action_item_id or not remind_on:
            return jsonify({
                "title": "ARGUMENT_MISSING",
                "detail": "actionItemId and remindOn (YYYY-MM-DD) are required",
            }), 400
        try:
            rem = staging.upsert_reminder(
                user_id,
                action_item_id,
                remind_on,
                note=body.get("note"),
            )
            return jsonify(rem), 201
        except ValueError as exc:
            return jsonify({"title": "INVALID_ARGUMENT", "detail": str(exc)}), 400

    @flask_app.route("/reminders/<reminder_id>", methods=["DELETE"])
    def delete_reminder(reminder_id: str):
        user_id = _resolve_acting_user_id()
        dismissed = staging.dismiss_reminder(user_id, reminder_id)
        if not dismissed:
            return jsonify({"title": "NOT_FOUND", "detail": f"Reminder {reminder_id} not found"}), 404
        return jsonify(dismissed)

    return flask_app


if __name__ == "__main__":
    app = create_flask_app()
    port = int(os.environ.get("PORT", 3000))
    debug = os.environ.get("DEBUG", "true").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
