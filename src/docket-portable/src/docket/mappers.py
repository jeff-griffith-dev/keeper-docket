"""ORM -> Pydantic DTO mappers ensuring consistent UTC timestamps and camelCase output."""
from __future__ import annotations

from datetime import datetime, timezone

from docket.models import (
    ActionItem,
    ActionItemNote,
    InfoItem,
    Label,
    MeetingSeries,
    Minutes,
    SeriesParticipant,
    Topic,
    User,
)
from docket.schemas import (
    ActionItemHistoryNodeResponse,
    ActionItemNoteResponse,
    ActionItemResponse,
    AttendeeResponse,
    InfoItemResponse,
    LabelResponse,
    MinutesDetailResponse,
    MinutesSummaryResponse,
    OpenItemSummaryResponse,
    ParticipantResponse,
    SeriesResponse,
    TopicResponse,
    UserResponse,
)


def as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def as_utc_opt(dt: datetime | None) -> datetime | None:
    return None if dt is None else as_utc(dt)


def map_user(u: User) -> UserResponse:
    return UserResponse(
        id=u.id,
        email=u.email,
        displayName=u.display_name,
        externalId=u.external_id,
        createdAt=as_utc(u.created_at),
        updatedAt=as_utc(u.updated_at),
    )


def map_label(l: Label) -> LabelResponse:
    return LabelResponse(
        id=l.id,
        name=l.name,
        category=l.category,
        color=l.color,
        isSystem=l.is_system,
        createdAt=as_utc(l.created_at),
    )


def map_series(s: MeetingSeries) -> SeriesResponse:
    return SeriesResponse(
        id=s.id,
        name=s.name,
        project=s.project,
        status=s.status,
        externalCalendarId=s.external_calendar_id,
        createdBy=s.created_by,
        createdAt=as_utc(s.created_at),
        updatedAt=as_utc(s.updated_at),
    )


def map_participant(p: SeriesParticipant) -> ParticipantResponse:
    return ParticipantResponse(
        id=p.id,
        seriesId=p.series_id,
        userId=p.user_id,
        user=map_user(p.user),
        role=p.role,
        addedAt=as_utc(p.added_at),
    )


def map_info_item(i: InfoItem) -> InfoItemResponse:
    return InfoItemResponse(
        id=i.id,
        topicId=i.topic_id,
        text=i.text,
        pinnedDate=i.pinned_date,
        createdBy=i.created_by,
        createdAt=as_utc(i.created_at),
        updatedAt=as_utc(i.updated_at),
    )


def map_note(n: ActionItemNote) -> ActionItemNoteResponse:
    return ActionItemNoteResponse(
        id=n.id,
        actionItemId=n.action_item_id,
        text=n.text,
        phase=n.phase,
        authorId=n.author_id,
        author=map_user(n.author) if n.author is not None else None,
        createdAt=as_utc(n.created_at),
    )


def map_action_item(a: ActionItem) -> ActionItemResponse:
    notes_sorted = sorted(a.notes, key=lambda n: as_utc(n.created_at))
    return ActionItemResponse(
        id=a.id,
        topicId=a.topic_id,
        sourceActionItemId=a.source_action_item_id,
        title=a.title,
        responsibleId=a.responsible_id,
        dueDate=a.due_date,
        priority=a.priority,
        status=a.status,
        isRecurring=a.is_recurring,
        assignedInAbsentia=a.assigned_in_absentia,
        labels=[map_label(al.label) for al in a.action_item_labels if al.label is not None],
        notes=[map_note(n) for n in notes_sorted],
        createdBy=a.created_by,
        createdAt=as_utc(a.created_at),
        updatedAt=as_utc(a.updated_at),
    )


def map_history_node(a: ActionItem, minutes: Minutes) -> ActionItemHistoryNodeResponse:
    notes_sorted = sorted(a.notes, key=lambda n: as_utc(n.created_at))
    return ActionItemHistoryNodeResponse(
        id=a.id,
        topicId=a.topic_id,
        topicTitle=a.topic.title,
        minutesId=minutes.id,
        minutesScheduledFor=as_utc(minutes.scheduled_for),
        minutesStatus=minutes.status,
        seriesId=minutes.series_id,
        seriesName=minutes.series.name,
        sourceActionItemId=a.source_action_item_id,
        title=a.title,
        responsibleId=a.responsible_id,
        dueDate=a.due_date,
        priority=a.priority,
        status=a.status,
        isRecurring=a.is_recurring,
        assignedInAbsentia=a.assigned_in_absentia,
        labels=[map_label(al.label) for al in a.action_item_labels if al.label is not None],
        notes=[map_note(n) for n in notes_sorted],
        createdBy=a.created_by,
        createdAt=as_utc(a.created_at),
        updatedAt=as_utc(a.updated_at),
    )


def map_topic(t: Topic) -> TopicResponse:
    infos = sorted(t.info_items, key=lambda i: as_utc(i.created_at))
    items = sorted(t.action_items, key=lambda a: as_utc(a.created_at))
    return TopicResponse(
        id=t.id,
        minutesId=t.minutes_id,
        sourceTopicId=t.source_topic_id,
        title=t.title,
        type=t.type,
        isOpen=t.is_open,
        isSkipped=t.is_skipped,
        sortOrder=t.sort_order,
        responsibleId=t.responsible_id,
        labels=[map_label(tl.label) for tl in t.topic_labels if tl.label is not None],
        infoItems=[map_info_item(i) for i in infos],
        actionItems=[map_action_item(a) for a in items],
        createdAt=as_utc(t.created_at),
        updatedAt=as_utc(t.updated_at),
    )


def map_minutes_summary(m: Minutes) -> MinutesSummaryResponse:
    open_topics = sum(1 for t in m.topics if t.is_open)
    open_items = sum(
        1 for t in m.topics for a in t.action_items if a.status == "Open"
    )
    return MinutesSummaryResponse(
        id=m.id,
        seriesId=m.series_id,
        previousMinutesId=m.previous_minutes_id,
        scheduledFor=as_utc(m.scheduled_for),
        status=m.status,
        version=m.version,
        finalizedAt=as_utc_opt(m.finalized_at),
        openTopicCount=open_topics,
        openActionItemCount=open_items,
        createdAt=as_utc(m.created_at),
    )


def map_minutes_detail(m: Minutes, expected_participants: list[SeriesParticipant]) -> MinutesDetailResponse:
    attendee_ids = {a.user_id for a in m.attendees}
    absent = [map_user(p.user) for p in expected_participants if p.user_id not in attendee_ids]
    topics_sorted = sorted(m.topics, key=lambda t: t.sort_order)
    return MinutesDetailResponse(
        id=m.id,
        seriesId=m.series_id,
        previousMinutesId=m.previous_minutes_id,
        scheduledFor=as_utc(m.scheduled_for),
        status=m.status,
        version=m.version,
        finalizedAt=as_utc_opt(m.finalized_at),
        finalizedBy=m.finalized_by,
        abandonedAt=as_utc_opt(m.abandoned_at),
        abandonedBy=m.abandoned_by,
        abandonmentNote=m.abandonment_note,
        globalNote=m.global_note,
        globalNotePinned=m.global_note_pinned,
        topics=[map_topic(t) for t in topics_sorted],
        attendees=[AttendeeResponse(userId=a.user_id, user=map_user(a.user)) for a in m.attendees],
        absentParticipants=absent,
        createdAt=as_utc(m.created_at),
        updatedAt=as_utc(m.updated_at),
    )


def map_open_item_summary(a: ActionItem) -> OpenItemSummaryResponse:
    minutes = a.topic.minutes
    series = minutes.series
    return OpenItemSummaryResponse(
        id=a.id,
        title=a.title,
        responsibleId=a.responsible_id,
        dueDate=a.due_date,
        priority=a.priority,
        status=a.status,
        assignedInAbsentia=a.assigned_in_absentia,
        seriesId=minutes.series_id,
        seriesName=series.name,
        minutesId=a.topic.minutes_id,
        topicTitle=a.topic.title,
        createdAt=as_utc(a.created_at),
    )
