"""Versioned task definitions and validation against the starting dataset."""

from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_serializer, model_validator

from workflowbench.models import NoteCreate, PositiveId, TicketUpdate
from workflowbench.seed import Dataset, SEED_VERSION, build_dataset

CATALOG_PATH = Path(__file__).with_name("task_catalog.json")
NonblankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ExpectedTicket(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ticket_id: PositiveId
    changes: TicketUpdate

    @field_serializer("changes")
    def serialize_changes(self, changes: TicketUpdate) -> dict:
        return changes.model_dump(exclude_unset=True)


class RequiredNote(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ticket_id: PositiveId
    note: NoteCreate


class TaskDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]*$")]
    title: NonblankText
    difficulty: Literal["easy", "medium"]
    instructions: NonblankText
    expected_tickets: tuple[ExpectedTicket, ...] = Field(min_length=1)
    required_notes: tuple[RequiredNote, ...] = ()
    preserve_other_records: Literal[True] = True


def validate_task_against_dataset(task: TaskDefinition, dataset: Dataset) -> None:
    """Ensure task targets, employees, and expected changes are valid for the dataset."""
    tickets = {ticket["id"]: ticket for ticket in dataset["tickets"]}
    employees = {employee["id"] for employee in dataset["employees"]}
    targets = [expected.ticket_id for expected in task.expected_tickets]
    if len(set(targets)) != len(targets):
        raise ValueError(f"Task {task.id} repeats a target ticket.")
    needs_change = False
    for expected in task.expected_tickets:
        if expected.ticket_id not in tickets:
            raise ValueError(f"Task {task.id} references an unknown ticket.")
        changes = expected.changes.model_dump(exclude_unset=True)
        employee_id = changes.get("assigned_employee_id")
        if employee_id is not None and employee_id not in employees:
            raise ValueError(f"Task {task.id} references an unknown employee.")
        needs_change |= any(
            tickets[expected.ticket_id][field] != value
            for field, value in changes.items()
        )
    note_keys = set()
    for required in task.required_notes:
        if required.ticket_id not in targets:
            raise ValueError(f"Task {task.id} has a note outside its target tickets.")
        if required.note.employee_id not in employees:
            raise ValueError(f"Task {task.id} has an unknown note author.")
        key = (required.ticket_id, required.note.employee_id,
               required.note.body, required.note.is_internal)
        if key in note_keys:
            raise ValueError(f"Task {task.id} repeats a required note.")
        note_keys.add(key)
        if any((note["ticket_id"], note["employee_id"], note["body"], bool(note["is_internal"])) == key
               for note in dataset["notes"]):
            raise ValueError(f"Task {task.id} requires a note already in the seed.")
    if not needs_change and not task.required_notes:
        raise ValueError(f"Task {task.id} is already complete in the seed.")


class TaskCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    catalog_version: Literal[1]
    seed_version: str
    tasks: tuple[TaskDefinition, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_starting_scenarios(self) -> Self:
        if self.seed_version != SEED_VERSION:
            raise ValueError("Task catalog does not match the current seed version.")
        if len({task.id for task in self.tasks}) != len(self.tasks):
            raise ValueError("Task IDs must be unique.")
        dataset = build_dataset()
        for task in self.tasks:
            validate_task_against_dataset(task, dataset)
        return self


class TaskNotFound(Exception):
    """The supplied catalog ID does not exist."""


def load_catalog(path: Path = CATALOG_PATH) -> TaskCatalog:
    return TaskCatalog.model_validate_json(path.read_text(encoding="utf-8"))


def get_task(task_id: str) -> TaskDefinition:
    for task in load_catalog().tasks:
        if task.id == task_id:
            return task
    raise TaskNotFound(f"Task '{task_id}' was not found. Use tasks to list available IDs.")


def public_task(task: TaskDefinition, seed_version: str = SEED_VERSION) -> dict:
    """Expose instructions without the internal grading configuration."""
    result = task.model_dump(mode="json", exclude={"expected_tickets", "required_notes"})
    return {**result, "seed_version": seed_version}
