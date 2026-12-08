"""Local FastAPI tools for searching and operating the support environment."""

import os
import sqlite3
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Path as PathParameter, Query, Request
from fastapi.responses import JSONResponse

from workflowbench.database import DEFAULT_DB_PATH
from workflowbench.models import (
    CustomerRead,
    EmployeeRead,
    HealthRead,
    NoteCreate,
    NoteRead,
    TicketDetail,
    TicketPage,
    TicketSearch,
    TicketUpdate,
)
from workflowbench.tickets import InvalidOperation, RecordNotFound, TicketService

TicketId = Annotated[int, PathParameter(gt=0)]


def create_app(db_path: Path | None = None, *, arena: bool = False, **arena_options) -> FastAPI:
    """Create an isolated app without seeding or modifying its database."""
    path = db_path if db_path is not None else Path(os.environ.get("WORKFLOWBENCH_DB", DEFAULT_DB_PATH))
    service = TicketService(path)
    application = FastAPI(
        title="WorkflowBench API",
        description="Local support-ticket tools for repeatable AI-agent workflows.",
        version="0.3.0",
    )

    if arena:
        # Cloud requests use per-attempt environments, never the shared manual DB.
        # The original local API and CLI remain unchanged when arena=False.
        from backend.app.api import register_arena
        register_arena(application, **arena_options)
        return application

    @application.exception_handler(RecordNotFound)
    async def missing_record(request: Request, error: RecordNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(error)})

    @application.exception_handler(InvalidOperation)
    async def invalid_operation(request: Request, error: InvalidOperation) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(error)})

    @application.exception_handler(sqlite3.OperationalError)
    async def unavailable_database(request: Request, error: sqlite3.OperationalError) -> JSONResponse:
        return JSONResponse(status_code=503, content={
            "detail": "Database unavailable. Seed the selected database first, or retry if it is busy."
        })

    @application.exception_handler(sqlite3.IntegrityError)
    async def invalid_database_write(request: Request, error: sqlite3.IntegrityError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": "The operation violates database constraints."})

    @application.get("/health", response_model=HealthRead, tags=["Environment"])
    def health() -> dict:
        """Check that the database and application tables are accessible."""
        return service.health()

    @application.get("/customers", response_model=list[CustomerRead], tags=["Directory"])
    def customers() -> list[dict]:
        return service.customers()

    @application.get("/employees", response_model=list[EmployeeRead], tags=["Directory"])
    def employees() -> list[dict]:
        return service.employees()

    @application.get("/tickets", response_model=TicketPage, tags=["Tickets"])
    def search_tickets(filters: Annotated[TicketSearch, Query()]) -> dict:
        """Search ticket/customer text, combine filters, and paginate by ticket ID."""
        return service.search(filters)

    @application.get("/tickets/{ticket_id}", response_model=TicketDetail, tags=["Tickets"])
    def get_ticket(ticket_id: TicketId) -> dict:
        """Get a ticket with its description, assignment, and notes."""
        return service.get(ticket_id)

    @application.patch("/tickets/{ticket_id}", response_model=TicketDetail, tags=["Tickets"])
    def update_ticket(ticket_id: TicketId, update: TicketUpdate) -> dict:
        """Update only supplied fields. A null assignment unassigns the ticket."""
        return service.update(ticket_id, update)

    @application.post("/tickets/{ticket_id}/notes", response_model=NoteRead,
                      status_code=201, tags=["Tickets"])
    def add_note(ticket_id: TicketId, note: NoteCreate) -> dict:
        """Append a note and update the parent ticket in one transaction."""
        return service.add_note(ticket_id, note)

    return application


app = create_app()
