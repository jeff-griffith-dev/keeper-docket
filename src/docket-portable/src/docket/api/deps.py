"""Shared domain guard helpers mirroring EndpointHelpers / SeriesEndpoints in docket-azure."""
from __future__ import annotations

from collections.abc import Generator

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from docket.exceptions import (
    ForbiddenException,
    MinutesAbandonedException,
    MinutesFinalizedException,
    NotFoundException,
    UnresolvedDraftsException,
)
from docket.mappers import as_utc
from docket.models import (
    ActionItem,
    ActionItemLabel,
    ActionItemNote,
    MeetingSeries,
    Minutes,
    MinutesAttendee,
    SeriesParticipant,
    Topic,
    TopicLabel,
)


def get_db(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    db: Session = session_factory()
    try:
        yield db
    finally:
        db.close()


def ensure_participant(series: MeetingSeries, user_id: str) -> None:
    if not any(p.user_id == user_id for p in series.participants):
        raise ForbiddenException(f"You are not a participant in series {series.id}.")


def ensure_moderator(series: MeetingSeries, user_id: str) -> None:
    participant = next((p for p in series.participants if p.user_id == user_id), None)
    if participant is None or participant.role != "Moderator":
        raise ForbiddenException("Only the series moderator may perform this action.")


def ensure_moderator_or_invited(minutes: Minutes, user_id: str) -> None:
    participant = next((p for p in minutes.series.participants if p.user_id == user_id), None)
    if participant is None or participant.role == "Informed":
        raise ForbiddenException("Only moderators and invited participants may perform this action.")


def ensure_minutes_editable(minutes: Minutes) -> None:
    if minutes.status == "Finalized":
        raise MinutesFinalizedException(minutes.id)
    if minutes.status == "Abandoned":
        raise MinutesAbandonedException(minutes.id)


def ensure_no_unresolved_drafts(series_id: str, db: Session) -> None:
    drafts = db.scalars(
        select(Minutes).where(Minutes.series_id == series_id, Minutes.status == "Draft")
    ).all()
    if drafts:
        raise UnresolvedDraftsException([(d.id, as_utc(d.scheduled_for)) for d in drafts])


def load_minutes_with_series(minutes_id: str, db: Session) -> Minutes:
    minutes = db.scalars(
        select(Minutes)
        .options(selectinload(Minutes.series).selectinload(MeetingSeries.participants))
        .where(Minutes.id == minutes_id)
    ).first()
    if minutes is None:
        raise NotFoundException("Minutes", minutes_id)
    return minutes


def load_topic_full(topic_id: str, db: Session) -> Topic:
    topic = db.scalars(
        select(Topic)
        .options(
            selectinload(Topic.info_items),
            selectinload(Topic.topic_labels).selectinload(TopicLabel.label),
            selectinload(Topic.action_items).selectinload(ActionItem.notes).selectinload(ActionItemNote.author),
            selectinload(Topic.action_items).selectinload(ActionItem.action_item_labels).selectinload(ActionItemLabel.label),
        )
        .where(Topic.id == topic_id)
    ).first()
    if topic is None:
        raise NotFoundException("Topic", topic_id)
    return topic


def load_minutes_detail_entities(minutes_id: str, series_id: str, db: Session) -> tuple[Minutes, list[SeriesParticipant]]:
    minutes = db.scalars(
        select(Minutes)
        .options(
            selectinload(Minutes.attendees).selectinload(MinutesAttendee.user),
            selectinload(Minutes.topics).selectinload(Topic.info_items),
            selectinload(Minutes.topics).selectinload(Topic.topic_labels).selectinload(TopicLabel.label),
            selectinload(Minutes.topics)
            .selectinload(Topic.action_items)
            .selectinload(ActionItem.notes)
            .selectinload(ActionItemNote.author),
            selectinload(Minutes.topics)
            .selectinload(Topic.action_items)
            .selectinload(ActionItem.action_item_labels)
            .selectinload(ActionItemLabel.label),
        )
        .where(Minutes.id == minutes_id)
    ).first()
    if minutes is None:
        raise NotFoundException("Minutes", minutes_id)

    expected = list(
        db.scalars(
            select(SeriesParticipant)
            .options(selectinload(SeriesParticipant.user))
            .where(
                SeriesParticipant.series_id == series_id,
                SeriesParticipant.role.in_(("Moderator", "Invited")),
            )
        ).all()
    )
    return minutes, expected
