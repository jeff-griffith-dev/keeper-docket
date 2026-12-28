"""Tests for MeetingSeries, Archive, and Participants RBAC (Phase 2)."""
from __future__ import annotations


def test_series_crud_participants_moderator_transfer_and_archive(client, stub_user_id):
    alice = client.post("/users", json={"email": "alice@example.com", "displayName": "Alice"}).json()
    bob = client.post("/users", json={"email": "bob@example.com", "displayName": "Bob"}).json()

    # Empty name -> 400
    assert client.post("/series", json={"name": "  "}).status_code == 400

    # Create series -> caller becomes Moderator
    s = client.post("/series", json={"name": "Bridge Project", "project": "BRIDGE"}).json()
    sid = s["id"]
    assert s["status"] == "Active"
    assert s["createdBy"] == stub_user_id

    # Non-participant cannot GET series -> 403
    assert client.get(f"/series/{sid}", headers={"X-Dev-User-Id": alice["id"]}).status_code == 403

    # Cannot add a second Moderator directly -> 422 SINGLE_MODERATOR
    bad_mod = client.post(f"/series/{sid}/participants", json={"userId": alice["id"], "role": "Moderator"})
    assert bad_mod.status_code == 422
    assert bad_mod.json()["title"] == "SINGLE_MODERATOR"

    # Add Invited and Informed participants
    p_alice = client.post(f"/series/{sid}/participants", json={"userId": alice["id"], "role": "Invited"})
    assert p_alice.status_code == 201
    assert p_alice.json()["user"]["displayName"] == "Alice"

    # Duplicate participant -> 409
    assert client.post(f"/series/{sid}/participants", json={"userId": alice["id"], "role": "Invited"}).status_code == 409

    assert client.post(f"/series/{sid}/participants", json={"userId": bob["id"], "role": "Informed"}).status_code == 201

    # Invited participant can view series, cannot update series
    assert client.get(f"/series/{sid}", headers={"X-Dev-User-Id": alice["id"]}).status_code == 200
    assert client.patch(f"/series/{sid}", json={"name": "Hack"}, headers={"X-Dev-User-Id": alice["id"]}).status_code == 403

    # Cannot remove sole Moderator -> 422 SINGLE_MODERATOR
    assert client.delete(f"/series/{sid}/participants/{stub_user_id}").status_code == 422

    # Transfer Moderator role to Alice atomically
    xfer = client.patch(f"/series/{sid}/participants/{alice['id']}", json={"role": "Moderator"})
    assert xfer.status_code == 200
    assert xfer.json()["role"] == "Moderator"

    # Old moderator is now Invited -> cannot update series; Alice can
    assert client.patch(f"/series/{sid}", json={"name": "Blocked"}).status_code == 403
    upd = client.patch(f"/series/{sid}", json={"name": "Bridge Project v2"}, headers={"X-Dev-User-Id": alice["id"]})
    assert upd.status_code == 200
    assert upd.json()["name"] == "Bridge Project v2"

    # Archive series (as new moderator Alice)
    arch = client.post(f"/series/{sid}/archive", headers={"X-Dev-User-Id": alice["id"]})
    assert arch.status_code == 200
    assert arch.json()["status"] == "Archived"

    # Default GET /series returns Active only; ?status=Archived returns archived
    assert client.get("/series", headers={"X-Dev-User-Id": alice["id"]}).json() == []
    archived_list = client.get("/series", params={"status": "Archived"}, headers={"X-Dev-User-Id": alice["id"]}).json()
    assert len(archived_list) == 1 and archived_list[0]["id"] == sid

    # Editing archived series -> 409 SERIES_ARCHIVED
    assert client.patch(f"/series/{sid}", json={"name": "Nope"}, headers={"X-Dev-User-Id": alice["id"]}).status_code == 409
