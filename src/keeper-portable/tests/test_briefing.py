"""Unit tests for INT-002 "What's New" deterministic briefing, watches, and reminders."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from keeper.briefing import build_briefing, classify_urgency, parse_iso_utc
from keeper.staging import StagingStore
from run import create_flask_app

SCHEMA_PATH = ROOT.parent / "core" / "prompts" / "whats_new.v1.schema.json"


class FakeBriefingDocketClient:
    def __init__(self) -> None:
        self.users = [
            {"id": "u-priya", "displayName": "Priya Patel", "email": "priya@example.com"},
            {"id": "u-jeff", "displayName": "Jeff Griffith", "email": "jeff@example.com"},
            {"id": "u-joe", "displayName": "Joe Rivera", "email": "joe@example.com"},
        ]
        self.open_items_by_user: dict[str, list[dict]] = {
            "u-priya": [],
            "u-jeff": [],
            "u-joe": [],
        }
        self.items_by_id: dict[str, dict] = {}
        self.history_by_id: dict[str, list[dict]] = {}
        self.forbidden_items: set[str] = set()

    def list_users(self, email=None, q=None, *, acting_user_id=None):
        return self.users

    def get_user(self, user_id, *, acting_user_id=None):
        for u in self.users:
            if u["id"] == user_id:
                return u
        raise RuntimeError("404")

    def get_open_items(self, user_id, *, series_id=None, project=None, acting_user_id=None):
        return list(self.open_items_by_user.get(user_id, []))

    def get_action_item(self, action_item_id, *, acting_user_id=None):
        if action_item_id in self.forbidden_items:
            raise RuntimeError("403 Forbidden")
        if action_item_id not in self.items_by_id:
            raise RuntimeError("404 Not Found")
        return self.items_by_id[action_item_id]

    def get_action_item_history(self, action_item_id, *, acting_user_id=None):
        return self.history_by_id.get(action_item_id, [])


class BriefingLogicTests(unittest.TestCase):
    def test_parse_iso_utc_handles_dotnet_7_digits_and_z(self):
        dt1 = parse_iso_utc("2026-12-27T16:43:10.1234567+00:00")
        dt2 = parse_iso_utc("2026-12-27T16:43:10Z")
        self.assertIsNotNone(dt1)
        self.assertIsNotNone(dt2)
        self.assertEqual(dt1.tzinfo, timezone.utc)
        self.assertEqual(dt2.tzinfo, timezone.utc)
        self.assertGreater(dt1, dt2)

    def test_classify_urgency_buckets_strict_local_dates(self):
        today = date(2026, 12, 27)
        self.assertEqual(classify_urgency("2026-12-26", today), "overdue")
        self.assertEqual(classify_urgency("2026-12-27", today), "dueToday")
        self.assertEqual(classify_urgency("2026-12-28", today), "dueThisWeek")
        self.assertEqual(classify_urgency("2027-01-03", today), "dueThisWeek")
        self.assertEqual(classify_urgency("2027-01-04", today), "onTrack")
        self.assertEqual(classify_urgency(None, today), "noDate")

    def test_personal_state_persists_across_store_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "staging.db"
            store1 = StagingStore(db)
            store1.ack_briefing("u-priya", at="2026-12-26T12:00:00+00:00")
            store1.add_watch(
                "u-priya",
                "ai-joe-1",
                note="Need Joe's proofs before client signoff",
                last_known_status="Open",
                series_name="Bridge Weekly",
                topic_title="Print Proofs",
                minutes_id="m-1",
            )
            rem = store1.upsert_reminder("u-priya", "ai-joe-1", "2026-12-27", note="Ping Joe")

            # Reopen fresh store instance (simulates restart)
            store2 = StagingStore(db)
            self.assertEqual(store2.get_last_checked_at("u-priya"), "2026-12-26T12:00:00+00:00")
            watches = store2.list_watches("u-priya")
            self.assertEqual(len(watches), 1)
            self.assertEqual(watches[0]["note"], "Need Joe's proofs before client signoff")
            reminders = store2.list_reminders("u-priya")
            self.assertEqual(len(reminders), 1)
            self.assertEqual(reminders[0]["id"], rem["id"])

            # Upsert replaces active reminder for same item instead of duplicating
            rem2 = store2.upsert_reminder("u-priya", "ai-joe-1", "2026-12-29", note="Moved to Tue")
            self.assertEqual(rem2["id"], rem["id"])
            self.assertEqual(len(store2.list_reminders("u-priya")), 1)
            self.assertEqual(store2.list_reminders("u-priya")[0]["remindOn"], "2026-12-29")

    def test_briefing_buckets_deltas_absentia_watches_reminders_and_ack(self):
        fake = FakeBriefingDocketClient()
        fake.open_items_by_user["u-priya"] = [
            {
                "id": "ai-overdue",
                "title": "Submit structural signoff",
                "responsibleId": "u-priya",
                "dueDate": "2026-12-25",
                "priority": 1,
                "status": "Open",
                "assignedInAbsentia": True,
                "seriesId": "s-1",
                "seriesName": "Bridge Weekly",
                "minutesId": "m-2",
                "topicTitle": "Structural",
                "createdAt": "2026-12-26T18:00:00+00:00",
            },
            {
                "id": "ai-carried",
                "title": "Finalize vendor schedule",
                "responsibleId": "u-priya",
                "dueDate": "2026-12-27",
                "priority": 2,
                "status": "Open",
                "assignedInAbsentia": False,
                "seriesId": "s-1",
                "seriesName": "Bridge Weekly",
                "minutesId": "m-2",
                "topicTitle": "Schedule",
                "createdAt": "2026-12-26T19:00:00+00:00",
            },
            {
                "id": "ai-old-ontrack",
                "title": "Quarterly audit prep",
                "responsibleId": "u-priya",
                "dueDate": "2027-01-15",
                "priority": 4,
                "status": "Open",
                "assignedInAbsentia": False,
                "seriesId": "s-1",
                "seriesName": "Bridge Weekly",
                "minutesId": "m-1",
                "topicTitle": "Compliance",
                "createdAt": "2026-12-10T12:00:00+00:00",
            },
        ]
        fake.items_by_id["ai-overdue"] = {
            "id": "ai-overdue",
            "title": "Submit structural signoff",
            "responsibleId": "u-priya",
            "dueDate": "2026-12-25",
            "priority": 1,
            "status": "Open",
            "assignedInAbsentia": True,
            "sourceActionItemId": None,
            "labels": [],
            "notes": [
                {
                    "id": "n-1",
                    "text": "Client asked for this by Monday.",
                    "phase": "post-meeting",
                    "authorId": "u-jeff",
                    "author": {"id": "u-jeff", "displayName": "Jeff Griffith"},
                    "createdAt": "2026-12-27T08:00:00+00:00",
                }
            ],
            "createdAt": "2026-12-26T18:00:00+00:00",
            "updatedAt": "2026-12-27T08:00:00+00:00",
        }
        fake.items_by_id["ai-carried"] = {
            "id": "ai-carried",
            "title": "Finalize vendor schedule",
            "responsibleId": "u-priya",
            "dueDate": "2026-12-27",
            "priority": 2,
            "status": "Open",
            "assignedInAbsentia": False,
            "sourceActionItemId": "ai-prev-1",
            "labels": [],
            "notes": [],
            "createdAt": "2026-12-26T19:00:00+00:00",
            "updatedAt": "2026-12-26T19:00:00+00:00",
        }
        fake.items_by_id["ai-old-ontrack"] = {
            "id": "ai-old-ontrack",
            "title": "Quarterly audit prep",
            "responsibleId": "u-priya",
            "dueDate": "2027-01-15",
            "priority": 4,
            "status": "Open",
            "assignedInAbsentia": False,
            "sourceActionItemId": None,
            "labels": [],
            "notes": [],
            "createdAt": "2026-12-10T12:00:00+00:00",
            "updatedAt": "2026-12-10T12:00:00+00:00",
        }
        # Watched item owned by Joe that just changed from Open -> Done
        fake.items_by_id["ai-joe-proofs"] = {
            "id": "ai-joe-proofs",
            "title": "Upload print proofs",
            "responsibleId": "u-joe",
            "dueDate": "2026-12-28",
            "priority": 2,
            "status": "Done",
            "assignedInAbsentia": False,
            "sourceActionItemId": None,
            "labels": [],
            "notes": [],
            "createdAt": "2026-12-20T10:00:00+00:00",
            "updatedAt": "2026-12-27T09:00:00+00:00",
        }

        with tempfile.TemporaryDirectory() as tmp:
            store = StagingStore(Path(tmp) / "staging.db")
            store.ack_briefing("u-priya", at="2026-12-26T12:00:00+00:00")
            store.add_watch(
                "u-priya",
                "ai-joe-proofs",
                note="Need before signoff",
                last_known_status="Open",
                series_name="Bridge Weekly",
                topic_title="Proofs",
                minutes_id="m-2",
            )
            store.upsert_reminder("u-priya", "ai-overdue", "2026-12-27", note="Check load calcs")
            store.upsert_reminder("u-priya", "ai-old-ontrack", "2027-01-05", note="Start draft")
            store.create_proposal(
                source_channel="slack",
                raw_transcript="Meeting: Bridge Weekly",
                extraction={"meeting_name": "Bridge Weekly", "meeting_date": "2026-12-27", "topics": []},
                review_items=[{"title": "TBD", "accepted": True, "responsibleId": None, "matchAction": "create_new"}],
            )

            now = datetime(2026, 12, 27, 15, 0, tzinfo=timezone.utc)
            res = build_briefing(
                "u-priya",
                store=store,
                docket_client=fake,
                today=date(2026, 12, 27),
                now=now,
            )

            # Verify top-level contract keys match schema
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            for key in schema["required"]:
                self.assertIn(key, res)
            self.assertEqual(res["schemaVersion"], "1.0")
            self.assertEqual(res["user"]["displayName"], "Priya Patel")

            # Summary counts
            s = res["summary"]
            self.assertEqual(s["overdueCount"], 1)
            self.assertEqual(s["dueTodayCount"], 1)
            self.assertEqual(s["dueThisWeekCount"], 0)
            self.assertEqual(s["openCount"], 3)
            self.assertEqual(s["inAbsentiaCount"], 1)
            self.assertEqual(s["pendingProposalCount"], 1)
            self.assertEqual(s["dueReminderCount"], 1)
            self.assertEqual(s["watchedCount"], 1)

            # Delta event kinds
            kinds = {e["kind"] for e in res["whatsNew"]}
            self.assertEqual(
                kinds,
                {
                    "assigned_in_absentia",
                    "carried_forward",
                    "new_note",
                    "watched_status_change",
                    "pending_proposal",
                },
            )
            self.assertEqual(len(res["reminders"]["dueNow"]), 1)
            self.assertEqual(len(res["reminders"]["upcoming"]), 1)
            self.assertTrue(res["watching"][0]["hasUpdate"])
            self.assertEqual(res["watching"][0]["ownerName"], "Joe Rivera")

            # After Mark Caught Up (ack after all fixture & proposal timestamps), newCount drops to 0
            store.ack_briefing("u-priya", at="2099-01-01T00:00:00+00:00")
            res_after = build_briefing(
                "u-priya",
                store=store,
                docket_client=fake,
                today=date(2026, 12, 27),
                now=now,
            )
            self.assertEqual(res_after["summary"]["newCount"], 0)
            self.assertEqual(res_after["whatsNew"], [])

    def test_inaccessible_watched_item_degrades_gracefully(self):
        fake = FakeBriefingDocketClient()
        fake.forbidden_items.add("ai-secret")
        with tempfile.TemporaryDirectory() as tmp:
            store = StagingStore(Path(tmp) / "staging.db")
            store.add_watch("u-priya", "ai-secret", note="Old series")
            res = build_briefing(
                "u-priya",
                store=store,
                docket_client=fake,
                today=date(2026, 12, 27),
            )
            self.assertEqual(len(res["watching"]), 1)
            self.assertTrue(res["watching"][0]["inaccessible"])


class BriefingFlaskRoutesTests(unittest.TestCase):
    def test_whats_new_watches_and_reminders_http_routes(self):
        fake = FakeBriefingDocketClient()
        fake.items_by_id["ai-1"] = {
            "id": "ai-1",
            "title": "Prep slides",
            "responsibleId": "u-joe",
            "dueDate": "2026-12-29",
            "priority": 3,
            "status": "Open",
            "assignedInAbsentia": False,
            "sourceActionItemId": None,
            "labels": [],
            "notes": [],
            "createdAt": "2026-12-27T08:00:00+00:00",
            "updatedAt": "2026-12-27T08:00:00+00:00",
        }
        with tempfile.TemporaryDirectory() as tmp:
            store = StagingStore(Path(tmp) / "staging.db")
            app = create_flask_app(store=store, docket_client=fake, enable_slack=False)
            client = app.test_client()
            hdrs = {"X-Dev-User-Id": "u-priya"}

            # Watch item
            w_res = client.post(
                "/watches",
                headers=hdrs,
                json={"actionItemId": "ai-1", "note": "Need slides for review"},
            )
            self.assertEqual(w_res.status_code, 201)
            self.assertEqual(w_res.get_json()["lastKnownStatus"], "Open")

            # Add reminder
            r_res = client.post(
                "/reminders",
                headers=hdrs,
                json={"actionItemId": "ai-1", "remindOn": "2026-12-27", "note": "Check with Joe"},
            )
            self.assertEqual(r_res.status_code, 201)
            rem_id = r_res.get_json()["id"]

            # Bad date rejected
            bad_r = client.post(
                "/reminders",
                headers=hdrs,
                json={"actionItemId": "ai-1", "remindOn": "next-tuesday"},
            )
            self.assertEqual(bad_r.status_code, 400)

            # GET /whats-new
            wn_res = client.get("/whats-new?today=2026-12-27", headers=hdrs)
            self.assertEqual(wn_res.status_code, 200)
            body = wn_res.get_json()
            self.assertEqual(body["user"]["id"], "u-priya")
            self.assertEqual(body["summary"]["watchedCount"], 1)
            self.assertEqual(body["summary"]["dueReminderCount"], 1)

            # POST /whats-new/ack
            ack_res = client.post("/whats-new/ack", headers=hdrs, json={})
            self.assertEqual(ack_res.status_code, 200)
            self.assertIsNotNone(ack_res.get_json()["lastCheckedAt"])

            # Dismiss reminder & remove watch
            del_r = client.delete(f"/reminders/{rem_id}", headers=hdrs)
            self.assertEqual(del_r.status_code, 200)
            self.assertEqual(del_r.get_json()["status"], "dismissed")

            del_w = client.delete("/watches/ai-1", headers=hdrs)
            self.assertEqual(del_w.status_code, 204)
            self.assertEqual(client.get("/watches", headers=hdrs).get_json(), [])


if __name__ == "__main__":
    unittest.main()
