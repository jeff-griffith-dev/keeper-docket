"""Minutes & Attendees endpoints matching src/docket-azure/src/Docket.Api/Endpoints/MinutesEndpoints.cs."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from docket.api.deps import (
    ensure_minutes_editable,
    ensure_moderator,
    ensure_moderator_or_invited,
    ensure_no_unresolved_drafts,
    ensure_participant,
    get_db,
    load_minutes_detail_entities,
    load_minutes_with_series,
)
from docket.auth import get_current_user_id
from docket.exceptions import (
    AbandonmentNoteRequiredException,
    ArgumentMissingException,
    DuplicateAttendeeException,
    InformedAttendeeException,
    InvalidStatusTransitionException,
    MinutesAbandonedException,
    MinutesFinalizedException,
    NoAttendeesException,
    NotFoundException,
    SeriesArchivedException,
    UnresolvedNonRecurringItemsException,
)
from docket.mappers import as_utc, map_minutes_detail, map_user
from docket.models import (
    ActionItem,
    ActionItemLabel,
    MeetingSeries,
    Minutes,
    MinutesAttendee,
    Topic,
    User,
    utc_now,
)
from docket.schemas import (
    AbandonMinutesRequest,
    AddAttendeeRequest,
    AttendeeResponse,
    CreateMinutesRequest,
    FinalizeMinutesRequest,
    MinutesDetailResponse,
    UpdateMinutesRequest,
)

router = APIRouter(prefix="/minutes", tags=["minutes"])


@router.post("", response_model=MinutesDetailResponse, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=MinutesDetailResponse, status_code=status.HTTP_201_CREATED, include_in_schema=False)
def create_minutes(
    request: CreateMinutesRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> MinutesDetailResponse:
    if not request.seriesId or not request.seriesId.strip() or request.seriesId.strip() == "00000000-0000-0000-0000-000000000000":
        raise ArgumentMissingException("SeriesId")

    series_id = request.seriesId.strip()
    series = db.scalars(
        select(MeetingSeries)
        .options(selectinload(MeetingSeries.participants))
        .where(MeetingSeries.id == series_id)
    ).first()
    if series is None:
        raise NotFoundException("MeetingSeries", series_id)

    ensure_moderator(series, current_user_id)
    if series.status == "Archived":
        raise SeriesArchivedException(series_id)

    # Pre-creation gate: no unresolved drafts anywhere in the chain
    ensure_no_unresolved_drafts(series_id, db)

    all_series_minutes = list(
        db.scalars(
            select(Minutes)
            .options(
                selectinload(Minutes.topics)
                .selectinload(Topic.action_items)
                .selectinload(ActionItem.action_item_labels)
            )
            .where(Minutes.series_id == series_id)
        ).all()
    )

    latest_minutes = max(all_series_minutes, key=lambda m: as_utc(m.created_at), default=None)
    finalized_candidates = [m for m in all_series_minutes if m.status == "Finalized" and m.finalized_at is not None]
    last_finalized = max(finalized_candidates, key=lambda m: as_utc(m.finalized_at), default=None)  # type: ignore[arg-type]

    global_note = (
        last_finalized.global_note
        if (last_finalized is not None and last_finalized.global_note_pinned)
        else request.globalNote
    )

    new_minutes = Minutes(
        series_id=series_id,
        previous_minutes_id=latest_minutes.id if latest_minutes is not None else None,
        scheduled_for=as_utc(request.scheduledFor),
        global_note=global_note,
    )
    db.add(new_minutes)
    db.flush()

    # Mechanical carry-forward: recurring open topics from last finalized Minutes
    if last_finalized is not None:
        recurring_open_topics = sorted(
            [t for t in last_finalized.topics if t.type == "Recurring" and t.is_open],
            key=lambda t: t.sort_order,
        )
        now = utc_now()
        for source_topic in recurring_open_topics:
            new_topic = Topic(
                minutes_id=new_minutes.id,
                source_topic_id=source_topic.id,
                title=source_topic.title,
                type="Recurring",
                is_open=True,
                is_skipped=False,
                sort_order=source_topic.sort_order,
                responsible_id=source_topic.responsible_id,
            )
            db.add(new_topic)
            db.flush()

            open_items = [a for a in source_topic.action_items if a.status in ("Open", "Deferred")]
            for source_item in open_items:
                if source_item.status == "Open":
                    source_item.status = "Deferred"
                    source_item.updated_at = now

                new_item = ActionItem(
                    topic_id=new_topic.id,
                    source_action_item_id=source_item.id,
                    title=source_item.title,
                    responsible_id=source_item.responsible_id,
                    due_date=source_item.due_date,
                    priority=source_item.priority,
                    status="Open",
                    is_recurring=source_item.is_recurring,
                    assigned_in_absentia=False,
                    created_by=current_user_id,
                )
                db.add(new_item)
                db.flush()

                for al in source_item.action_item_labels:
                    db.add(ActionItemLabel(action_item_id=new_item.id, label_id=al.label_id))

    db.commit()
    minutes_loaded, expected = load_minutes_detail_entities(new_minutes.id, series_id, db)
    response.headers["Location"] = f"/minutes/{new_minutes.id}"
    return map_minutes_detail(minutes_loaded, expected)


@router.get("/{minutes_id}", response_model=MinutesDetailResponse)
def get_minutes(
    minutes_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> MinutesDetailResponse:
    minutes = load_minutes_with_series(minutes_id, db)
    ensure_participant(minutes.series, current_user_id)
    loaded, expected = load_minutes_detail_entities(minutes_id, minutes.series_id, db)
    return map_minutes_detail(loaded, expected)


@router.patch("/{minutes_id}", response_model=MinutesDetailResponse)
def update_minutes(
    minutes_id: str,
    request: UpdateMinutesRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> MinutesDetailResponse:
    minutes = load_minutes_with_series(minutes_id, db)
    ensure_moderator_or_invited(minutes, current_user_id)
    ensure_minutes_editable(minutes)

    if request.scheduledFor is not None:
        minutes.scheduled_for = as_utc(request.scheduledFor)
    if request.globalNote is not None:
        minutes.global_note = request.globalNote
    if request.globalNotePinned is not None:
        minutes.global_note_pinned = request.globalNotePinned
    minutes.updated_at = utc_now()

    db.commit()
    loaded, expected = load_minutes_detail_entities(minutes_id, minutes.series_id, db)
    return map_minutes_detail(loaded, expected)


@router.post("/{minutes_id}/finalize", response_model=MinutesDetailResponse)
def finalize_minutes(
    minutes_id: str,
    request: FinalizeMinutesRequest | None = None,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> MinutesDetailResponse:
    minutes = load_minutes_with_series(minutes_id, db)
    ensure_moderator(minutes.series, current_user_id)

    if minutes.status == "Finalized":
        raise InvalidStatusTransitionException("Finalized", "Finalized")
    if minutes.status == "Abandoned":
        raise MinutesAbandonedException(minutes_id)

    # ADR-010: cannot finalize a meeting with zero recorded attendees.
    has_attendee = db.scalar(
        select(MinutesAttendee.user_id).where(MinutesAttendee.minutes_id == minutes_id).limit(1)
    )
    if has_attendee is None:
        raise NoAttendeesException(minutes_id)

    # ADR-006 (amended 2026-12-25): block Open or Deferred on non-Recurring topics
    blocking_ids = list(
        db.scalars(
            select(ActionItem.id)
            .join(Topic, ActionItem.topic_id == Topic.id)
            .where(
                Topic.minutes_id == minutes_id,
                Topic.type != "Recurring",
                ActionItem.status.in_(("Open", "Deferred")),
            )
        ).all()
    )
    if blocking_ids:
        raise UnresolvedNonRecurringItemsException(minutes_id, blocking_ids)

    now = utc_now()
    minutes.status = "Finalized"
    minutes.version = 1
    minutes.finalized_at = now
    minutes.finalized_by = current_user_id
    minutes.updated_at = now

    db.commit()
    loaded, expected = load_minutes_detail_entities(minutes_id, minutes.series_id, db)
    return map_minutes_detail(loaded, expected)


@router.post("/{minutes_id}/abandon", response_model=MinutesDetailResponse)
def abandon_minutes(
    minutes_id: str,
    request: AbandonMinutesRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> MinutesDetailResponse:
    minutes = load_minutes_with_series(minutes_id, db)
    ensure_moderator(minutes.series, current_user_id)

    if not request.note or not request.note.strip():
        raise AbandonmentNoteRequiredException()
    if minutes.status == "Finalized":
        raise MinutesFinalizedException(minutes_id)
    if minutes.status == "Abandoned":
        raise MinutesAbandonedException(minutes_id)

    now = utc_now()
    minutes.status = "Abandoned"
    minutes.abandoned_at = now
    minutes.abandoned_by = current_user_id
    minutes.abandonment_note = request.note
    minutes.updated_at = now

    open_items = db.scalars(
        select(ActionItem)
        .join(Topic, ActionItem.topic_id == Topic.id)
        .where(
            Topic.minutes_id == minutes_id,
            ActionItem.status.in_(("Open", "Deferred")),
        )
    ).all()
    for item in open_items:
        item.status = "Abandoned"
        item.updated_at = now

    db.commit()
    loaded, expected = load_minutes_detail_entities(minutes_id, minutes.series_id, db)
    return map_minutes_detail(loaded, expected)


@router.get("/{minutes_id}/attendees", response_model=list[AttendeeResponse])
def list_attendees(
    minutes_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> list[AttendeeResponse]:
    minutes = load_minutes_with_series(minutes_id, db)
    ensure_participant(minutes.series, current_user_id)

    attendees = db.scalars(
        select(MinutesAttendee)
        .options(selectinload(MinutesAttendee.user))
        .where(MinutesAttendee.minutes_id == minutes_id)
    ).all()
    return [AttendeeResponse(userId=a.user_id, user=map_user(a.user)) for a in attendees]


@router.post("/{minutes_id}/attendees", response_model=AttendeeResponse, status_code=status.HTTP_201_CREATED)
def add_attendee(
    minutes_id: str,
    request: AddAttendeeRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> AttendeeResponse:
    minutes = db.scalars(
        select(Minutes)
        .options(
            selectinload(Minutes.series).selectinload(MeetingSeries.participants),
            selectinload(Minutes.attendees),
        )
        .where(Minutes.id == minutes_id)
    ).first()
    if minutes is None:
        raise NotFoundException("Minutes", minutes_id)

    ensure_moderator_or_invited(minutes, current_user_id)
    ensure_minutes_editable(minutes)

    participant = next((p for p in minutes.series.participants if p.user_id == request.userId), None)
    if participant is None:
        raise NotFoundException("SeriesParticipant", request.userId)
    if participant.role == "Informed":
        raise InformedAttendeeException()
    if any(a.user_id == request.userId for a in minutes.attendees):
        raise DuplicateAttendeeException(request.userId, minutes_id)

    attendee = MinutesAttendee(minutes_id=minutes_id, user_id=request.userId)
    db.add(attendee)

    # ADR-010: sync assignedInAbsentia = False for items owned by this attendee in this draft
    owned_items = db.scalars(
        select(ActionItem)
        .join(Topic, ActionItem.topic_id == Topic.id)
        .where(Topic.minutes_id == minutes_id, ActionItem.responsible_id == request.userId)
    ).all()
    now = utc_now()
    for item in owned_items:
        if item.assigned_in_absentia:
            item.assigned_in_absentia = False
            item.updated_at = now

    db.commit()

    user = db.get(User, request.userId)
    assert user is not None
    response.headers["Location"] = f"/minutes/{minutes_id}/attendees/{request.userId}"
    return AttendeeResponse(userId=attendee.user_id, user=map_user(user))


@router.delete("/{minutes_id}/attendees/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_attendee(
    minutes_id: str,
    user_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> Response:
    minutes = load_minutes_with_series(minutes_id, db)
    ensure_moderator_or_invited(minutes, current_user_id)
    ensure_minutes_editable(minutes)

    attendee = db.scalars(
        select(MinutesAttendee).where(
            MinutesAttendee.minutes_id == minutes_id,
            MinutesAttendee.user_id == user_id,
        )
    ).first()
    if attendee is None:
        raise NotFoundException("MinutesAttendee", user_id)

    db.delete(attendee)

    # ADR-010: sync assignedInAbsentia = True for items owned by this removed attendee in this draft
    owned_items = db.scalars(
        select(ActionItem)
        .join(Topic, ActionItem.topic_id == Topic.id)
        .where(Topic.minutes_id == minutes_id, ActionItem.responsible_id == user_id)
    ).all()
    now = utc_now()
    for item in owned_items:
        if not item.assigned_in_absentia:
            item.assigned_in_absentia = True
            item.updated_at = now

    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
