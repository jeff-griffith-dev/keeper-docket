"""
Pydantic v2 request and response schemas matching src/docket-azure DTOs (camelCase JSON).
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from pydantic import BaseModel, ConfigDict, Field


def to_utc_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat()


class CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


# ── Users ─────────────────────────────────────────────────────────

class UserResponse(CamelModel):
    id: str
    email: str
    displayName: str
    externalId: str | None = None
    createdAt: datetime
    updatedAt: datetime


class CreateUserRequest(CamelModel):
    email: str | None = None
    displayName: str = ""
    externalId: str | None = None


class UpdateUserRequest(CamelModel):
    displayName: str | None = None
    externalId: str | None = None


class OpenItemSummaryResponse(CamelModel):
    id: str
    title: str
    responsibleId: str
    dueDate: date | None = None
    priority: int
    status: str
    assignedInAbsentia: bool
    seriesId: str
    seriesName: str
    minutesId: str
    topicTitle: str
    createdAt: datetime


# ── Labels ────────────────────────────────────────────────────────

class LabelResponse(CamelModel):
    id: str
    name: str
    category: str
    color: str | None = None
    isSystem: bool
    createdAt: datetime


class CreateLabelRequest(CamelModel):
    name: str | None = None
    category: str = ""
    color: str | None = None


# ── Series & Participants ─────────────────────────────────────────

class SeriesResponse(CamelModel):
    id: str
    name: str
    project: str | None = None
    status: str
    externalCalendarId: str | None = None
    createdBy: str
    createdAt: datetime
    updatedAt: datetime


class CreateSeriesRequest(CamelModel):
    name: str | None = None
    project: str | None = None
    externalCalendarId: str | None = None


class UpdateSeriesRequest(CamelModel):
    name: str | None = None
    project: str | None = None
    externalCalendarId: str | None = None


class ParticipantResponse(CamelModel):
    id: str
    seriesId: str
    userId: str
    user: UserResponse
    role: str
    addedAt: datetime


class AddParticipantRequest(CamelModel):
    userId: str
    role: str


class UpdateParticipantRoleRequest(CamelModel):
    role: str


# ── Notes, InfoItems, ActionItems, Topics ─────────────────────────

class InfoItemResponse(CamelModel):
    id: str
    topicId: str
    text: str
    pinnedDate: date | None = None
    createdBy: str
    createdAt: datetime
    updatedAt: datetime


class CreateInfoItemRequest(CamelModel):
    text: str | None = None
    pinnedDate: date | None = None


class UpdateInfoItemRequest(CamelModel):
    text: str | None = None
    pinnedDate: date | None = None


class ActionItemNoteResponse(CamelModel):
    id: str
    actionItemId: str
    text: str
    phase: str
    authorId: str
    author: UserResponse | None = None
    createdAt: datetime


class AppendNoteRequest(CamelModel):
    text: str | None = None


class ApplyLabelRequest(CamelModel):
    labelId: str


class ActionItemResponse(CamelModel):
    id: str
    topicId: str
    sourceActionItemId: str | None = None
    title: str
    responsibleId: str
    dueDate: date | None = None
    priority: int
    status: str
    isRecurring: bool
    assignedInAbsentia: bool
    labels: list[LabelResponse] = Field(default_factory=list)
    notes: list[ActionItemNoteResponse] = Field(default_factory=list)
    createdBy: str
    createdAt: datetime
    updatedAt: datetime


class CreateActionItemRequest(CamelModel):
    title: str | None = None
    responsibleId: str
    dueDate: date | None = None
    priority: int = 3
    isRecurring: bool = False
    assignedInAbsentia: bool | None = None
    sourceActionItemId: str | None = None


class UpdateActionItemRequest(CamelModel):
    title: str | None = None
    dueDate: date | None = None
    priority: int | None = None
    status: str | None = None
    isRecurring: bool | None = None
    sourceActionItemId: str | None = None


class ActionItemHistoryNodeResponse(CamelModel):
    id: str
    topicId: str
    topicTitle: str
    minutesId: str
    minutesScheduledFor: datetime
    minutesStatus: str
    seriesId: str
    seriesName: str
    sourceActionItemId: str | None = None
    title: str
    responsibleId: str
    dueDate: date | None = None
    priority: int
    status: str
    isRecurring: bool
    assignedInAbsentia: bool
    labels: list[LabelResponse] = Field(default_factory=list)
    notes: list[ActionItemNoteResponse] = Field(default_factory=list)
    createdBy: str
    createdAt: datetime
    updatedAt: datetime


class TopicResponse(CamelModel):
    id: str
    minutesId: str
    sourceTopicId: str | None = None
    title: str
    type: str
    isOpen: bool
    isSkipped: bool
    sortOrder: int
    responsibleId: str | None = None
    labels: list[LabelResponse] = Field(default_factory=list)
    infoItems: list[InfoItemResponse] = Field(default_factory=list)
    actionItems: list[ActionItemResponse] = Field(default_factory=list)
    createdAt: datetime
    updatedAt: datetime


class CreateTopicRequest(CamelModel):
    title: str | None = None
    type: str | None = None
    responsibleId: str | None = None
    sortOrder: int | None = None


class UpdateTopicRequest(CamelModel):
    title: str | None = None
    type: str | None = None
    isOpen: bool | None = None
    isSkipped: bool | None = None
    responsibleId: str | None = None
    sortOrder: int | None = None


# ── Minutes & Attendees ───────────────────────────────────────────

class AttendeeResponse(CamelModel):
    userId: str
    user: UserResponse


class AddAttendeeRequest(CamelModel):
    userId: str


class MinutesSummaryResponse(CamelModel):
    id: str
    seriesId: str
    previousMinutesId: str | None = None
    scheduledFor: datetime
    status: str
    version: int
    finalizedAt: datetime | None = None
    openTopicCount: int
    openActionItemCount: int
    createdAt: datetime


class MinutesDetailResponse(CamelModel):
    id: str
    seriesId: str
    previousMinutesId: str | None = None
    scheduledFor: datetime
    status: str
    version: int
    finalizedAt: datetime | None = None
    finalizedBy: str | None = None
    abandonedAt: datetime | None = None
    abandonedBy: str | None = None
    abandonmentNote: str | None = None
    globalNote: str | None = None
    globalNotePinned: bool
    topics: list[TopicResponse] = Field(default_factory=list)
    attendees: list[AttendeeResponse] = Field(default_factory=list)
    absentParticipants: list[UserResponse] = Field(default_factory=list)
    createdAt: datetime
    updatedAt: datetime


class CreateMinutesRequest(CamelModel):
    seriesId: str = ""
    scheduledFor: datetime
    globalNote: str | None = None


class UpdateMinutesRequest(CamelModel):
    scheduledFor: datetime | None = None
    globalNote: str | None = None
    globalNotePinned: bool | None = None


class FinalizeMinutesRequest(CamelModel):
    notifyResponsibles: bool = False
    notifyAll: bool = False


class AbandonMinutesRequest(CamelModel):
    note: str = ""
