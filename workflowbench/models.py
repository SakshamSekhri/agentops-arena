"""Validated inputs and documented response shapes for ticket operations."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

TicketStatus = Literal["open", "pending", "resolved"]
TicketPriority = Literal["low", "medium", "high", "urgent"]
TicketCategory = Literal["billing", "account", "orders", "technical", "general"]
PositiveId = Annotated[int, Field(gt=0, strict=True)]


class TicketSearch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    category: TicketCategory | None = None
    customer_id: int | None = Field(default=None, gt=0)
    assigned_employee_id: int | None = Field(default=None, gt=0)
    unassigned: bool = False
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def reject_conflicting_assignment_filters(self) -> Self:
        if self.unassigned and self.assigned_employee_id is not None:
            raise ValueError("Use either unassigned or assigned_employee_id, not both.")
        return self


class TicketUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    assigned_employee_id: PositiveId | None = None

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field in ("status", "priority"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")
        return self


class NoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: PositiveId
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
    is_internal: bool = Field(default=True, strict=True)


class CustomerRead(BaseModel):
    id: int
    name: str
    email: str
    company: str


class EmployeeRead(BaseModel):
    id: int
    name: str
    email: str
    team: str


class NoteRead(BaseModel):
    id: int
    ticket_id: int
    employee_id: int
    employee_name: str
    body: str
    is_internal: bool
    created_at: datetime


class TicketSummary(BaseModel):
    id: int
    customer_id: int
    customer_name: str
    assigned_employee_id: int | None
    assigned_employee_name: str | None
    subject: str
    category: TicketCategory
    status: TicketStatus
    priority: TicketPriority
    created_at: datetime
    updated_at: datetime


class TicketDetail(TicketSummary):
    description: str
    notes: list[NoteRead]


class TicketPage(BaseModel):
    items: list[TicketSummary]
    total: int
    limit: int
    offset: int


class HealthRead(BaseModel):
    status: Literal["ok"]
    database: Literal["ready"]
