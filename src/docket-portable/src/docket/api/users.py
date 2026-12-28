"""User endpoints matching src/docket-azure/src/Docket.Api/Endpoints/UserEndpoints.cs."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from docket.api.deps import get_db
from docket.auth import get_current_user_id
from docket.exceptions import ArgumentMissingException, EmailExistsException, ForbiddenException, NotFoundException
from docket.mappers import map_open_item_summary, map_user
from docket.models import ActionItem, MeetingSeries, Minutes, Topic, User, utc_now
from docket.schemas import CreateUserRequest, OpenItemSummaryResponse, UpdateUserRequest, UserResponse

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserResponse])
@router.get("/", response_model=list[UserResponse], include_in_schema=False)
def list_users(
    email: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
) -> list[UserResponse]:
    stmt = select(User)
    if email and email.strip():
        stmt = stmt.where(User.email == email.strip().lower())
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.display_name).like(term),
                func.lower(User.email).like(term),
            )
        )
    users = db.scalars(stmt.order_by(User.display_name)).all()
    return [map_user(u) for u in users]


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=UserResponse, status_code=status.HTTP_201_CREATED, include_in_schema=False)
def create_user(
    request: CreateUserRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> UserResponse:
    if not request.email or not request.email.strip():
        raise ArgumentMissingException("User Email")

    email_norm = request.email.strip().lower()
    existing = db.scalars(select(User).where(User.email == email_norm)).first()
    if existing is not None:
        raise EmailExistsException(email_norm)

    user = User(
        email=email_norm,
        display_name=request.displayName.strip(),
        external_id=request.externalId.strip() if request.externalId is not None else None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    response.headers["Location"] = f"/users/{user.id}"
    return map_user(user)


@router.get("/{user_id}", response_model=UserResponse)
def get_user(user_id: str, db: Session = Depends(get_db)) -> UserResponse:
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundException("User", user_id)
    return map_user(user)


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: str,
    request: UpdateUserRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> UserResponse:
    if user_id != current_user_id:
        raise ForbiddenException("You may only update your own user record.")

    user = db.get(User, user_id)
    if user is None:
        raise NotFoundException("User", user_id)

    if request.displayName is not None:
        user.display_name = request.displayName.strip()
    if request.externalId is not None:
        user.external_id = request.externalId.strip()
    user.updated_at = utc_now()

    db.commit()
    db.refresh(user)
    return map_user(user)


@router.get("/{user_id}/open-items", response_model=list[OpenItemSummaryResponse])
def get_open_items(
    user_id: str,
    seriesId: str | None = None,
    project: str | None = None,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> list[OpenItemSummaryResponse]:
    if user_id != current_user_id:
        raise ForbiddenException("You may only view your own open items.")

    stmt = (
        select(ActionItem)
        .join(Topic, ActionItem.topic_id == Topic.id)
        .join(Minutes, Topic.minutes_id == Minutes.id)
        .join(MeetingSeries, Minutes.series_id == MeetingSeries.id)
        .options(
            selectinload(ActionItem.topic)
            .selectinload(Topic.minutes)
            .selectinload(Minutes.series)
        )
        .where(ActionItem.responsible_id == user_id, ActionItem.status == "Open")
    )
    if seriesId and seriesId.strip():
        stmt = stmt.where(Minutes.series_id == seriesId.strip())
    if project and project.strip():
        stmt = stmt.where(MeetingSeries.project == project.strip())

    items = list(db.scalars(stmt).all())
    # Order: dueDate NULLS LAST, dueDate ASC, priority ASC
    items.sort(key=lambda a: (a.due_date is None, str(a.due_date or ""), a.priority))
    return [map_open_item_summary(a) for a in items]
