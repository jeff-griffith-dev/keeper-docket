"""MeetingSeries & Participants endpoints matching src/docket-azure/src/Docket.Api/Endpoints/SeriesEndpoints.cs."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from docket.api.deps import ensure_moderator, ensure_no_unresolved_drafts, ensure_participant, get_db
from docket.auth import get_current_user_id
from docket.exceptions import (
    ArgumentMissingException,
    DuplicateParticipantException,
    InvalidStatusTransitionException,
    NotFoundException,
    SeriesArchivedException,
    SingleModeratorException,
)
from docket.mappers import map_minutes_summary, map_participant, map_series
from docket.models import ActionItem, MeetingSeries, Minutes, SeriesParticipant, Topic, User, utc_now
from docket.schemas import (
    AddParticipantRequest,
    CreateSeriesRequest,
    MinutesSummaryResponse,
    ParticipantResponse,
    SeriesResponse,
    UpdateParticipantRoleRequest,
    UpdateSeriesRequest,
)

router = APIRouter(prefix="/series", tags=["series"])

_ROLE_MAP = {"moderator": "Moderator", "invited": "Invited", "informed": "Informed"}
_SERIES_STATUS_MAP = {"active": "Active", "archived": "Archived"}
_MINUTES_STATUS_MAP = {"draft": "Draft", "finalized": "Finalized", "abandoned": "Abandoned"}


def _build_chain(all_minutes: list[Minutes]) -> list[Minutes]:
    if not all_minutes:
        return []
    by_id = {m.id: m for m in all_minutes}
    has_successor = {m.previous_minutes_id for m in all_minutes if m.previous_minutes_id}
    tails = [m for m in all_minutes if m.id not in has_successor]

    chain: list[Minutes] = []
    seen: set[str] = set()
    for tail in tails:
        segment: list[Minutes] = []
        current: Minutes | None = tail
        while current is not None and current.id not in seen:
            seen.add(current.id)
            segment.append(current)
            current = by_id.get(current.previous_minutes_id) if current.previous_minutes_id else None
        segment.reverse()
        chain.extend(segment)
    return chain


@router.get("", response_model=list[SeriesResponse])
@router.get("/", response_model=list[SeriesResponse], include_in_schema=False)
def list_series(
    status_param: str | None = None,
    project: str | None = None,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> list[SeriesResponse]:
    # FastAPI query alias handled in wrapper below; also support ?status= directly
    return _list_series_impl(status_param, project, db, current_user_id)


def _list_series_impl(
    status_filter: str | None,
    project: str | None,
    db: Session,
    current_user_id: str,
) -> list[SeriesResponse]:
    stmt = (
        select(MeetingSeries)
        .join(SeriesParticipant, SeriesParticipant.series_id == MeetingSeries.id)
        .where(SeriesParticipant.user_id == current_user_id)
    )
    parsed_status = _SERIES_STATUS_MAP.get((status_filter or "").strip().lower())
    stmt = stmt.where(MeetingSeries.status == (parsed_status or "Active"))

    if project and project.strip():
        stmt = stmt.where(MeetingSeries.project == project.strip())

    rows = db.scalars(stmt.order_by(MeetingSeries.name)).all()
    return [map_series(s) for s in rows]


# Re-register GET /series with exact query parameter name `status`
router.routes = [r for r in router.routes if getattr(r, "path", None) not in ("/series", "/series/")]


@router.get("", response_model=list[SeriesResponse])
@router.get("/", response_model=list[SeriesResponse], include_in_schema=False)
def list_series_route(
    status: str | None = None,
    project: str | None = None,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> list[SeriesResponse]:
    return _list_series_impl(status, project, db, current_user_id)


@router.post("", response_model=SeriesResponse, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=SeriesResponse, status_code=status.HTTP_201_CREATED, include_in_schema=False)
def create_series(
    request: CreateSeriesRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> SeriesResponse:
    if not request.name or not request.name.strip():
        raise ArgumentMissingException("Series Name")

    series = MeetingSeries(
        name=request.name.strip(),
        project=request.project.strip() if request.project is not None else None,
        external_calendar_id=request.externalCalendarId.strip() if request.externalCalendarId is not None else None,
        created_by=current_user_id,
    )
    db.add(series)
    db.flush()

    db.add(SeriesParticipant(
        series_id=series.id,
        user_id=current_user_id,
        role="Moderator",
        added_at=utc_now(),
    ))
    db.commit()
    db.refresh(series)
    response.headers["Location"] = f"/series/{series.id}"
    return map_series(series)


@router.get("/{series_id}", response_model=SeriesResponse)
def get_series(
    series_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> SeriesResponse:
    series = db.scalars(
        select(MeetingSeries)
        .options(selectinload(MeetingSeries.participants))
        .where(MeetingSeries.id == series_id)
    ).first()
    if series is None:
        raise NotFoundException("MeetingSeries", series_id)
    ensure_participant(series, current_user_id)
    return map_series(series)


@router.patch("/{series_id}", response_model=SeriesResponse)
def update_series(
    series_id: str,
    request: UpdateSeriesRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> SeriesResponse:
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

    if request.name is not None:
        series.name = request.name.strip()
    if request.project is not None:
        series.project = request.project.strip()
    if request.externalCalendarId is not None:
        series.external_calendar_id = request.externalCalendarId.strip()
    series.updated_at = utc_now()

    db.commit()
    db.refresh(series)
    return map_series(series)


@router.post("/{series_id}/archive", response_model=SeriesResponse)
def archive_series(
    series_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> SeriesResponse:
    series = db.scalars(
        select(MeetingSeries)
        .options(selectinload(MeetingSeries.participants))
        .where(MeetingSeries.id == series_id)
    ).first()
    if series is None:
        raise NotFoundException("MeetingSeries", series_id)

    ensure_moderator(series, current_user_id)
    if series.status == "Archived":
        raise InvalidStatusTransitionException("Archived", "Archived")

    ensure_no_unresolved_drafts(series_id, db)

    series.status = "Archived"
    series.updated_at = utc_now()

    open_items = db.scalars(
        select(ActionItem)
        .join(Topic, ActionItem.topic_id == Topic.id)
        .join(Minutes, Topic.minutes_id == Minutes.id)
        .where(
            Minutes.series_id == series_id,
            ActionItem.status.in_(("Open", "Deferred")),
        )
    ).all()
    now = utc_now()
    for item in open_items:
        item.status = "Abandoned"
        item.updated_at = now

    db.commit()
    db.refresh(series)
    return map_series(series)


@router.get("/{series_id}/participants", response_model=list[ParticipantResponse])
def list_participants(
    series_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> list[ParticipantResponse]:
    series = db.scalars(
        select(MeetingSeries)
        .options(selectinload(MeetingSeries.participants).selectinload(SeriesParticipant.user))
        .where(MeetingSeries.id == series_id)
    ).first()
    if series is None:
        raise NotFoundException("MeetingSeries", series_id)
    ensure_participant(series, current_user_id)
    return [map_participant(p) for p in series.participants]


@router.post("/{series_id}/participants", response_model=ParticipantResponse, status_code=status.HTTP_201_CREATED)
def add_participant(
    series_id: str,
    request: AddParticipantRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> ParticipantResponse:
    series = db.scalars(
        select(MeetingSeries)
        .options(selectinload(MeetingSeries.participants).selectinload(SeriesParticipant.user))
        .where(MeetingSeries.id == series_id)
    ).first()
    if series is None:
        raise NotFoundException("MeetingSeries", series_id)

    ensure_moderator(series, current_user_id)

    role = _ROLE_MAP.get((request.role or "").strip().lower())
    if role is None:
        raise InvalidStatusTransitionException("unknown", request.role)
    if role == "Moderator":
        raise SingleModeratorException()

    user = db.get(User, request.userId)
    if user is None:
        raise NotFoundException("User", request.userId)

    if any(p.user_id == request.userId for p in series.participants):
        raise DuplicateParticipantException(request.userId, series_id)

    participant = SeriesParticipant(
        series_id=series_id,
        user_id=request.userId,
        role=role,
        added_at=utc_now(),
    )
    db.add(participant)
    db.commit()
    db.refresh(participant)
    participant.user = user
    response.headers["Location"] = f"/series/{series_id}/participants/{request.userId}"
    return map_participant(participant)


@router.patch("/{series_id}/participants/{user_id}", response_model=ParticipantResponse)
def update_participant_role(
    series_id: str,
    user_id: str,
    request: UpdateParticipantRoleRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> ParticipantResponse:
    series = db.scalars(
        select(MeetingSeries)
        .options(selectinload(MeetingSeries.participants).selectinload(SeriesParticipant.user))
        .where(MeetingSeries.id == series_id)
    ).first()
    if series is None:
        raise NotFoundException("MeetingSeries", series_id)

    ensure_moderator(series, current_user_id)

    new_role = _ROLE_MAP.get((request.role or "").strip().lower())
    if new_role is None:
        raise InvalidStatusTransitionException("unknown", request.role)

    target = next((p for p in series.participants if p.user_id == user_id), None)
    if target is None:
        raise NotFoundException("SeriesParticipant", user_id)

    if target.role == new_role:
        return map_participant(target)

    if new_role == "Moderator":
        current_mod = next(p for p in series.participants if p.role == "Moderator")
        current_mod.role = "Invited"
        target.role = "Moderator"
    else:
        if target.role == "Moderator":
            raise SingleModeratorException()
        target.role = new_role

    db.commit()
    return map_participant(target)


@router.delete("/{series_id}/participants/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_participant(
    series_id: str,
    user_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> Response:
    series = db.scalars(
        select(MeetingSeries)
        .options(selectinload(MeetingSeries.participants))
        .where(MeetingSeries.id == series_id)
    ).first()
    if series is None:
        raise NotFoundException("MeetingSeries", series_id)

    ensure_moderator(series, current_user_id)
    target = next((p for p in series.participants if p.user_id == user_id), None)
    if target is None:
        raise NotFoundException("SeriesParticipant", user_id)
    if target.role == "Moderator":
        raise SingleModeratorException()

    db.delete(target)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{series_id}/minutes", response_model=list[MinutesSummaryResponse])
def list_minutes_for_series(
    series_id: str,
    status: str | None = None,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> list[MinutesSummaryResponse]:
    series = db.scalars(
        select(MeetingSeries)
        .options(selectinload(MeetingSeries.participants))
        .where(MeetingSeries.id == series_id)
    ).first()
    if series is None:
        raise NotFoundException("MeetingSeries", series_id)
    ensure_participant(series, current_user_id)

    all_minutes = list(
        db.scalars(
            select(Minutes)
            .options(selectinload(Minutes.topics).selectinload(Topic.action_items))
            .where(Minutes.series_id == series_id)
        ).all()
    )
    chain = _build_chain(all_minutes)
    parsed = _MINUTES_STATUS_MAP.get((status or "").strip().lower())
    if parsed:
        chain = [m for m in chain if m.status == parsed]
    return [map_minutes_summary(m) for m in chain]
