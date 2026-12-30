"""Tests for Minutes, Pre-Creation Gate, Attendees, Carry-Forward, ADR-006 Finalize & Abandon (Phase 3)."""
from __future__ import annotations


def _seed_series_with_participants(client):
    sarah = client.post("/users", json={"email": "sarah@example.com", "displayName": "Sarah"}).json()
    informed = client.post("/users", json={"email": "exec@example.com", "displayName": "Exec"}).json()
    outsider = client.post("/users", json={"email": "out@example.com", "displayName": "Outsider"}).json()
    s = client.post("/series", json={"name": "Bridge Kickoff", "project": "BRIDGE"}).json()
    client.post(f"/series/{s['id']}/participants", json={"userId": sarah["id"], "role": "Invited"})
    client.post(f"/series/{s['id']}/participants", json={"userId": informed["id"], "role": "Informed"})
    return s, sarah, informed, outsider


def test_pre_creation_gate_attendees_and_abandon(client):
    s, sarah, informed, outsider = _seed_series_with_participants(client)
    sid = s["id"]

    # Create Draft Minutes 1
    m1_resp = client.post("/minutes", json={"seriesId": sid, "scheduledFor": "2026-02-26T12:00:00Z", "globalNote": "Kickoff"})
    assert m1_resp.status_code == 201
    m1 = m1_resp.json()
    assert m1["status"] == "Draft"

    # Pre-creation gate blocks creating second Draft -> 409 UNRESOLVED_DRAFTS_EXIST (camelCase)
    blocked = client.post("/minutes", json={"seriesId": sid, "scheduledFor": "2026-03-05T12:00:00Z"})
    assert blocked.status_code == 409
    err = blocked.json()
    assert err["title"] == "UNRESOLVED_DRAFTS_EXIST"
    assert len(err["unresolvedMinutes"]) == 1
    assert err["unresolvedMinutes"][0]["id"] == m1["id"]

    # AddAttendee rules: outsider -> 404, Informed -> 422, Invited -> 201, duplicate -> 409
    assert client.post(f"/minutes/{m1['id']}/attendees", json={"userId": outsider["id"]}).status_code == 404
    inf_att = client.post(f"/minutes/{m1['id']}/attendees", json={"userId": informed["id"]})
    assert inf_att.status_code == 422
    assert inf_att.json()["title"] == "INFORMED_ATTENDEE"

    ok_att = client.post(f"/minutes/{m1['id']}/attendees", json={"userId": sarah["id"]})
    assert ok_att.status_code == 201
    assert ok_att.json()["user"]["displayName"] == "Sarah"

    dup_att = client.post(f"/minutes/{m1['id']}/attendees", json={"userId": sarah["id"]})
    assert dup_att.status_code == 409
    assert dup_att.json()["title"] == "DUPLICATE_ATTENDEE"

    # Add an item then test Abandon requires non-empty note
    t = client.post(f"/minutes/{m1['id']}/topics", json={"title": "Temp", "type": "Adhoc"}).json()
    ai = client.post(f"/topics/{t['id']}/action-items", json={"title": "Do X", "responsibleId": sarah["id"]}).json()
    assert ai["assignedInAbsentia"] is False  # Sarah is an attendee!

    assert client.post(f"/minutes/{m1['id']}/abandon", json={"note": "   "}).status_code == 422
    ab = client.post(f"/minutes/{m1['id']}/abandon", json={"note": "Meeting cancelled"})
    assert ab.status_code == 200
    assert ab.json()["status"] == "Abandoned"
    assert ab.json()["abandonmentNote"] == "Meeting cancelled"

    # Item under abandoned Minutes is system-abandoned
    ai_after = client.get(f"/action-items/{ai['id']}").json()
    assert ai_after["status"] == "Abandoned"

    # After abandonment, pre-creation gate opens again
    m2 = client.post("/minutes", json={"seriesId": sid, "scheduledFor": "2026-03-05T12:00:00Z"})
    assert m2.status_code == 201
    assert m2.json()["previousMinutesId"] == m1["id"]


def test_adr006_finalize_gate_adhoc_defer_promotion_and_mechanical_carry_forward(client, stub_user_id):
    s, sarah, _informed, _outsider = _seed_series_with_participants(client)
    sid = s["id"]

    m1 = client.post("/minutes", json={"seriesId": sid, "scheduledFor": "2026-02-26T12:00:00Z", "globalNote": "Pinned note"}).json()
    client.patch(f"/minutes/{m1['id']}", json={"globalNotePinned": True})

    t_adhoc = client.post(f"/minutes/{m1['id']}/topics", json={"title": "Permits", "type": "Adhoc"}).json()
    ai_done = client.post(f"/topics/{t_adhoc['id']}/action-items", json={"title": "Draft permit", "responsibleId": sarah["id"], "priority": 2}).json()
    ai_defer = client.post(f"/topics/{t_adhoc['id']}/action-items", json={"title": "Submit permit", "responsibleId": sarah["id"], "priority": 1}).json()
    # Sarah wasn't added as attendee -> assignedInAbsentia auto-derived as True
    assert ai_done["assignedInAbsentia"] is True

    # Apply a label to ai_defer to verify label carry-forward
    client.post(f"/action-items/{ai_defer['id']}/labels", json={"labelId": "10000000-0000-0000-0000-000000000001"})

    # ADR-010: finalize with 0 attendees is blocked with 409 NO_ATTENDEES
    fin_no_att = client.post(f"/minutes/{m1['id']}/finalize", json={})
    assert fin_no_att.status_code == 409
    assert fin_no_att.json()["title"] == "NO_ATTENDEES"

    # Record moderator as attending (Sarah remains absent -> her items stay assignedInAbsentia=True)
    assert client.post(f"/minutes/{m1['id']}/attendees", json={"userId": stub_user_id}).status_code == 201

    # Finalize blocked with 409 UNRESOLVED_ITEMS listing both open items on Adhoc topic
    fin_blocked = client.post(f"/minutes/{m1['id']}/finalize", json={"notifyResponsibles": False, "notifyAll": False})
    assert fin_blocked.status_code == 409
    err = fin_blocked.json()
    assert err["title"] == "UNRESOLVED_ITEMS"
    assert set(err["blockingItemIds"]) == {ai_done["id"], ai_defer["id"]}

    # Mark first Done, Defer second -> Adhoc topic auto-promotes to Recurring (ADR-006 amendment!)
    assert client.patch(f"/action-items/{ai_done['id']}", json={"status": "Done"}).status_code == 200
    assert client.patch(f"/action-items/{ai_defer['id']}", json={"status": "Deferred"}).status_code == 200

    t_after = client.get(f"/topics/{t_adhoc['id']}").json()
    assert t_after["type"] == "Recurring"
    assert t_after["isOpen"] is True

    # Now Finalize succeeds
    fin = client.post(f"/minutes/{m1['id']}/finalize", json={})
    assert fin.status_code == 200
    assert fin.json()["status"] == "Finalized"
    assert fin.json()["version"] == 1

    # Creating Meeting 2 mechanically carries forward promoted Recurring topic, deferred item, label, and pinned global note!
    m2 = client.post("/minutes", json={"seriesId": sid, "scheduledFor": "2026-03-05T12:00:00Z"}).json()
    assert m2["previousMinutesId"] == m1["id"]
    assert m2["globalNote"] == "Pinned note"
    assert len(m2["topics"]) == 1
    t2 = m2["topics"][0]
    assert t2["title"] == "Permits"
    assert t2["sourceTopicId"] == t_adhoc["id"]
    assert len(t2["actionItems"]) == 1
    ai2 = t2["actionItems"][0]
    assert ai2["title"] == "Submit permit"
    assert ai2["sourceActionItemId"] == ai_defer["id"]
    assert ai2["status"] == "Open"
    assert ai2["assignedInAbsentia"] is False
    assert [l["name"] for l in ai2["labels"]] == ["Decision"]

    # ADR-010: bidirectional assignedInAbsentia sync when adding/removing Sarah on draft m2
    assert client.post(f"/minutes/{m2['id']}/attendees", json={"userId": sarah["id"]}).status_code == 201
    assert client.get(f"/action-items/{ai2['id']}").json()["assignedInAbsentia"] is False
    assert client.delete(f"/minutes/{m2['id']}/attendees/{sarah['id']}").status_code == 204
    assert client.get(f"/action-items/{ai2['id']}").json()["assignedInAbsentia"] is True
    assert client.post(f"/minutes/{m2['id']}/attendees", json={"userId": sarah["id"]}).status_code == 201
    assert client.get(f"/action-items/{ai2['id']}").json()["assignedInAbsentia"] is False

    # Lineage history returns 2-node chain oldest -> newest
    hist = client.get(f"/action-items/{ai2['id']}/history").json()
    assert [node["id"] for node in hist] == [ai_defer["id"], ai2["id"]]
    assert hist[0]["minutesStatus"] == "Finalized"
    assert hist[1]["minutesStatus"] == "Draft"
