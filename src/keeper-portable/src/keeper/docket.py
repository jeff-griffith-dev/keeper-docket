"""
Docket API client.
Wraps the Docket REST API for use by Keeper (public API only, ADR-002).
"""
from __future__ import annotations

import os
from typing import Any

import httpx

DEFAULT_STUB_USER_ID = "00000000-0000-0000-0000-000000000001"


def _base_url() -> str:
    return os.environ["DOCKET_BASE_URL"].rstrip("/")


def _ssl_verify() -> bool:
    """
    Read DOCKET_SSL_VERIFY from environment.
    Defaults to False only when explicitly set to 'false'; otherwise True
    so production fails closed.
    """
    raw = os.environ.get("DOCKET_SSL_VERIFY", "true").strip().lower()
    return raw not in ("false", "0", "no", "off")


def _client(acting_user_id: str | None = None) -> httpx.Client:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if acting_user_id:
        headers["X-Dev-User-Id"] = acting_user_id
    return httpx.Client(
        base_url=_base_url(),
        verify=_ssl_verify(),
        headers=headers,
        timeout=30.0,
    )


# ── Users ─────────────────────────────────────────────────────────

def list_users(
    email: str | None = None,
    q: str | None = None,
    *,
    acting_user_id: str | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if email:
        params["email"] = email
    if q:
        params["q"] = q
    with _client(acting_user_id) as c:
        r = c.get("/users", params=params)
        r.raise_for_status()
        return r.json()


def get_user(user_id: str, *, acting_user_id: str | None = None) -> dict[str, Any]:
    with _client(acting_user_id) as c:
        r = c.get(f"/users/{user_id}")
        r.raise_for_status()
        return r.json()


def create_user(email: str, display_name: str, external_id: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"email": email, "displayName": display_name}
    if external_id:
        payload["externalId"] = external_id
    with _client() as c:
        r = c.post("/users", json=payload)
        r.raise_for_status()
        return r.json()


def get_open_items(
    user_id: str,
    *,
    series_id: str | None = None,
    project: str | None = None,
    acting_user_id: str | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if series_id:
        params["seriesId"] = series_id
    if project:
        params["project"] = project
    with _client(acting_user_id or user_id) as c:
        r = c.get(f"/users/{user_id}/open-items", params=params)
        r.raise_for_status()
        return r.json()


# ── Series ────────────────────────────────────────────────────────

def list_series(
    status: str | None = None,
    *,
    acting_user_id: str | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if status:
        params["status"] = status
    with _client(acting_user_id) as c:
        r = c.get("/series", params=params)
        r.raise_for_status()
        return r.json()


def get_series(series_id: str, *, acting_user_id: str | None = None) -> dict[str, Any]:
    with _client(acting_user_id) as c:
        r = c.get(f"/series/{series_id}")
        r.raise_for_status()
        return r.json()


def create_series(
    name: str,
    project: str | None = None,
    *,
    acting_user_id: str | None = None,
) -> dict[str, Any]:
    with _client(acting_user_id) as c:
        r = c.post("/series", json={"name": name, "project": project})
        r.raise_for_status()
        return r.json()


def list_series_participants(
    series_id: str,
    *,
    acting_user_id: str | None = None,
) -> list[dict[str, Any]]:
    with _client(acting_user_id) as c:
        r = c.get(f"/series/{series_id}/participants")
        r.raise_for_status()
        return r.json()


# ── Minutes ───────────────────────────────────────────────────────

def list_minutes_for_series(
    series_id: str,
    status: str | None = None,
    *,
    acting_user_id: str | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if status:
        params["status"] = status
    with _client(acting_user_id) as c:
        r = c.get(f"/series/{series_id}/minutes", params=params)
        r.raise_for_status()
        return r.json()


def create_minutes(
    series_id: str,
    scheduled_for: str,
    global_note: str | None = None,
    *,
    acting_user_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "seriesId": series_id,
        "scheduledFor": scheduled_for,
    }
    if global_note:
        payload["globalNote"] = global_note
    with _client(acting_user_id) as c:
        r = c.post("/minutes", json=payload)
        r.raise_for_status()
        return r.json()


def get_minutes(minutes_id: str, *, acting_user_id: str | None = None) -> dict[str, Any]:
    with _client(acting_user_id) as c:
        r = c.get(f"/minutes/{minutes_id}")
        r.raise_for_status()
        return r.json()


def list_topics(minutes_id: str, *, acting_user_id: str | None = None) -> list[dict[str, Any]]:
    with _client(acting_user_id) as c:
        r = c.get(f"/minutes/{minutes_id}/topics")
        r.raise_for_status()
        return r.json()


def get_draft_minutes(
    series_id: str,
    *,
    acting_user_id: str | None = None,
) -> dict[str, Any] | None:
    drafts = list_minutes_for_series(series_id, status="Draft", acting_user_id=acting_user_id)
    if not drafts:
        return None
    # Return the full detail for the latest draft
    return get_minutes(drafts[-1]["id"], acting_user_id=acting_user_id)


def finalize_minutes(
    minutes_id: str,
    notify_responsibles: bool = False,
    notify_all: bool = False,
    *,
    acting_user_id: str | None = None,
) -> dict[str, Any]:
    with _client(acting_user_id) as c:
        r = c.post(
            f"/minutes/{minutes_id}/finalize",
            json={
                "notifyResponsibles": notify_responsibles,
                "notifyAll": notify_all,
            },
        )
        if r.status_code == 409:
            data = r.json()
            if data.get("title") == "UNRESOLVED_ITEMS":
                err = httpx.HTTPStatusError(
                    "Unresolved non-recurring items block finalization",
                    request=r.request,
                    response=r,
                )
                err.blocking_item_ids = data.get("blockingItemIds", [])  # type: ignore[attr-defined]
                raise err
        r.raise_for_status()
        return r.json()


# ── Topics ────────────────────────────────────────────────────────

def create_topic(
    minutes_id: str,
    title: str,
    topic_type: str = "Adhoc",
    responsible_id: str | None = None,
    *,
    acting_user_id: str | None = None,
) -> dict[str, Any]:
    if topic_type not in ("Adhoc", "Recurring"):
        raise ValueError(f"Invalid topic_type '{topic_type}'. Must be 'Adhoc' or 'Recurring'.")
    payload: dict[str, Any] = {
        "title": title,
        "type": topic_type,
    }
    if responsible_id:
        payload["responsibleId"] = responsible_id
    with _client(acting_user_id) as c:
        r = c.post(f"/minutes/{minutes_id}/topics", json=payload)
        r.raise_for_status()
        return r.json()


# ── Action Items & Notes ──────────────────────────────────────────

def get_action_item(
    action_item_id: str,
    *,
    acting_user_id: str | None = None,
) -> dict[str, Any]:
    with _client(acting_user_id) as c:
        r = c.get(f"/action-items/{action_item_id}")
        r.raise_for_status()
        return r.json()


def get_action_item_history(
    action_item_id: str,
    *,
    acting_user_id: str | None = None,
) -> list[dict[str, Any]]:
    with _client(acting_user_id) as c:
        r = c.get(f"/action-items/{action_item_id}/history")
        r.raise_for_status()
        return r.json()


def create_action_item(
    topic_id: str,
    title: str,
    responsible_id: str,
    due_date: str | None = None,
    priority: int = 3,
    is_recurring: bool = False,
    assigned_in_absentia: bool | None = None,
    source_action_item_id: str | None = None,
    *,
    acting_user_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": title,
        "responsibleId": responsible_id,
        "priority": priority,
        "isRecurring": is_recurring,
    }
    if due_date:
        payload["dueDate"] = due_date
    if assigned_in_absentia is not None:
        payload["assignedInAbsentia"] = assigned_in_absentia
    if source_action_item_id:
        payload["sourceActionItemId"] = source_action_item_id
    with _client(acting_user_id) as c:
        r = c.post(f"/topics/{topic_id}/action-items", json=payload)
        r.raise_for_status()
        return r.json()


def update_action_item(
    action_item_id: str,
    *,
    acting_user_id: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    with _client(acting_user_id) as c:
        r = c.patch(f"/action-items/{action_item_id}", json=kwargs)
        r.raise_for_status()
        return r.json()


def append_note(
    action_item_id: str,
    text: str,
    *,
    acting_user_id: str | None = None,
) -> dict[str, Any]:
    with _client(acting_user_id) as c:
        r = c.post(f"/action-items/{action_item_id}/notes", json={"text": text})
        r.raise_for_status()
        return r.json()
