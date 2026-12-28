"""
Database engine, session factory, schema initialization, and idempotent seeding
(system labels + dev stub user matching src/docket-azure).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from docket.config import DEFAULT_STUB_USER_ID, Settings
from docket.models import Base, Label, User

SEED_EPOCH = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

SYSTEM_LABELS: tuple[dict[str, object], ...] = (
    {"id": "10000000-0000-0000-0000-000000000001", "name": "Decision", "category": "Action", "is_system": True, "color": "#1565C0"},
    {"id": "10000000-0000-0000-0000-000000000002", "name": "Proposal", "category": "Action", "is_system": True, "color": "#6A1B9A"},
    {"id": "10000000-0000-0000-0000-000000000003", "name": "New", "category": "Action", "is_system": True, "color": "#37474F"},
    {"id": "10000000-0000-0000-0000-000000000004", "name": "Status:GREEN", "category": "Status", "is_system": True, "color": "#2E7D32"},
    {"id": "10000000-0000-0000-0000-000000000005", "name": "Status:YELLOW", "category": "Status", "is_system": True, "color": "#F57F17"},
    {"id": "10000000-0000-0000-0000-000000000006", "name": "Status:RED", "category": "Status", "is_system": True, "color": "#B71C1C"},
)


def create_docket_engine(database_url: str) -> Engine:
    is_sqlite = database_url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(database_url, connect_args=connect_args, future=True)

    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_conn, _conn_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def init_and_seed(engine: Engine, settings: Settings) -> sessionmaker[Session]:
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with session_factory() as db:
        for spec in SYSTEM_LABELS:
            existing = db.get(Label, spec["id"])
            if existing is None:
                db.add(Label(
                    id=str(spec["id"]),
                    name=str(spec["name"]),
                    category=str(spec["category"]),
                    color=str(spec["color"]),
                    is_system=True,
                    created_at=SEED_EPOCH,
                ))

        if settings.seed_dev_user:
            stub_id = settings.stub_user_id or DEFAULT_STUB_USER_ID
            if db.get(User, stub_id) is None:
                db.add(User(
                    id=stub_id,
                    email="dev@docket.local",
                    display_name="Dev User (Stub)",
                ))

        db.commit()

    return session_factory
