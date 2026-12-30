"""Edge-case, state-machine, OpenAPI coverage, and multi-meeting workflow tests for Docket Portable."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from docket.api.app import create_app
from docket.config import DEFAULT_STUB_USER_ID, Settings


def test_topic_skip_close_filter_and_delete_permissions(client):
    invited = client.post("/users", json={"email": "inv@example.com", "displayName": "Invited"}).json()
    s = client.post("/series", json={"name": "Topic Rules"}).json()
    client.post(f"/series/{s['id']}/participants", json={"userId": invited["id"], "role": "Invited"})
    m = client.post("/minutes", json={"seriesId": s["id"], "scheduledFor": "2026-03-01T12:00:00Z"}).json()

    t1 = client.post(f"/minutes/{m['id']}/topics", json={"title": "Agenda A", "type": "Recurring"}).json()
    t2 = client.post(f"/minutes/{m['id']}/topics", json={"title": "Agenda B", "type": "Adhoc"}).json()

    # Skip open topic -> OK; close topic -> clears isSkipped
    skipped = client.patch(f"/topics/{t1['id']}", json={"isSkipped": True}).json()
    assert skipped["isSkipped"] is True
    closed = client.patch(f"/topics/{t1['id']}", json={"isOpen": False}).json()
    assert closed["isOpen"] is False
    assert closed["isSkipped"] is False

    # Cannot skip closed topic -> 409 INVALID_STATUS_TRANSITION
    assert client.patch(f"/topics/{t1['id']}", json={"isSkipped": True}).status_code == 409

    # includeOpen / includeClosed filters
    open_only = client.get(f"/minutes/{m['id']}/topics", params={"includeOpen": "true", "includeClosed": "false"}).json()
    assert [t["id"] for t in open_only] == [t2["id"]]
    closed_only = client.get(f"/minutes/{m['id']}/topics", params={"includeOpen": "false", "includeClosed": "true"}).json()
    assert [t["id"] for t in closed_only] == [t1["id"]]

    # Invited participant cannot delete topic (403); Moderator can (204)
    assert client.delete(f"/topics/{t2['id']}", headers={"X-Dev-User-Id": invited["id"]}).status_code == 403
    assert client.delete(f"/topics/{t2['id']}").status_code == 204


def test_action_item_state_machine_labels_and_finalized_immutability(client, stub_user_id):
    s = client.post("/series", json={"name": "State Machine"}).json()
    m = client.post("/minutes", json={"seriesId": s["id"], "scheduledFor": "2026-03-01T12:00:00Z"}).json()
    t = client.post(f"/minutes/{m['id']}/topics", json={"title": "Core", "type": "Recurring"}).json()
    ai = client.post(f"/topics/{t['id']}/action-items", json={"title": "Ship it", "responsibleId": stub_user_id}).json()

    # Label apply -> 201, duplicate -> 409, remove -> 204
    lbl_id = "10000000-0000-0000-0000-000000000001"
    assert client.post(f"/action-items/{ai['id']}/labels", json={"labelId": lbl_id}).status_code == 201
    assert client.post(f"/action-items/{ai['id']}/labels", json={"labelId": lbl_id}).status_code == 409
    assert client.delete(f"/action-items/{ai['id']}/labels/{lbl_id}").status_code == 204
    assert client.delete(f"/action-items/{ai['id']}/labels/{lbl_id}").status_code == 404

    # Open -> Deferred -> Open -> Done -> (cannot reopen)
    assert client.patch(f"/action-items/{ai['id']}", json={"status": "Deferred"}).json()["status"] == "Deferred"
    assert client.patch(f"/action-items/{ai['id']}", json={"status": "Open"}).json()["status"] == "Open"
    assert client.patch(f"/action-items/{ai['id']}", json={"status": "Done"}).json()["status"] == "Done"
    assert client.patch(f"/action-items/{ai['id']}", json={"status": "Open"}).status_code == 409

    # Finalize -> mutations rejected with 409 MINUTES_FINALIZED
    assert client.post(f"/minutes/{m['id']}/attendees", json={"userId": stub_user_id}).status_code == 201
    assert client.post(f"/minutes/{m['id']}/finalize", json={}).status_code == 200
    assert client.patch(f"/action-items/{ai['id']}", json={"title": "Late edit"}).status_code == 409
    assert client.post(f"/minutes/{m['id']}/topics", json={"title": "Late topic"}).status_code == 409
    assert client.post(f"/action-items/{ai['id']}/labels", json={"labelId": lbl_id}).status_code == 409


def test_multi_meeting_chain_order_and_archive_draft_gate(client, stub_user_id):
    s = client.post("/series", json={"name": "Weekly Standup"}).json()
    sid = s["id"]

    m1 = client.post("/minutes", json={"seriesId": sid, "scheduledFor": "2026-03-01T12:00:00Z"}).json()
    t1 = client.post(f"/minutes/{m1['id']}/topics", json={"title": "Recurring Work", "type": "Recurring"}).json()
    ai1 = client.post(f"/topics/{t1['id']}/action-items", json={"title": "Ongoing task", "responsibleId": stub_user_id}).json()

    # Archive blocked while m1 is Draft -> 409 UNRESOLVED_DRAFTS_EXIST
    arch_blocked = client.post(f"/series/{sid}/archive")
    assert arch_blocked.status_code == 409
    assert arch_blocked.json()["title"] == "UNRESOLVED_DRAFTS_EXIST"

    # Finalize m1 -> create m2 -> abandon m2 -> create m3 -> finalize m3
    assert client.post(f"/minutes/{m1['id']}/attendees", json={"userId": stub_user_id}).status_code == 201
    assert client.post(f"/minutes/{m1['id']}/finalize", json={}).status_code == 200
    m2 = client.post("/minutes", json={"seriesId": sid, "scheduledFor": "2026-03-08T12:00:00Z"}).json()
    assert client.post(f"/minutes/{m2['id']}/abandon", json={"note": "Holiday"}).status_code == 200
    m3 = client.post("/minutes", json={"seriesId": sid, "scheduledFor": "2026-03-15T12:00:00Z"}).json()
    assert client.post(f"/minutes/{m3['id']}/attendees", json={"userId": stub_user_id}).status_code == 201
    assert client.post(f"/minutes/{m3['id']}/finalize", json={}).status_code == 200

    # Chain order matches m1 -> m2 -> m3
    chain = client.get(f"/series/{sid}/minutes").json()
    assert [m["id"] for m in chain] == [m1["id"], m2["id"], m3["id"]]
    assert [m["status"] for m in chain] == ["Finalized", "Abandoned", "Finalized"]

    # Verify original ai1 was marked Deferred by carry-forward prior to archive
    assert client.get(f"/action-items/{ai1['id']}").json()["status"] == "Deferred"

    # Archive now succeeds and atomically abandons all Open and Deferred items across the series
    assert client.post(f"/series/{sid}/archive").status_code == 200
    m3_detail = client.get(f"/minutes/{m3['id']}").json()
    assert m3_detail["topics"][0]["actionItems"][0]["status"] == "Abandoned"
    assert client.get(f"/action-items/{ai1['id']}").json()["status"] == "Abandoned"


def test_production_env_ignores_dev_user_header(tmp_path: Path):
    db_file = tmp_path / "prod-test.db"
    settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        environment="Production",
        stub_user_id=DEFAULT_STUB_USER_ID,
        seed_dev_user=True,
    )
    app = create_app(settings)
    with TestClient(app) as tc:
        other = tc.post("/users", json={"email": "other@example.com", "displayName": "Other"}).json()
        # Even with X-Dev-User-Id header, Production ignores it -> 403 on other's open items
        assert tc.get(f"/users/{other['id']}/open-items", headers={"X-Dev-User-Id": other["id"]}).status_code == 403
    app.state.engine.dispose()


def test_openapi_document_exposes_all_26_docket_paths(client):
    spec = client.get("/openapi.json").json()
    paths = set(spec["paths"].keys())
    expected_prefixes = {
        "/users",
        "/users/{user_id}",
        "/users/{user_id}/open-items",
        "/series",
        "/series/{series_id}",
        "/series/{series_id}/archive",
        "/series/{series_id}/participants",
        "/series/{series_id}/participants/{user_id}",
        "/series/{series_id}/minutes",
        "/minutes",
        "/minutes/{minutes_id}",
        "/minutes/{minutes_id}/finalize",
        "/minutes/{minutes_id}/abandon",
        "/minutes/{minutes_id}/attendees",
        "/minutes/{minutes_id}/attendees/{user_id}",
        "/minutes/{minutes_id}/topics",
        "/topics/{topic_id}",
        "/topics/{topic_id}/info-items",
        "/info-items/{info_item_id}",
        "/topics/{topic_id}/action-items",
        "/action-items/{action_item_id}",
        "/action-items/{action_item_id}/history",
        "/action-items/{action_item_id}/notes",
        "/action-items/{action_item_id}/labels",
        "/action-items/{action_item_id}/labels/{label_id}",
        "/labels",
        "/labels/{label_id}",
        "/health",
    }
    missing = expected_prefixes - paths
    assert not missing, f"Missing OpenAPI paths: {missing}"
