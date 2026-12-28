"""Tests for Users, Labels, and Health endpoints (Phase 1 & 2)."""
from __future__ import annotations


def test_health_and_seeded_dev_user_and_system_labels(client, stub_user_id):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "healthy"
    assert body["service"] == "docket-portable"

    # Seeded dev stub user exists
    u = client.get(f"/users/{stub_user_id}")
    assert u.status_code == 200
    assert u.json()["email"] == "dev@docket.local"

    # 6 seeded system labels exist
    labels = client.get("/labels").json()
    assert len(labels) == 6
    assert {l["name"] for l in labels} == {
        "Decision",
        "Proposal",
        "New",
        "Status:GREEN",
        "Status:YELLOW",
        "Status:RED",
    }
    assert all(l["isSystem"] is True for l in labels)


def test_users_crud_filtering_and_duplicate_email(client):
    # Missing email -> 400 ARGUMENT_MISSING
    bad = client.post("/users", json={"email": "   ", "displayName": "Nobody"})
    assert bad.status_code == 400
    assert bad.json()["title"] == "ARGUMENT_MISSING"

    # Create users
    r1 = client.post("/users", json={"email": "Priya@Example.com", "displayName": "Priya Patel"})
    assert r1.status_code == 201
    priya = r1.json()
    assert priya["email"] == "priya@example.com"

    # Duplicate email (case-insensitive) -> 409 EMAIL_EXISTS
    dup = client.post("/users", json={"email": "priya@example.com", "displayName": "Priya 2"})
    assert dup.status_code == 409
    assert dup.json()["title"] == "EMAIL_EXISTS"

    # Filter by ?email= and ?q=
    by_email = client.get("/users", params={"email": "PRIYA@example.com"}).json()
    assert len(by_email) == 1 and by_email[0]["id"] == priya["id"]

    by_q = client.get("/users", params={"q": "patel"}).json()
    assert len(by_q) == 1 and by_q[0]["id"] == priya["id"]

    # PATCH other user forbidden (403); PATCH self succeeds (200)
    assert client.patch(f"/users/{priya['id']}", json={"displayName": "Nope"}).status_code == 403
    ok = client.patch(
        f"/users/{priya['id']}",
        json={"displayName": "Priya P.", "externalId": "ext-1"},
        headers={"X-Dev-User-Id": priya["id"]},
    )
    assert ok.status_code == 200
    assert ok.json()["displayName"] == "Priya P."
    assert ok.json()["externalId"] == "ext-1"


def test_labels_create_filter_duplicate_and_system_protection(client):
    # Filter by category
    status_labels = client.get("/labels", params={"category": "Status"}).json()
    assert len(status_labels) == 3

    # Create custom label
    created = client.post("/labels", json={"name": "Blocked", "category": "Action", "color": "#FF0000"})
    assert created.status_code == 201
    lbl = created.json()
    assert lbl["isSystem"] is False

    # Duplicate label -> 409
    assert client.post("/labels", json={"name": "Blocked", "category": "Action"}).status_code == 409

    # Delete custom label -> 204
    assert client.delete(f"/labels/{lbl['id']}").status_code == 204

    # Delete system label -> 403 SYSTEM_LABEL
    sys_del = client.delete("/labels/10000000-0000-0000-0000-000000000001")
    assert sys_del.status_code == 403
    assert sys_del.json()["title"] == "SYSTEM_LABEL"
