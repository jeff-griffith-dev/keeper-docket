"""Shared pytest fixtures for Docket — Portable Stack."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from docket.api.app import create_app
from docket.config import DEFAULT_STUB_USER_ID, Settings


@pytest.fixture()
def client(tmp_path: Path):
    db_file = tmp_path / "docket-test.db"
    settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        environment="Development",
        stub_user_id=DEFAULT_STUB_USER_ID,
        seed_dev_user=True,
    )
    app = create_app(settings)
    with TestClient(app) as tc:
        yield tc
    app.state.engine.dispose()


@pytest.fixture()
def stub_user_id() -> str:
    return DEFAULT_STUB_USER_ID
