"""Unit tests for Keeper (Phase 2, INT-001). Runs with stdlib unittest."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE_ROOT = ROOT.parent / "core"
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(CORE_ROOT))

from evals.run_evals import score_fixture
from keeper import claude, commit, reconcile
from keeper.app import stage_transcript
from keeper.schema import parse_meeting_date_from_transcript, validate_extraction
from keeper.staging import StagingStore
from run import create_flask_app


def _sample_extraction() -> dict:
    return {
        "meeting_name": "Bridge Project Kickoff",
        "meeting_date": "2026-02-26",
        "topics": [
            {
                "title": "Structural Assessment",
                "type": "Adhoc",
                "action_items": [
                    {
                        "title": "Lead the structural assessment",
                        "responsible_name": "Sarah",
                        "owner_type": "person",
                        "due_date": "2026-03-15",
                        "due_date_note": None,
                        "priority": 2,
                        "absent_hint": False,
                        "evidence_quote": "I'll take the lead on the structural assessment and have it done by March 15th.",
                    }
                ],
            },
            {
                "title": "Kickoff Follow-up",
                "type": "Adhoc",
                "action_items": [
                    {
                        "title": "Send kickoff summary to stakeholders",
                        "responsible_name": "Project Manager",
                        "owner_type": "role_or_unknown",
                        "due_date": "2026-02-27",
                        "due_date_note": "Friday after Thursday 2026-02-26",
                        "priority": 3,
                        "absent_hint": False,
                        "evidence_quote": "I'll send the kickoff summary to all stakeholders by Friday.",
                    }
                ],
            },
        ],
    }


class FakeDocketClient:
    def __init__(self, users=None, series=None, draft_minutes=None):
        self.users = users if users is not None else [
            {"id": "u-sarah", "displayName": "Sarah Chen", "email": "sarah@example.com"},
            {"id": "u-bob", "displayName": "Bob Ortiz", "email": "bob@example.com"},
        ]
        self.series = series if series is not None else [
            {"id": "s-bridge", "name": "Bridge Project Kickoff", "status": "Active"}
        ]
        self.draft_minutes = draft_minutes
        self.created_minutes = []
        self.created_topics = []
        self.created_items = []
        self.updated_items = []
        self.notes = []

    def list_users(self, email=None, q=None):
        return self.users

    def list_series(self, status=None):
        return self.series

    def get_draft_minutes(self, series_id):
        return self.draft_minutes

    def create_minutes(self, series_id, scheduled_for, global_note=None):
        m = {"id": "m-new", "seriesId": series_id, "scheduledFor": scheduled_for, "topics": []}
        self.created_minutes.append(m)
        return m

    def create_topic(self, minutes_id, title, topic_type="Adhoc", responsible_id=None):
        t = {"id": f"t-{len(self.created_topics)+1}", "minutesId": minutes_id, "title": title, "type": topic_type}
        self.created_topics.append(t)
        return t

    def create_action_item(self, topic_id, title, responsible_id, due_date=None, priority=3,
                           is_recurring=False, assigned_in_absentia=None, source_action_item_id=None):
        item = {
            "id": f"ai-{len(self.created_items)+1}",
            "topicId": topic_id,
            "title": title,
            "responsibleId": responsible_id,
            "dueDate": due_date,
            "priority": priority,
            "assignedInAbsentia": assigned_in_absentia,
            "sourceActionItemId": source_action_item_id,
        }
        self.created_items.append(item)
        return item

    def update_action_item(self, action_item_id, **kwargs):
        self.updated_items.append({"id": action_item_id, **kwargs})
        return {"id": action_item_id, **kwargs}

    def append_note(self, action_item_id, text):
        note = {"id": f"n-{len(self.notes)+1}", "actionItemId": action_item_id, "text": text}
        self.notes.append(note)
        return note


class SchemaAndDateTests(unittest.TestCase):
    def test_parse_meeting_date_header(self):
        self.assertEqual(
            parse_meeting_date_from_transcript("Meeting: Foo\nDate: February 26, 2026\n"),
            "2026-02-26",
        )
        self.assertEqual(
            parse_meeting_date_from_transcript("Date: March 5th, 2026\n"),
            "2026-03-05",
        )
        self.assertIsNone(parse_meeting_date_from_transcript("No date header here"))

    def test_validate_extraction_accepts_valid_payload(self):
        data = _sample_extraction()
        self.assertEqual(validate_extraction(data), data)

    def test_validate_extraction_rejects_discussion_topic_type(self):
        data = _sample_extraction()
        data["topics"][0]["type"] = "Discussion"
        with self.assertRaisesRegex(ValueError, "Adhoc.*Recurring"):
            validate_extraction(data)

    def test_validate_extraction_rejects_out_of_range_priority(self):
        data = _sample_extraction()
        data["topics"][0]["action_items"][0]["priority"] = 6
        with self.assertRaisesRegex(ValueError, "1..5"):
            validate_extraction(data)

    def test_channel_summary_never_claims_written_or_react(self):
        msg = claude.summarize_staged_proposal(
            _sample_extraction(),
            "12345678-abcd-ef00-0000-000000000000",
            "http://localhost:3001/app/review?id=12345678",
        )
        self.assertIn("Nothing has been written to Docket yet", msg)
        self.assertIn("http://localhost:3001/app/review?id=12345678", msg)
        self.assertIn("Project Manager", msg)
        self.assertNotIn("React with", msg)


class StagingAndReconcileTests(unittest.TestCase):
    def test_staging_persists_across_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "staging.db"
            store1 = StagingStore(db)
            created = store1.create_proposal(
                source_channel="slack",
                raw_transcript="Meeting: Test",
                extraction=_sample_extraction(),
                review_items=[],
                series_id="s-1",
            )

            # Simulate restart with a brand new StagingStore pointing at same DB
            store2 = StagingStore(db)
            loaded = store2.get_proposal(created["id"])
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["status"], "pending_review")
            self.assertEqual(loaded["seriesId"], "s-1")
            self.assertEqual(loaded["meetingDate"], "2026-02-26")

    def test_reconcile_flags_role_and_matches_draft_item(self):
        draft = {
            "id": "m-2",
            "topics": [
                {
                    "id": "t-1",
                    "title": "Structural Assessment",
                    "type": "Recurring",
                    "actionItems": [
                        {
                            "id": "ai-carried",
                            "title": "Lead the structural assessment work",
                            "status": "Open",
                            "responsibleId": "u-sarah",
                        }
                    ],
                }
            ],
        }
        client = FakeDocketClient(draft_minutes=draft)
        items = reconcile.build_review_items(
            _sample_extraction(),
            users=client.users,
            draft_minutes=draft,
        )
        sarah_item, pm_item = items
        self.assertEqual(sarah_item["responsibleId"], "u-sarah")
        self.assertEqual(sarah_item["matchAction"], "update_existing")
        self.assertEqual(sarah_item["matchedActionItemId"], "ai-carried")

        self.assertEqual(pm_item["ownerType"], "role_or_unknown")
        self.assertIsNone(pm_item["responsibleId"])
        self.assertEqual(pm_item["matchAction"], "create_new")


class CommitAndApiTests(unittest.TestCase):
    def test_commit_rejects_unresolved_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = StagingStore(Path(tmp) / "staging.db")
            items = reconcile.build_review_items(_sample_extraction(), users=[])
            proposal = store.create_proposal(
                source_channel="web",
                raw_transcript="t",
                extraction=_sample_extraction(),
                review_items=items,
                series_id="s-bridge",
            )
            fake = FakeDocketClient()
            with self.assertRaisesRegex(ValueError, "responsibleId"):
                commit.commit_proposal(proposal, client=fake)
            self.assertEqual(fake.created_minutes, [])
            self.assertEqual(fake.created_items, [])

    def test_commit_updates_matched_and_creates_new_with_provenance(self):
        draft = {
            "id": "m-draft",
            "topics": [
                {
                    "id": "t-existing",
                    "title": "Structural Assessment",
                    "type": "Recurring",
                    "actionItems": [
                        {
                            "id": "ai-carried",
                            "title": "Lead structural assessment",
                            "status": "Open",
                            "responsibleId": "u-sarah",
                        }
                    ],
                }
            ],
        }
        fake = FakeDocketClient(draft_minutes=draft)
        with tempfile.TemporaryDirectory() as tmp:
            store = StagingStore(Path(tmp) / "staging.db")
            items = reconcile.build_review_items(
                _sample_extraction(), users=fake.users, draft_minutes=draft
            )
            # Reviewer resolves Project Manager -> Bob and marks absent hint
            items[1]["responsibleId"] = "u-bob"
            items[1]["absentHint"] = True

            proposal = store.create_proposal(
                source_channel="slack",
                raw_transcript="t",
                extraction=_sample_extraction(),
                review_items=items,
                series_id="s-bridge",
            )

            minutes_id, result = commit.commit_proposal(proposal, client=fake)
            self.assertEqual(minutes_id, "m-draft")
            self.assertFalse(result["createdMinutes"])
            self.assertEqual(result["updatedItemIds"], ["ai-carried"])
            self.assertEqual(len(result["createdItemIds"]), 1)
            self.assertEqual(result["errors"], [])

            # New item uses real user ID and absentia flag
            created = fake.created_items[0]
            self.assertEqual(created["responsibleId"], "u-bob")
            self.assertTrue(created["assignedInAbsentia"])
            # Provenance notes written for both updated and created items
            self.assertEqual(len(fake.notes), 2)
            self.assertIn("2026-02-26", fake.notes[0]["text"])

    def test_flask_proposal_lifecycle(self):
        fake = FakeDocketClient()
        with tempfile.TemporaryDirectory() as tmp:
            store = StagingStore(Path(tmp) / "staging.db")
            app = create_flask_app(
                store=store,
                extractor=lambda transcript, meeting_date=None: _sample_extraction(),
                docket_client=fake,
                enable_slack=False,
            )
            client = app.test_client()

            # Stage proposal — nothing written to Docket yet
            r = client.post("/proposals", json={
                "transcript": "Meeting: Bridge Project Kickoff\nDate: February 26, 2026\n...",
                "sourceChannel": "web",
            })
            self.assertEqual(r.status_code, 201)
            proposal = r.get_json()
            self.assertEqual(fake.created_minutes, [])
            self.assertEqual(fake.created_items, [])
            pid = proposal["id"]

            # Commit fails with 422 while Project Manager is unresolved
            r_bad = client.post(f"/proposals/{pid}/commit")
            self.assertEqual(r_bad.status_code, 422)

            # Reviewer resolves owner via PATCH then commits
            proposal["review"]["items"][1]["responsibleId"] = "u-bob"
            r_patch = client.patch(f"/proposals/{pid}", json={"review": proposal["review"]})
            self.assertEqual(r_patch.status_code, 200)

            r_ok = client.post(f"/proposals/{pid}/commit")
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.get_json()["proposal"]["status"], "committed")
            self.assertEqual(len(fake.created_minutes), 1)
            self.assertEqual(len(fake.created_items), 2)

    def test_stage_transcript_never_auto_creates_series(self):
        fake = FakeDocketClient(series=[])
        with tempfile.TemporaryDirectory() as tmp:
            store = StagingStore(Path(tmp) / "staging.db")
            p = stage_transcript(
                transcript="Date: February 26, 2026\nSarah: I'll do X.",
                source_channel="slack",
                store=store,
                extractor=lambda transcript, meeting_date=None: _sample_extraction(),
                docket_client=fake,
            )
            self.assertIsNone(p["seriesId"])
            self.assertEqual(fake.created_minutes, [])


class EvalScorerTests(unittest.TestCase):
    def test_scorer_passes_on_reference_bridge_meeting_1(self):
        txt = (CORE_ROOT / "evals" / "fixtures" / "bridge_meeting_1.txt").read_text(encoding="utf-8")
        exp = json.loads((CORE_ROOT / "evals" / "fixtures" / "bridge_meeting_1.expected.json").read_text(encoding="utf-8"))
        ref = {
            "meeting_name": "Bridge Project Kickoff",
            "meeting_date": "2026-02-26",
            "topics": [
                {
                    "title": "Structural Assessment",
                    "type": "Adhoc",
                    "action_items": [
                        {
                            "title": "Lead structural assessment",
                            "responsible_name": "Sarah",
                            "owner_type": "person",
                            "due_date": "2026-03-15",
                            "due_date_note": None,
                            "priority": 2,
                            "absent_hint": False,
                            "evidence_quote": "I'll take the lead on the structural assessment and have it done by March 15th.",
                        }
                    ],
                },
                {
                    "title": "Permits & Coordination",
                    "type": "Adhoc",
                    "action_items": [
                        {
                            "title": "Submit permit applications",
                            "responsible_name": "Bob",
                            "owner_type": "person",
                            "due_date": "2026-02-28",
                            "due_date_note": "end of month",
                            "priority": 2,
                            "absent_hint": False,
                            "evidence_quote": "I can handle the permit applications. Should be submitted by end of month.",
                        },
                        {
                            "title": "Set up meeting with city engineer",
                            "responsible_name": "Bob",
                            "owner_type": "person",
                            "due_date": None,
                            "due_date_note": "next week",
                            "priority": 3,
                            "absent_hint": False,
                            "evidence_quote": "Sure, I'll set up that meeting next week.",
                        },
                    ],
                },
                {
                    "title": "Kickoff Summary",
                    "type": "Adhoc",
                    "action_items": [
                        {
                            "title": "Send kickoff summary to stakeholders",
                            "responsible_name": "Project Manager",
                            "owner_type": "role_or_unknown",
                            "due_date": "2026-02-27",
                            "due_date_note": "Friday",
                            "priority": 3,
                            "absent_hint": False,
                            "evidence_quote": "I'll send the kickoff summary to all stakeholders by Friday.",
                        }
                    ],
                },
            ],
        }
        result = score_fixture(txt, exp, ref)
        self.assertEqual(result["recall"], 1.0)
        self.assertEqual(result["precision"], 1.0)
        self.assertEqual(result["dateCorrect"], 4)
        self.assertEqual(result["ownerTypeCorrect"], 4)
        self.assertEqual(result["quotesGrounded"], 4)
        self.assertEqual(result["details"], [])


if __name__ == "__main__":
    unittest.main()
