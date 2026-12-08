"""Validated, logged tools shared by scripted and model-driven agents."""

import sqlite3
import time
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from workflowbench.models import (
    NoteCreate, NoteRead, PositiveId, TicketDetail, TicketPage,
    TicketPriority, TicketSearch, TicketStatus, TicketUpdate,
)
from workflowbench.tickets import InvalidOperation, RecordNotFound, TicketService, utc_timestamp


class StepLimit(Exception):
    """The runner's tool-call budget has been exhausted."""


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TicketArgs(EmptyArgs):
    ticket_id: PositiveId


class UpdateArgs(TicketArgs):
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    assigned_employee_id: PositiveId | None = None
    unassign: bool = False

    def patch(self) -> TicketUpdate:
        changes = {field: getattr(self, field) for field in ("status", "priority")
                   if getattr(self, field) is not None}
        if self.assigned_employee_id is not None:
            changes["assigned_employee_id"] = self.assigned_employee_id
        elif self.unassign:
            changes["assigned_employee_id"] = None
        return TicketUpdate(**changes)

    @model_validator(mode="after")
    def validate_update(self):
        if self.unassign and self.assigned_employee_id is not None:
            raise ValueError("Cannot assign and unassign in the same call.")
        self.patch()
        return self


class AddNoteArgs(NoteCreate):
    ticket_id: PositiveId


class PriorityArgs(TicketArgs):
    priority: TicketPriority


class StatusArgs(TicketArgs):
    status: TicketStatus


class AssignArgs(TicketArgs):
    employee_id: PositiveId


class ActionRecord(BaseModel):
    step: int
    tool: str
    arguments: dict[str, Any]
    timestamp: str
    duration_ms: float
    success: bool
    result: Any = None
    error: str | None = None


TOOL_MODELS = {
    "search_tickets": TicketSearch,
    "get_ticket": TicketArgs,
    "list_employees": EmptyArgs,
    "list_customers": EmptyArgs,
    "update_ticket": UpdateArgs,
    "add_note": AddNoteArgs,
    "set_priority": PriorityArgs,
    "set_status": StatusArgs,
    "assign_ticket": AssignArgs,
}


class ToolExecutor:
    def __init__(self, service: TicketService, max_steps: int = 20,
                 on_action: Callable[[ActionRecord], None] | None = None):
        self.service = service
        self.max_steps = max_steps
        self.actions: list[ActionRecord] = []
        self.exhausted = False
        self.on_action = on_action

    def call(self, name: str, arguments: dict) -> dict:
        if len(self.actions) >= self.max_steps:
            self.exhausted = True
            raise StepLimit(f"Tool-call limit reached ({self.max_steps}).")
        started = time.perf_counter()
        timestamp = utc_timestamp()
        result = None
        error = None
        try:
            if name not in TOOL_MODELS:
                raise InvalidOperation(f"Unknown tool: {name}")
            validated = TOOL_MODELS[name].model_validate(arguments)
            if name == "search_tickets":
                result = TicketPage.model_validate(self.service.search(validated)).model_dump(mode="json")
            elif name == "get_ticket":
                result = TicketDetail.model_validate(self.service.get(validated.ticket_id)).model_dump(mode="json")
            elif name == "list_employees":
                result = self.service.employees()
            elif name == "list_customers":
                result = self.service.customers()
            elif name == "update_ticket":
                result = TicketDetail.model_validate(
                    self.service.update(validated.ticket_id, validated.patch())
                ).model_dump(mode="json")
            elif name in ("set_priority", "set_status", "assign_ticket"):
                changes = ({"priority": validated.priority} if name == "set_priority" else
                           {"status": validated.status} if name == "set_status" else
                           {"assigned_employee_id": validated.employee_id})
                result = TicketDetail.model_validate(
                    self.service.update(validated.ticket_id, TicketUpdate(**changes))
                ).model_dump(mode="json")
            else:
                note = NoteCreate(**validated.model_dump(exclude={"ticket_id"}))
                result = NoteRead.model_validate(
                    self.service.add_note(validated.ticket_id, note)
                ).model_dump(mode="json")
        except ValidationError as exception:
            error = "; ".join(detail["msg"] for detail in exception.errors(include_url=False))
        except RecordNotFound as exception:
            error = (f"{exception} Use search_tickets with a short customer name or complaint keyword, "
                     "then retry with an ID from the returned records. Do not guess another ID.")
        except (InvalidOperation, sqlite3.Error, ValueError) as exception:
            error = str(exception)
        self.actions.append(ActionRecord(
            step=len(self.actions) + 1, tool=name, arguments=arguments,
            timestamp=timestamp, duration_ms=round((time.perf_counter() - started) * 1000, 2),
            success=error is None, result=result, error=error,
        ))
        if self.on_action is not None:
            self.on_action(self.actions[-1])
        return {"ok": error is None, "result": result} if error is None else {"ok": False, "error": error}

    def require(self, name: str, **arguments):
        """Use the same tools in a script, stopping if an operation fails."""
        response = self.call(name, arguments)
        if not response["ok"]:
            raise InvalidOperation(response["error"])
        return response["result"]
