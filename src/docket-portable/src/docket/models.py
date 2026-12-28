"""
SQLAlchemy 2.0 ORM models for Docket (portable across SQLite and PostgreSQL).
Follows docs/01-spec/docket-domain-model.md and mirrors src/docket-azure entities.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class MeetingSeries(Base):
    __tablename__ = "meeting_series"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    project: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="Active", nullable=False)
    external_calendar_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    participants: Mapped[list[SeriesParticipant]] = relationship(
        back_populates="series", cascade="all, delete-orphan"
    )
    minutes: Mapped[list[Minutes]] = relationship(back_populates="series")


class SeriesParticipant(Base):
    __tablename__ = "series_participants"
    __table_args__ = (UniqueConstraint("series_id", "user_id", name="uq_series_participant"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    series_id: Mapped[str] = mapped_column(String(36), ForeignKey("meeting_series.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    series: Mapped[MeetingSeries] = relationship(back_populates="participants")
    user: Mapped[User] = relationship()


class Minutes(Base):
    __tablename__ = "minutes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    series_id: Mapped[str] = mapped_column(String(36), ForeignKey("meeting_series.id"), nullable=False, index=True)
    previous_minutes_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("minutes.id"), nullable=True)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="Draft", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finalized_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    abandoned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    abandoned_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    abandonment_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    global_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    global_note_pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    series: Mapped[MeetingSeries] = relationship(back_populates="minutes")
    attendees: Mapped[list[MinutesAttendee]] = relationship(
        back_populates="minutes", cascade="all, delete-orphan"
    )
    topics: Mapped[list[Topic]] = relationship(
        back_populates="minutes", cascade="all, delete-orphan"
    )


class MinutesAttendee(Base):
    __tablename__ = "minutes_attendees"
    __table_args__ = (UniqueConstraint("minutes_id", "user_id", name="uq_minutes_attendee"),)

    minutes_id: Mapped[str] = mapped_column(String(36), ForeignKey("minutes.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), primary_key=True)

    minutes: Mapped[Minutes] = relationship(back_populates="attendees")
    user: Mapped[User] = relationship()


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    minutes_id: Mapped[str] = mapped_column(String(36), ForeignKey("minutes.id", ondelete="CASCADE"), nullable=False, index=True)
    source_topic_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("topics.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    type: Mapped[str] = mapped_column(String(32), default="Adhoc", nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_skipped: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    responsible_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    minutes: Mapped[Minutes] = relationship(back_populates="topics")
    info_items: Mapped[list[InfoItem]] = relationship(
        back_populates="topic", cascade="all, delete-orphan"
    )
    action_items: Mapped[list[ActionItem]] = relationship(
        back_populates="topic", cascade="all, delete-orphan"
    )
    topic_labels: Mapped[list[TopicLabel]] = relationship(
        back_populates="topic", cascade="all, delete-orphan"
    )


class InfoItem(Base):
    __tablename__ = "info_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    topic_id: Mapped[str] = mapped_column(String(36), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    pinned_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    topic: Mapped[Topic] = relationship(back_populates="info_items")


class ActionItem(Base):
    __tablename__ = "action_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    topic_id: Mapped[str] = mapped_column(String(36), ForeignKey("topics.id", ondelete="CASCADE"), nullable=False, index=True)
    source_action_item_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("action_items.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(1000), nullable=False)
    responsible_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="Open", nullable=False, index=True)
    is_recurring: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    assigned_in_absentia: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    topic: Mapped[Topic] = relationship(back_populates="action_items")
    notes: Mapped[list[ActionItemNote]] = relationship(
        back_populates="action_item", cascade="all, delete-orphan"
    )
    action_item_labels: Mapped[list[ActionItemLabel]] = relationship(
        back_populates="action_item", cascade="all, delete-orphan"
    )


class ActionItemNote(Base):
    __tablename__ = "action_item_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    action_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("action_items.id", ondelete="CASCADE"), nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    phase: Mapped[str] = mapped_column(String(32), nullable=False)
    author_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    action_item: Mapped[ActionItem] = relationship(back_populates="notes")
    author: Mapped[User] = relationship()


class Label(Base):
    __tablename__ = "labels"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    color: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ActionItemLabel(Base):
    __tablename__ = "action_item_labels"

    action_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("action_items.id", ondelete="CASCADE"), primary_key=True)
    label_id: Mapped[str] = mapped_column(String(36), ForeignKey("labels.id", ondelete="CASCADE"), primary_key=True)

    action_item: Mapped[ActionItem] = relationship(back_populates="action_item_labels")
    label: Mapped[Label] = relationship()


class TopicLabel(Base):
    __tablename__ = "topic_labels"

    topic_id: Mapped[str] = mapped_column(String(36), ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True)
    label_id: Mapped[str] = mapped_column(String(36), ForeignKey("labels.id", ondelete="CASCADE"), primary_key=True)

    topic: Mapped[Topic] = relationship(back_populates="topic_labels")
    label: Mapped[Label] = relationship()
