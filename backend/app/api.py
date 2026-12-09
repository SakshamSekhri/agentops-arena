"""Single-owner synchronous MVP API; no durable background-worker claims."""

import asyncio
import hmac
import json
import logging
import time
from collections import deque
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from workflowbench.seed import CUSTOM_SEED_VERSION, SEED_VERSION, build_dataset, normalize_dataset, parse_csv_dataset
from workflowbench.tasks import (
    TaskDefinition,
    TaskNotFound,
    get_task,
    load_catalog,
    public_task,
    validate_task_against_dataset,
)
from workflowbench.tickets import utc_timestamp

from .agents.agent_engine import execute
from .config import Settings
from .providers.base import ProviderError
from .storage import make_store, valid_id

logger = logging.getLogger("agentops")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["groq", "gemini"]
    model: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._/:-]+$")


class RunRequest(Selection):
    task_id: str = Field(min_length=1, max_length=100)
    max_steps: int = Field(default=20, ge=1, le=20)
    timeout: int = Field(default=90, ge=5, le=120)
    custom_dataset: dict | None = None
    custom_task: dict | None = None


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str = Field(min_length=1, max_length=100)
    selections: list[Selection] = Field(min_length=2, max_length=2)
    timeout: int = Field(default=60, ge=5, le=90)
    custom_dataset: dict | None = None
    custom_task: dict | None = None


class ParseDatasetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["json", "csv"]
    content: str = ""
    customers_csv: str = ""
    employees_csv: str = ""
    tickets_csv: str = ""
    notes_csv: str = ""


def default_provider(name, settings):
    if name == "groq" and settings.groq_api_key:
        from .providers.groq_provider import GroqProvider
        return GroqProvider(settings.groq_api_key)
    if name == "gemini" and settings.gemini_api_key:
        from .providers.gemini_provider import GeminiProvider
        return GeminiProvider(settings.gemini_api_key)
    raise HTTPException(503, f"{name.title()} is not configured on the server.")


def register_arena(application, settings=None, provider_factory=None, store=None):
    settings = settings or Settings()
    store = store or make_store(settings)
    factory = provider_factory or (lambda name: default_provider(name, settings))
    application.state.settings = settings
    application.state.store = store
    application.title = "AgentOps Arena API"
    application.version = "1.0.0"
    starts = deque()
    busy = False

    @application.middleware("http")
    async def access_gate(request: Request, call_next):
        if request.url.path != "/health" and request.method != "OPTIONS":
            if not settings.access_token:
                return JSONResponse({"detail": "Server access token is not configured."}, status_code=503)
            supplied = request.headers.get("authorization", "").removeprefix("Bearer ")
            if not hmac.compare_digest(supplied.encode(), settings.access_token.encode()):
                return JSONResponse({"detail": "Enter the arena access token in Settings."}, status_code=401)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.error(json.dumps({"event": "request_failed", "path": request.url.path}))
            response = JSONResponse({"detail": "Server operation failed. Check storage configuration."}, status_code=503)
        logger.info(json.dumps({"event": "request", "method": request.method, "path": request.url.path,
                                "status": response.status_code, "duration_ms": round((time.perf_counter()-started)*1000, 1)}))
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    application.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_url.rstrip("/")],
                               allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])

    def task_or_404(task_id):
        try:
            return get_task(task_id)
        except TaskNotFound:
            raise HTTPException(404, "Benchmark task was not found.") from None

    def resolve_scenario(task_id: str, custom_dataset: dict | None, custom_task: dict | None):
        if task_id == "custom" and custom_task is None:
            raise HTTPException(422, "Provide a custom task definition when running a custom benchmark.")
        dataset = None
        if custom_dataset is not None:
            try:
                dataset = normalize_dataset(custom_dataset)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
        if custom_task is not None:
            payload = {"id": "custom", "difficulty": "medium", **custom_task}
            try:
                task = TaskDefinition.model_validate(payload)
            except ValidationError as error:
                raise HTTPException(422, f"Invalid custom task: {error.errors()[0]['msg']}") from None
        else:
            task = task_or_404(task_id)
        try:
            validate_task_against_dataset(task, build_dataset() if dataset is None else dataset)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        return task, dataset

    async def record_or_404(run_id):
        try:
            valid_id(run_id)
        except ValueError:
            raise HTTPException(422, "Invalid execution ID.") from None
        record = await asyncio.to_thread(store.get, run_id)
        if not record:
            raise HTTPException(404, "Execution was not found.")
        return record

    def enter():
        nonlocal busy
        now = time.monotonic()
        while starts and now - starts[0] > 60:
            starts.popleft()
        if busy:
            raise HTTPException(429, "An experiment is already running. Wait for it to finish.", headers={"Retry-After": "10"})
        if len(starts) >= 6:
            raise HTTPException(429, "Experiment rate limit reached. Try again in one minute.", headers={"Retry-After": "60"})
        starts.append(now)
        busy = True

    async def run_one(body, provider=None, *, task=None, dataset=None):
        provider = provider or factory(body.provider)
        if task is None and dataset is None:
            task, dataset = resolve_scenario(body.task_id, body.custom_dataset, body.custom_task)
        snapshot_version = CUSTOM_SEED_VERSION if dataset is not None else SEED_VERSION
        run_id = uuid4().hex
        pending = {"id": run_id, "task": public_task(task, seed_version=snapshot_version), "provider": body.provider,
                   "model": body.model, "status": "running", "success": False, "started_at": utc_timestamp(),
                   "metrics": {}, "actions": [], "evaluation": None, "error": None}
        try:
            await asyncio.to_thread(store.save, pending)
        except Exception:
            await provider.close()
            raise
        record = await execute(task.id, body.provider, body.model, provider, settings.data_dir / "environments",
                               max_steps=body.max_steps, timeout=body.timeout, run_id=run_id,
                               task=task, dataset=dataset)
        try:
            await asyncio.to_thread(store.save, record)
        except Exception:
            # Preserve completed work locally but never pretend cloud persistence succeeded.
            from .storage import FileStore
            await asyncio.to_thread(FileStore(settings.data_dir / "recovery").save, record)
            raise HTTPException(503, "Evaluation completed but history storage failed. A server recovery copy was saved.") from None
        return record

    @application.get("/health")
    async def health():
        try:
            await asyncio.to_thread(store.list, 1)
        except Exception:
            return JSONResponse({"status": "degraded", "storage": store.mode}, status_code=503)
        return {"status": "ok", "application": "AgentOps Arena", "storage": store.mode,
                "execution_mode": "synchronous", "access_configured": bool(settings.access_token)}

    @application.get("/api/tasks")
    async def tasks():
        return [public_task(task) for task in load_catalog().tasks]

    @application.get("/api/providers")
    async def providers():
        async def describe(name, configured):
            result = {"id": name, "name": "Groq" if name == "groq" else "Google Gemini", "configured": configured,
                      "models": [], "error": None, "tool_support": "verified by preflight when a benchmark starts"}
            if configured:
                provider = factory(name)
                try:
                    async with asyncio.timeout(15):
                        result["models"] = await provider.models()
                except (ProviderError, TimeoutError):
                    result["error"] = "Could not discover models. Check provider credentials, quota and availability."
                finally:
                    await provider.close()
            return result
        return {"providers": await asyncio.gather(describe("groq", bool(settings.groq_api_key)),
                                                  describe("gemini", bool(settings.gemini_api_key))),
                "storage": store.mode, "mode": "single_owner", "execution": "synchronous"}

    @application.get("/api/benchmarks")
    async def history(limit: int = Query(default=100, ge=1, le=500)):
        return await asyncio.to_thread(store.list, limit)

    @application.post("/api/datasets/parse")
    async def parse_dataset(body: ParseDatasetRequest):
        task_payload = None
        try:
            if body.format == "json":
                raw = json.loads(body.content)
                if not isinstance(raw, dict):
                    raise ValueError("JSON upload must be an object with customers, employees, and tickets.")
                dataset = normalize_dataset(raw)
                if raw.get("task") is not None:
                    task = TaskDefinition.model_validate({"id": "custom", "difficulty": "medium", **raw["task"]})
                    validate_task_against_dataset(task, dataset)
                    task_payload = task.model_dump(mode="json")
            else:
                dataset = parse_csv_dataset(
                    body.tickets_csv or body.content,
                    customers_csv=body.customers_csv,
                    employees_csv=body.employees_csv,
                    notes_csv=body.notes_csv,
                )
        except (json.JSONDecodeError, ValidationError, ValueError) as error:
            raise HTTPException(422, f"Invalid dataset: {error}") from None
        return {
            "dataset": dataset,
            "task": task_payload,
            "counts": {key: len(value) for key, value in dataset.items()},
        }

    @application.post("/api/benchmarks/run", status_code=201)
    async def run(body: RunRequest):
        nonlocal busy
        task, dataset = resolve_scenario(body.task_id, body.custom_dataset, body.custom_task)
        enter()
        try:
            return await run_one(body, task=task, dataset=dataset)
        finally:
            busy = False

    @application.post("/api/benchmarks/compare", status_code=201)
    async def compare(body: CompareRequest):
        nonlocal busy
        task, dataset = resolve_scenario(body.task_id, body.custom_dataset, body.custom_task)
        if len({(choice.provider, choice.model) for choice in body.selections}) != 2:
            raise HTTPException(422, "Choose two distinct provider/model combinations.")
        enter()
        instances = []
        try:
            # Validate both configurations before starting either model.
            for choice in body.selections:
                instances.append(factory(choice.provider))
            results = await asyncio.gather(*(run_one(RunRequest(task_id=task.id, timeout=body.timeout,
                **choice.model_dump()), provider, task=task, dataset=dataset)
                for choice, provider in zip(body.selections, instances)), return_exceptions=True)
            if any(isinstance(result, Exception) for result in results):
                raise HTTPException(503, "Comparison could not be fully saved. Check execution history for completed attempts.")
            snapshot_label = CUSTOM_SEED_VERSION if dataset is not None else SEED_VERSION
            return {"id": uuid4().hex, "task_id": task.id, "runs": results,
                    "methodology": f"One measured trial per model, independent {snapshot_label} snapshots. Repeat before drawing conclusions."}
        except Exception:
            for provider in instances:
                await provider.close()
            raise
        finally:
            busy = False

    @application.get("/api/benchmarks/{run_id}")
    async def detail(run_id: str):
        return await record_or_404(run_id)

    @application.get("/api/executions/{run_id}/trace")
    async def trace(run_id: str):
        record = await record_or_404(run_id)
        return {"id": record["id"], "status": record["status"], "actions": record["actions"]}

    @application.get("/api/executions/{run_id}/evaluation")
    async def evaluation(run_id: str):
        record = await record_or_404(run_id)
        return {"id": record["id"], "evaluation": record["evaluation"], "metrics": record["metrics"]}
