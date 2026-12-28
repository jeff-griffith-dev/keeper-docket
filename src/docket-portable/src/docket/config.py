"""Runtime configuration for Docket — Portable Stack."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_STUB_USER_ID = "00000000-0000-0000-0000-000000000001"


@dataclass(frozen=True)
class Settings:
    database_url: str
    environment: str = "Development"
    stub_user_id: str = DEFAULT_STUB_USER_ID
    seed_dev_user: bool = True

    @property
    def is_dev_or_test(self) -> bool:
        return self.environment.lower() in ("development", "testing")


def load_settings() -> Settings:
    root = Path(__file__).resolve().parents[2]
    default_db = f"sqlite:///{(root / 'docket-portable-dev.db').as_posix()}"
    env = os.environ.get("DOCKET_ENV", "Development").strip() or "Development"
    return Settings(
        database_url=os.environ.get("DATABASE_URL", default_db).strip() or default_db,
        environment=env,
        stub_user_id=os.environ.get("DOCKET_STUB_USER_ID", DEFAULT_STUB_USER_ID).strip() or DEFAULT_STUB_USER_ID,
        seed_dev_user=env.lower() == "development",
    )
