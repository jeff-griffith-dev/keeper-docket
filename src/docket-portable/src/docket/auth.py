"""
Dev/Test acting-user identity dependency matching StubCurrentUserService in docket-azure.
Honors X-Dev-User-Id (valid UUID only) in Development/Testing; falls back to stub_user_id.
"""
from __future__ import annotations

import uuid

from fastapi import Request

from docket.config import Settings


def get_current_user_id(request: Request) -> str:
    settings: Settings = request.app.state.settings
    if settings.is_dev_or_test:
        raw = (request.headers.get("X-Dev-User-Id") or "").strip()
        if raw:
            try:
                return str(uuid.UUID(raw))
            except ValueError:
                pass
    return settings.stub_user_id
