"""Tests for Topics, InfoItems, ActionItems, SourceActionItemId cycle guard, Notes & Dev Identity (Phase 4)."""
from __future__ import annotations


def test_notes_phase_author_hydration_source_cycle_guard_and_dev_identity(client, stub_user_id):
    priya = client.post("/users", json={"email": "priya@example.com", "displayName": "Priya Patel"}).json()
    jeff = client.post("/users", json={"email": "jeff@example.com", "displayName": "Jeff Griffith"}).json()
    informed = client.post("/users", json={"email": "info@example.com", "displayName": "Informed"}).json()

    s1 = client.post("/series", json={"name": "Series 1", "project": "ALPHA"}).json()
    s2 = client.post("/series", json={"name": "Series 2", "project": "BETA"}).json()
    client.post(f"/series/{s1['id']}/participants", json={"userId": priya["id"], "role": "Invited"})
    client.post(f"/series/{s1['id']}/participants", json={"userId": jeff["id"], "role": "Invited"})
    client.post(f"/series/{s1['id']}/participants", json={"userId": informed["id"], "role": "Informed"})

    m1 = client.post("/minutes", json={"seriesId": s1["id"], "scheduledFor": "2026-02-26T12:00:00Z"}).json()
    m_other = client.post("/minutes", json={"seriesId": s2["id"], "scheduledFor": "2026-02-26T12:00:00Z"}).json()

    t1 = client.post(f"/minutes/{m1['id']}/topics", json={"title": "Ops", "type": "Recurring"}).json()
    t_other = client.post(f"/minutes/{m_other['id']}/topics", json={"title": "Other", "type": "Recurring"}).json()

    # InfoItem CRUD
    info = client.post(f"/topics/{t1['id']}/info-items", json={"text": "Decision logged"}).json()
    assert client.patch(f"/info-items/{info['id']}", json={"text": "Decision updated"}).json()["text"] == "Decision updated"
    assert client.delete(f"/info-items/{info['id']}").status_code == 204

    # Informed participant cannot own an action item -> 422 INFORMED_OWNER
    inf_ai = client.post(f"/topics/{t1['id']}/action-items", json={"title": "Nope", "responsibleId": informed["id"]})
    assert inf_ai.status_code == 422
    assert inf_ai.json()["title"] == "INFORMED_OWNER"

    # Create two items in Series 1 and one in Series 2
    a1 = client.post(f"/topics/{t1['id']}/action-items", json={"title": "Item 1", "responsibleId": priya["id"], "dueDate": "2026-03-01", "priority": 2}).json()
    a2 = client.post(f"/topics/{t1['id']}/action-items", json={"title": "Item 2", "responsibleId": priya["id"], "sourceActionItemId": a1["id"]}).json()
    a_other = client.post(f"/topics/{t_other['id']}/action-items", json={"title": "Cross series", "responsibleId": stub_user_id}).json()

    # Cannot set Abandoned directly -> 409
    assert client.patch(f"/action-items/{a1['id']}", json={"status": "Abandoned"}).status_code == 409

    # Self-reference -> 422 INVALID_SOURCE_ACTION_ITEM
    assert client.patch(f"/action-items/{a1['id']}", json={"sourceActionItemId": a1["id"]}).status_code == 422
    # Cross-series source -> 422 INVALID_SOURCE_ACTION_ITEM
    assert client.patch(f"/action-items/{a1['id']}", json={"sourceActionItemId": a_other["id"]}).status_code == 422
    # Cycle (a1 -> a2 -> a1) -> 422 INVALID_SOURCE_ACTION_ITEM
    cyc = client.patch(f"/action-items/{a1['id']}", json={"sourceActionItemId": a2["id"]})
    assert cyc.status_code == 422
    assert cyc.json()["title"] == "INVALID_SOURCE_ACTION_ITEM"

    # Meeting-phase note authored by Jeff via X-Dev-User-Id -> hydrated author!
    n1 = client.post(
        f"/action-items/{a1['id']}/notes",
        json={"text": "Extracted quote"},
        headers={"X-Dev-User-Id": jeff["id"]},
    )
    assert n1.status_code == 201
    assert n1.json()["phase"] == "Meeting"
    assert n1.json()["authorId"] == jeff["id"]
    assert n1.json()["author"]["displayName"] == "Jeff Griffith"

    # Informed participant cannot append note -> 403
    assert client.post(
        f"/action-items/{a1['id']}/notes",
        json={"text": "Blocked"},
        headers={"X-Dev-User-Id": informed["id"]},
    ).status_code == 403

    # Finalize m1 -> subsequent note is PostMeeting phase
    assert client.post(f"/minutes/{m1['id']}/attendees", json={"userId": stub_user_id}).status_code == 201
    assert client.post(f"/minutes/{m1['id']}/finalize", json={}).status_code == 200
    n2 = client.post(
        f"/action-items/{a1['id']}/notes",
        json={"text": "Follow-up update"},
        headers={"X-Dev-User-Id": priya["id"]},
    )
    assert n2.status_code == 201
    assert n2.json()["phase"] == "PostMeeting"
    assert n2.json()["author"]["displayName"] == "Priya Patel"

    # Dev identity open-items: Priya sees her 2 items, stub user gets 403 on Priya's open-items
    priya_items = client.get(f"/users/{priya['id']}/open-items", headers={"X-Dev-User-Id": priya["id"]})
    assert priya_items.status_code == 200
    assert len(priya_items.json()) == 2
    assert priya_items.json()[0]["dueDate"] == "2026-03-01"  # dated before null dueDate

    assert client.get(f"/users/{priya['id']}/open-items").status_code == 403
    # Malformed X-Dev-User-Id safely falls back to stub user
    assert client.get(f"/users/{stub_user_id}/open-items", headers={"X-Dev-User-Id": "not-a-guid"}).status_code == 200


def test_post_finalization_task_completion_adr009(client, stub_user_id):
    """ADR-009: status-only Open -> Done succeeds on Finalized minutes, definitions & defer remain 409."""
    series = client.post("/series", json={"name": "ADR-009 Portable"}).json()
    m1 = client.post("/minutes", json={"seriesId": series["id"], "scheduledFor": "2026-03-01T12:00:00Z"}).json()
    t1 = client.post(f"/minutes/{m1['id']}/topics", json={"title": "Deliverables", "type": "Recurring"}).json()

    a_finish = client.post(
        f"/topics/{t1['id']}/action-items",
        json={"title": "Finish between meetings", "responsibleId": stub_user_id},
    ).json()
    a_carry = client.post(
        f"/topics/{t1['id']}/action-items",
        json={"title": "Still open next week", "responsibleId": stub_user_id},
    ).json()

    assert client.post(f"/minutes/{m1['id']}/attendees", json={"userId": stub_user_id}).status_code == 201
    assert client.post(f"/minutes/{m1['id']}/finalize", json={}).status_code == 200

    # Definition edits, combined edit+done, and defer remain blocked -> 409 MINUTES_FINALIZED
    r_title = client.patch(f"/action-items/{a_finish['id']}", json={"title": "Renamed"})
    assert r_title.status_code == 409 and r_title.json()["title"] == "MINUTES_FINALIZED"

    r_combo = client.patch(f"/action-items/{a_finish['id']}", json={"title": "Renamed", "status": "done"})
    assert r_combo.status_code == 409 and r_combo.json()["title"] == "MINUTES_FINALIZED"

    r_defer = client.patch(f"/action-items/{a_finish['id']}", json={"status": "deferred"})
    assert r_defer.status_code == 409 and r_defer.json()["title"] == "MINUTES_FINALIZED"

    # Status-only Open -> Done succeeds -> 200 OK
    r_done = client.patch(f"/action-items/{a_finish['id']}", json={"status": "done"})
    assert r_done.status_code == 200
    assert r_done.json()["status"] == "Done"

    # Next meeting carries forward only the still-open item
    m2 = client.post("/minutes", json={"seriesId": series["id"], "scheduledFor": "2026-03-08T12:00:00Z"}).json()
    m2_detail = client.get(f"/minutes/{m2['id']}").json()
    carried_titles = [a["title"] for t in m2_detail["topics"] for a in t["actionItems"]]
    assert carried_titles == ["Still open next week"]

    # Carried-forward historical item (now Deferred) cannot be marked Done out of order -> 409 INVALID_STATUS_TRANSITION
    r_hist = client.patch(f"/action-items/{a_carry['id']}", json={"status": "done"})
    assert r_hist.status_code == 409 and r_hist.json()["title"] == "INVALID_STATUS_TRANSITION"

    # Abandoned minutes still reject status=done -> 422 MINUTES_ABANDONED
    assert client.post(f"/minutes/{m2['id']}/abandon", json={"note": "Cancelled"}).status_code == 200
    m2_item_id = m2_detail["topics"][0]["actionItems"][0]["id"]
    r_aband = client.patch(f"/action-items/{m2_item_id}", json={"status": "done"})
    assert r_aband.status_code == 422 and r_aband.json()["title"] == "MINUTES_ABANDONED"
