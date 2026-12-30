"""
Domain exception hierarchy and RFC 7807 Problem Details mapping matching
src/docket-azure/src/Docket.Api/Middleware/ExceptionHandlingMiddleware.cs.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class DocketException(Exception):
    status_code: int = 422
    error_code: str = "DOCKET_ERROR"

    def __init__(self, message: str, *, error_code: str | None = None, status_code: int | None = None) -> None:
        super().__init__(message)
        if error_code is not None:
            self.error_code = error_code
        if status_code is not None:
            self.status_code = status_code

    def to_problem(self) -> dict[str, Any]:
        return {
            "title": self.error_code,
            "status": self.status_code,
            "detail": str(self),
        }


class ArgumentMissingException(DocketException):
    status_code = 400
    error_code = "ARGUMENT_MISSING"

    def __init__(self, missing_arg: str) -> None:
        super().__init__(f"{missing_arg} must have a value.")


class NotFoundException(DocketException):
    status_code = 404
    error_code = "NOT_FOUND"

    def __init__(self, resource_type: str, resource_id: str) -> None:
        super().__init__(f"{resource_type} {resource_id} was not found.")


class ForbiddenException(DocketException):
    status_code = 403
    error_code = "FORBIDDEN"


class SystemLabelException(DocketException):
    status_code = 403
    error_code = "SYSTEM_LABEL"

    def __init__(self) -> None:
        super().__init__("System labels cannot be deleted or modified.")


class EmailExistsException(DocketException):
    status_code = 409
    error_code = "EMAIL_EXISTS"

    def __init__(self, email: str) -> None:
        super().__init__(f"A user with email '{email}' already exists.")


class DuplicateParticipantException(DocketException):
    status_code = 409
    error_code = "DUPLICATE_PARTICIPANT"

    def __init__(self, user_id: str, series_id: str) -> None:
        super().__init__(f"User {user_id} is already a participant in series {series_id}.")


class DuplicateAttendeeException(DocketException):
    status_code = 409
    error_code = "DUPLICATE_ATTENDEE"

    def __init__(self, user_id: str, minutes_id: str) -> None:
        super().__init__(f"User {user_id} is already recorded as an attendee for Minutes {minutes_id}.")


class DuplicateLabelException(DocketException):
    status_code = 409
    error_code = "DUPLICATE_LABEL"

    def __init__(self, name: str) -> None:
        super().__init__(f"A label named '{name}' already exists.")


class LabelAlreadyAppliedException(DocketException):
    status_code = 409
    error_code = "LABEL_ALREADY_APPLIED"

    def __init__(self, label_id: str, action_item_id: str) -> None:
        super().__init__(f"Label {label_id} is already applied to action item {action_item_id}.")


class SeriesArchivedException(DocketException):
    status_code = 409
    error_code = "SERIES_ARCHIVED"

    def __init__(self, series_id: str) -> None:
        super().__init__(
            f"MeetingSeries {series_id} is archived. No new Minutes can be created and no records can be edited."
        )


class MinutesFinalizedException(DocketException):
    status_code = 409
    error_code = "MINUTES_FINALIZED"

    def __init__(self, minutes_id: str) -> None:
        super().__init__(f"Minutes {minutes_id} has been finalized and cannot be modified.")


class MinutesAbandonedException(DocketException):
    status_code = 422
    error_code = "MINUTES_ABANDONED"

    def __init__(self, minutes_id: str) -> None:
        super().__init__(f"Minutes {minutes_id} has been abandoned and cannot be modified.")


class InvalidStatusTransitionException(DocketException):
    status_code = 409
    error_code = "INVALID_STATUS_TRANSITION"

    def __init__(self, from_state: str, to_state: str) -> None:
        super().__init__(f"Cannot transition from '{from_state}' to '{to_state}'.")


class SingleModeratorException(DocketException):
    status_code = 422
    error_code = "SINGLE_MODERATOR"

    def __init__(self) -> None:
        super().__init__(
            "This operation would leave the series with no moderator. Transfer the moderator role before removing."
        )


class InformedOwnerException(DocketException):
    status_code = 422
    error_code = "INFORMED_OWNER"

    def __init__(self) -> None:
        super().__init__("An Informed participant cannot own an action item.")


class InformedAttendeeException(DocketException):
    status_code = 422
    error_code = "INFORMED_ATTENDEE"

    def __init__(self) -> None:
        super().__init__("An Informed participant cannot be recorded as a meeting attendee.")


class InvalidSourceActionItemException(DocketException):
    status_code = 422
    error_code = "INVALID_SOURCE_ACTION_ITEM"


class AbandonmentNoteRequiredException(DocketException):
    status_code = 422
    error_code = "ABANDONMENT_NOTE_REQUIRED"

    def __init__(self) -> None:
        super().__init__("A non-empty note is required when abandoning Minutes. The reason must be on record.")


class NoAttendeesException(DocketException):
    status_code = 409
    error_code = "NO_ATTENDEES"

    def __init__(self, minutes_id: str) -> None:
        super().__init__(
            f"Minutes {minutes_id} cannot be finalized without at least one recorded attendee. "
            "Record who attended or abandon/cancel the meeting."
        )


class UnresolvedDraftsException(DocketException):
    status_code = 409
    error_code = "UNRESOLVED_DRAFTS_EXIST"

    def __init__(self, drafts: list[tuple[str, datetime]]) -> None:
        super().__init__("One or more draft Minutes must be finalized or abandoned before this operation.")
        self.drafts = drafts

    def to_problem(self) -> dict[str, Any]:
        return {
            "status": self.status_code,
            "title": self.error_code,
            "detail": str(self),
            "unresolvedMinutes": [
                {"id": mid, "scheduledFor": dt.isoformat()}
                for mid, dt in self.drafts
            ],
        }


class UnresolvedNonRecurringItemsException(DocketException):
    status_code = 409
    error_code = "UNRESOLVED_ITEMS"

    def __init__(self, minutes_id: str, blocking_item_ids: list[str]) -> None:
        super().__init__(
            f"Minutes {minutes_id} has {len(blocking_item_ids)} unresolved action item(s) on non-recurring topics."
        )
        self.blocking_item_ids = blocking_item_ids

    def to_problem(self) -> dict[str, Any]:
        return {
            "title": self.error_code,
            "status": self.status_code,
            "detail": str(self),
            "blockingItemIds": self.blocking_item_ids,
        }


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DocketException)
    async def _handle_docket_exception(_request: Request, exc: DocketException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.to_problem(),
            media_type="application/problem+json",
        )
