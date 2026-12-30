"""
Topics, InfoItems, ActionItems, Notes, History & Labels endpoints matching
src/docket-azure/src/Docket.Api/Endpoints/ResourceEndpoints.cs.
"""
from __future__ import annotations

from collections import deque

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from docket.api.deps import (
    ensure_minutes_editable,
    ensure_moderator,
    ensure_moderator_or_invited,
    ensure_participant,
    get_db,
    load_minutes_with_series,
    load_topic_full,
)
from docket.auth import get_current_user_id
from docket.exceptions import (
    ArgumentMissingException,
    DuplicateLabelException,
    InformedOwnerException,
    InvalidSourceActionItemException,
    InvalidStatusTransitionException,
    LabelAlreadyAppliedException,
    MinutesFinalizedException,
    NotFoundException,
    SystemLabelException,
)
from docket.mappers import (
    map_action_item,
    map_history_node,
    map_info_item,
    map_label,
    map_note,
    map_topic,
)
from docket.models import (
    ActionItem,
    ActionItemLabel,
    ActionItemNote,
    InfoItem,
    Label,
    MeetingSeries,
    Minutes,
    MinutesAttendee,
    Topic,
    TopicLabel,
    User,
    utc_now,
)
from docket.schemas import (
    ActionItemHistoryNodeResponse,
    ActionItemNoteResponse,
    ActionItemResponse,
    AppendNoteRequest,
    ApplyLabelRequest,
    CreateActionItemRequest,
    CreateInfoItemRequest,
    CreateLabelRequest,
    CreateTopicRequest,
    InfoItemResponse,
    LabelResponse,
    TopicResponse,
    UpdateActionItemRequest,
    UpdateInfoItemRequest,
    UpdateTopicRequest,
)

router = APIRouter()

_TOPIC_TYPE_MAP = {"adhoc": "Adhoc", "recurring": "Recurring"}
_LABEL_CAT_MAP = {"action": "Action", "status": "Status"}


def _parse_topic_type(raw: str | None) -> str:
    if not raw:
        return "Adhoc"
    return _TOPIC_TYPE_MAP.get(raw.strip().lower(), "Adhoc")


def _load_action_item(action_item_id: str, db: Session) -> ActionItem:
    item = db.scalars(
        select(ActionItem)
        .options(
            selectinload(ActionItem.notes).selectinload(ActionItemNote.author),
            selectinload(ActionItem.action_item_labels).selectinload(ActionItemLabel.label),
            selectinload(ActionItem.topic),
        )
        .where(ActionItem.id == action_item_id)
    ).first()
    if item is None:
        raise NotFoundException("ActionItem", action_item_id)
    return item


def _validate_source_action_item(
    source_id: str,
    current_item_id: str | None,
    series_id: str,
    db: Session,
) -> None:
    if current_item_id is not None and source_id == current_item_id:
        raise InvalidSourceActionItemException("An action item cannot reference itself as its source.")

    source = db.scalars(
        select(ActionItem)
        .options(selectinload(ActionItem.topic).selectinload(Topic.minutes))
        .where(ActionItem.id == source_id)
    ).first()
    if source is None:
        raise NotFoundException("ActionItem", source_id)

    if source.topic.minutes.series_id != series_id:
        raise InvalidSourceActionItemException("Source action item must belong to the same meeting series.")

    if current_item_id is not None:
        rows = db.execute(
            select(ActionItem.id, ActionItem.source_action_item_id)
            .join(Topic, ActionItem.topic_id == Topic.id)
            .join(Minutes, Topic.minutes_id == Minutes.id)
            .where(Minutes.series_id == series_id, ActionItem.source_action_item_id.is_not(None))
        ).all()
        links = {aid: sid for aid, sid in rows}
        visited = {current_item_id}
        cursor: str | None = source_id
        while cursor is not None:
            if cursor in visited:
                raise InvalidSourceActionItemException("Setting this source action item would create a cycle.")
            visited.add(cursor)
            cursor = links.get(cursor)


# ── TOPICS ────────────────────────────────────────────────────────

@router.get("/minutes/{minutes_id}/topics", response_model=list[TopicResponse], tags=["topics"])
def list_topics(
    minutes_id: str,
    includeOpen: bool = True,
    includeClosed: bool = True,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> list[TopicResponse]:
    minutes = load_minutes_with_series(minutes_id, db)
    ensure_participant(minutes.series, current_user_id)

    topics = db.scalars(
        select(Topic)
        .options(
            selectinload(Topic.info_items),
            selectinload(Topic.topic_labels).selectinload(TopicLabel.label),
            selectinload(Topic.action_items).selectinload(ActionItem.notes).selectinload(ActionItemNote.author),
            selectinload(Topic.action_items).selectinload(ActionItem.action_item_labels).selectinload(ActionItemLabel.label),
        )
        .where(Topic.minutes_id == minutes_id)
        .order_by(Topic.sort_order)
    ).all()

    filtered = [t for t in topics if (t.is_open and includeOpen) or (not t.is_open and includeClosed)]
    return [map_topic(t) for t in filtered]


@router.post("/minutes/{minutes_id}/topics", response_model=TopicResponse, status_code=status.HTTP_201_CREATED, tags=["topics"])
def create_topic(
    minutes_id: str,
    request: CreateTopicRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> TopicResponse:
    if not request.title or not request.title.strip():
        raise ArgumentMissingException("Topic Title")

    minutes = load_minutes_with_series(minutes_id, db)
    ensure_moderator_or_invited(minutes, current_user_id)
    ensure_minutes_editable(minutes)

    max_sort = db.scalar(select(func.max(Topic.sort_order)).where(Topic.minutes_id == minutes_id)) or 0
    topic = Topic(
        minutes_id=minutes_id,
        title=request.title.strip(),
        type=_parse_topic_type(request.type),
        sort_order=request.sortOrder if request.sortOrder is not None else max_sort + 10,
        responsible_id=request.responsibleId,
    )
    db.add(topic)
    db.commit()
    loaded = load_topic_full(topic.id, db)
    response.headers["Location"] = f"/topics/{topic.id}"
    return map_topic(loaded)


@router.get("/topics/{topic_id}", response_model=TopicResponse, tags=["topics"])
def get_topic(
    topic_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> TopicResponse:
    topic = load_topic_full(topic_id, db)
    minutes = load_minutes_with_series(topic.minutes_id, db)
    ensure_participant(minutes.series, current_user_id)
    return map_topic(topic)


@router.patch("/topics/{topic_id}", response_model=TopicResponse, tags=["topics"])
def update_topic(
    topic_id: str,
    request: UpdateTopicRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> TopicResponse:
    topic = load_topic_full(topic_id, db)
    minutes = load_minutes_with_series(topic.minutes_id, db)
    ensure_moderator_or_invited(minutes, current_user_id)
    ensure_minutes_editable(minutes)

    if request.title is not None:
        topic.title = request.title.strip()
    if request.type is not None:
        topic.type = _parse_topic_type(request.type)
    if request.responsibleId is not None:
        topic.responsible_id = request.responsibleId
    if request.sortOrder is not None:
        topic.sort_order = request.sortOrder
    if request.isOpen is not None:
        topic.is_open = request.isOpen
        if not topic.is_open:
            topic.is_skipped = False
    if request.isSkipped is not None:
        if request.isSkipped and not topic.is_open:
            raise InvalidStatusTransitionException("closed", "skipped")
        topic.is_skipped = request.isSkipped
    topic.updated_at = utc_now()

    db.commit()
    return map_topic(load_topic_full(topic_id, db))


@router.delete("/topics/{topic_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["topics"])
def delete_topic(
    topic_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> Response:
    topic = db.get(Topic, topic_id)
    if topic is None:
        raise NotFoundException("Topic", topic_id)
    minutes = load_minutes_with_series(topic.minutes_id, db)
    ensure_moderator(minutes.series, current_user_id)
    ensure_minutes_editable(minutes)

    db.delete(topic)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── INFO ITEMS ────────────────────────────────────────────────────

@router.post("/topics/{topic_id}/info-items", response_model=InfoItemResponse, status_code=status.HTTP_201_CREATED, tags=["info-items"])
def create_info_item(
    topic_id: str,
    request: CreateInfoItemRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> InfoItemResponse:
    if not request.text or not request.text.strip():
        raise ArgumentMissingException("Info Item Text")

    topic = db.get(Topic, topic_id)
    if topic is None:
        raise NotFoundException("Topic", topic_id)
    minutes = load_minutes_with_series(topic.minutes_id, db)
    ensure_moderator_or_invited(minutes, current_user_id)
    ensure_minutes_editable(minutes)

    item = InfoItem(
        topic_id=topic_id,
        text=request.text,
        pinned_date=request.pinnedDate,
        created_by=current_user_id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    response.headers["Location"] = f"/info-items/{item.id}"
    return map_info_item(item)


@router.patch("/info-items/{info_item_id}", response_model=InfoItemResponse, tags=["info-items"])
def update_info_item(
    info_item_id: str,
    request: UpdateInfoItemRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> InfoItemResponse:
    item = db.get(InfoItem, info_item_id)
    if item is None:
        raise NotFoundException("InfoItem", info_item_id)
    topic = db.get(Topic, item.topic_id)
    assert topic is not None
    minutes = load_minutes_with_series(topic.minutes_id, db)
    ensure_moderator_or_invited(minutes, current_user_id)
    ensure_minutes_editable(minutes)

    if request.text is not None:
        item.text = request.text
    if request.pinnedDate is not None:
        item.pinned_date = request.pinnedDate
    item.updated_at = utc_now()

    db.commit()
    db.refresh(item)
    return map_info_item(item)


@router.delete("/info-items/{info_item_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["info-items"])
def delete_info_item(
    info_item_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> Response:
    item = db.get(InfoItem, info_item_id)
    if item is None:
        raise NotFoundException("InfoItem", info_item_id)
    topic = db.get(Topic, item.topic_id)
    assert topic is not None
    minutes = load_minutes_with_series(topic.minutes_id, db)
    ensure_moderator_or_invited(minutes, current_user_id)
    ensure_minutes_editable(minutes)

    db.delete(item)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── ACTION ITEMS ──────────────────────────────────────────────────

@router.post("/topics/{topic_id}/action-items", response_model=ActionItemResponse, status_code=status.HTTP_201_CREATED, tags=["action-items"])
def create_action_item(
    topic_id: str,
    request: CreateActionItemRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> ActionItemResponse:
    if not request.title or not request.title.strip():
        raise ArgumentMissingException("Action Item Title")

    topic = db.get(Topic, topic_id)
    if topic is None:
        raise NotFoundException("Topic", topic_id)
    minutes = load_minutes_with_series(topic.minutes_id, db)
    ensure_moderator_or_invited(minutes, current_user_id)
    ensure_minutes_editable(minutes)

    responsible = next((p for p in minutes.series.participants if p.user_id == request.responsibleId), None)
    if responsible is None:
        raise NotFoundException("User", request.responsibleId)
    if responsible.role == "Informed":
        raise InformedOwnerException()

    if request.assignedInAbsentia is not None:
        in_absentia = request.assignedInAbsentia
    else:
        present = db.scalars(
            select(MinutesAttendee).where(
                MinutesAttendee.minutes_id == topic.minutes_id,
                MinutesAttendee.user_id == request.responsibleId,
            )
        ).first()
        in_absentia = present is None

    if request.sourceActionItemId:
        _validate_source_action_item(request.sourceActionItemId, None, minutes.series_id, db)

    item = ActionItem(
        topic_id=topic_id,
        title=request.title.strip(),
        responsible_id=request.responsibleId,
        due_date=request.dueDate,
        priority=request.priority,
        status="Open",
        is_recurring=request.isRecurring,
        assigned_in_absentia=in_absentia,
        source_action_item_id=request.sourceActionItemId,
        created_by=current_user_id,
    )
    db.add(item)
    db.commit()
    response.headers["Location"] = f"/action-items/{item.id}"
    return map_action_item(_load_action_item(item.id, db))


@router.get("/action-items/{action_item_id}", response_model=ActionItemResponse, tags=["action-items"])
def get_action_item(
    action_item_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> ActionItemResponse:
    item = _load_action_item(action_item_id, db)
    minutes = load_minutes_with_series(item.topic.minutes_id, db)
    ensure_participant(minutes.series, current_user_id)
    return map_action_item(item)


@router.patch("/action-items/{action_item_id}", response_model=ActionItemResponse, tags=["action-items"])
def update_action_item(
    action_item_id: str,
    request: UpdateActionItemRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> ActionItemResponse:
    item = _load_action_item(action_item_id, db)
    minutes = load_minutes_with_series(item.topic.minutes_id, db)
    ensure_moderator_or_invited(minutes, current_user_id)

    # ADR-009: finalized minutes lock task definitions and deferral,
    # while allowing a status-only Open -> Done transition between meetings.
    is_status_only_done = (
        request.title is None
        and request.dueDate is None
        and request.priority is None
        and request.isRecurring is None
        and request.sourceActionItemId is None
        and request.status is not None
        and request.status.strip().lower() == "done"
    )
    if minutes.status == "Finalized":
        if not is_status_only_done:
            raise MinutesFinalizedException(minutes.id)
    else:
        ensure_minutes_editable(minutes)

    if request.title is not None:
        item.title = request.title.strip()
    if request.dueDate is not None:
        item.due_date = request.dueDate
    if request.priority is not None:
        item.priority = request.priority
    if request.isRecurring is not None:
        item.is_recurring = request.isRecurring
    if request.sourceActionItemId is not None:
        _validate_source_action_item(request.sourceActionItemId, item.id, minutes.series_id, db)
        item.source_action_item_id = request.sourceActionItemId

    if request.status is not None:
        target = request.status.strip().lower()
        if target == "abandoned":
            raise InvalidStatusTransitionException(item.status, "Abandoned")
        elif target == "done":
            if item.status != "Open":
                raise InvalidStatusTransitionException(item.status, "Done")
            item.status = "Done"
        elif target == "deferred":
            if item.status != "Open":
                raise InvalidStatusTransitionException(item.status, "Deferred")
            item.status = "Deferred"
            # ADR-006 (amended 2026-12-25): deferring on Adhoc promotes parent topic to Recurring
            if item.topic.type == "Adhoc":
                item.topic.type = "Recurring"
                item.topic.is_open = True
                item.topic.updated_at = utc_now()
        elif target == "open":
            if item.status != "Deferred":
                raise InvalidStatusTransitionException(item.status, "Open")
            item.status = "Open"
        else:
            raise InvalidStatusTransitionException(item.status, request.status)

    item.updated_at = utc_now()
    db.commit()
    return map_action_item(_load_action_item(action_item_id, db))


@router.get("/action-items/{action_item_id}/history", response_model=list[ActionItemHistoryNodeResponse], tags=["action-items"])
def get_action_item_history(
    action_item_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> list[ActionItemHistoryNodeResponse]:
    item = _load_action_item(action_item_id, db)
    minutes = load_minutes_with_series(item.topic.minutes_id, db)
    ensure_participant(minutes.series, current_user_id)

    series_items = list(
        db.scalars(
            select(ActionItem)
            .join(Topic, ActionItem.topic_id == Topic.id)
            .join(Minutes, Topic.minutes_id == Minutes.id)
            .options(
                selectinload(ActionItem.notes).selectinload(ActionItemNote.author),
                selectinload(ActionItem.action_item_labels).selectinload(ActionItemLabel.label),
                selectinload(ActionItem.topic),
            )
            .where(Minutes.series_id == minutes.series_id)
        ).all()
    )
    by_id = {a.id: a for a in series_items}

    # Walk backwards to root with cycle guard
    chain: list[ActionItem] = []
    back_visited: set[str] = set()
    cur: ActionItem | None = by_id.get(item.id, item)
    while cur is not None and cur.id not in back_visited:
        back_visited.add(cur.id)
        chain.append(cur)
        cur = by_id.get(cur.source_action_item_id) if cur.source_action_item_id else None
    chain.reverse()

    root = chain[0]
    visited = {root.id}
    by_source: dict[str, list[ActionItem]] = {}
    for a in series_items:
        if a.source_action_item_id:
            by_source.setdefault(a.source_action_item_id, []).append(a)

    queue: deque[str] = deque([root.id])
    ordered: list[ActionItem] = [root]
    while queue:
        pid = queue.popleft()
        for child in by_source.get(pid, []):
            if child.id not in visited:
                visited.add(child.id)
                ordered.append(child)
                queue.append(child.id)

    minutes_ids = list({a.topic.minutes_id for a in ordered})
    minutes_rows = db.scalars(
        select(Minutes)
        .options(selectinload(Minutes.series))
        .where(Minutes.id.in_(minutes_ids))
    ).all()
    minutes_map = {m.id: m for m in minutes_rows}

    return [map_history_node(a, minutes_map[a.topic.minutes_id]) for a in ordered]


@router.post("/action-items/{action_item_id}/notes", response_model=ActionItemNoteResponse, status_code=status.HTTP_201_CREATED, tags=["action-items"])
def append_note(
    action_item_id: str,
    request: AppendNoteRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> ActionItemNoteResponse:
    if not request.text or not request.text.strip():
        raise ArgumentMissingException("Note Text")

    item = db.scalars(
        select(ActionItem)
        .options(
            selectinload(ActionItem.topic)
            .selectinload(Topic.minutes)
            .selectinload(Minutes.series)
            .selectinload(MeetingSeries.participants)
        )
        .where(ActionItem.id == action_item_id)
    ).first()
    if item is None:
        raise NotFoundException("ActionItem", action_item_id)

    ensure_moderator_or_invited(item.topic.minutes, current_user_id)

    phase = "Meeting" if item.topic.minutes.status == "Draft" else "PostMeeting"
    note = ActionItemNote(
        action_item_id=action_item_id,
        text=request.text,
        phase=phase,
        author_id=current_user_id,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    note.author = db.get(User, current_user_id)
    response.headers["Location"] = f"/action-items/{action_item_id}/notes/{note.id}"
    return map_note(note)


@router.post("/action-items/{action_item_id}/labels", status_code=status.HTTP_201_CREATED, tags=["action-items"])
def apply_label(
    action_item_id: str,
    request: ApplyLabelRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> Response:
    item = db.scalars(
        select(ActionItem)
        .options(
            selectinload(ActionItem.topic)
            .selectinload(Topic.minutes)
            .selectinload(Minutes.series)
            .selectinload(MeetingSeries.participants),
            selectinload(ActionItem.action_item_labels),
        )
        .where(ActionItem.id == action_item_id)
    ).first()
    if item is None:
        raise NotFoundException("ActionItem", action_item_id)

    ensure_moderator_or_invited(item.topic.minutes, current_user_id)
    ensure_minutes_editable(item.topic.minutes)

    if any(al.label_id == request.labelId for al in item.action_item_labels):
        raise LabelAlreadyAppliedException(request.labelId, action_item_id)

    if db.get(Label, request.labelId) is None:
        raise NotFoundException("Label", request.labelId)

    db.add(ActionItemLabel(action_item_id=action_item_id, label_id=request.labelId))
    db.commit()
    return Response(
        status_code=status.HTTP_201_CREATED,
        headers={"Location": f"/action-items/{action_item_id}/labels/{request.labelId}"},
    )


@router.delete("/action-items/{action_item_id}/labels/{label_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["action-items"])
def remove_label(
    action_item_id: str,
    label_id: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
) -> Response:
    item = db.scalars(
        select(ActionItem)
        .options(
            selectinload(ActionItem.topic)
            .selectinload(Topic.minutes)
            .selectinload(Minutes.series)
            .selectinload(MeetingSeries.participants),
            selectinload(ActionItem.action_item_labels),
        )
        .where(ActionItem.id == action_item_id)
    ).first()
    if item is None:
        raise NotFoundException("ActionItem", action_item_id)

    ensure_moderator_or_invited(item.topic.minutes, current_user_id)
    ensure_minutes_editable(item.topic.minutes)

    junction = next((al for al in item.action_item_labels if al.label_id == label_id), None)
    if junction is None:
        raise NotFoundException("ActionItemLabel", label_id)

    db.delete(junction)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── LABELS ────────────────────────────────────────────────────────

@router.get("/labels", response_model=list[LabelResponse], tags=["labels"])
@router.get("/labels/", response_model=list[LabelResponse], include_in_schema=False)
def list_labels(
    category: str | None = None,
    db: Session = Depends(get_db),
) -> list[LabelResponse]:
    stmt = select(Label)
    parsed = _LABEL_CAT_MAP.get((category or "").strip().lower())
    if parsed:
        stmt = stmt.where(Label.category == parsed)
    labels = db.scalars(stmt.order_by(Label.name)).all()
    return [map_label(l) for l in labels]


@router.post("/labels", response_model=LabelResponse, status_code=status.HTTP_201_CREATED, tags=["labels"])
@router.post("/labels/", response_model=LabelResponse, status_code=status.HTTP_201_CREATED, include_in_schema=False)
def create_label(
    request: CreateLabelRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> LabelResponse:
    if not request.name or not request.name.strip():
        raise ArgumentMissingException("Label Name")

    cat = _LABEL_CAT_MAP.get((request.category or "").strip().lower())
    if cat is None:
        raise InvalidStatusTransitionException("unknown", request.category)

    existing = db.scalars(select(Label).where(Label.name == request.name)).first()
    if existing is not None:
        raise DuplicateLabelException(request.name)

    label = Label(
        name=request.name.strip(),
        category=cat,
        color=request.color.strip() if request.color is not None else None,
        is_system=False,
    )
    db.add(label)
    db.commit()
    db.refresh(label)
    response.headers["Location"] = f"/labels/{label.id}"
    return map_label(label)


@router.delete("/labels/{label_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["labels"])
def delete_label(label_id: str, db: Session = Depends(get_db)) -> Response:
    label = db.get(Label, label_id)
    if label is None:
        raise NotFoundException("Label", label_id)
    if label.is_system:
        raise SystemLabelException()

    db.delete(label)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
