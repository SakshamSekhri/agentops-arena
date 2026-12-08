"""Persist evaluation reports separately from the resettable sample database."""

import re
from pathlib import Path

from workflowbench.database import DEFAULT_DB_PATH
from workflowbench.grading import EvaluationReport
from workflowbench.storage import publish_json
from workflowbench.tickets import RecordNotFound


class ReportStore:
    def __init__(self, db_path: Path = DEFAULT_DB_PATH):
        database = Path(db_path).resolve()
        self.directory = database.with_name(database.name + ".reports")

    def save(self, report: EvaluationReport) -> Path:
        return publish_json(self.directory, report.id, report.model_dump(mode="json"))

    def list(self, limit: int = 20) -> list[EvaluationReport]:
        records = [EvaluationReport.model_validate_json(path.read_text(encoding="utf-8"))
                   for path in self.directory.glob("*.json")]
        records.sort(key=lambda report: (report.evaluated_at, report.id), reverse=True)
        return records[:limit]

    def get(self, report_id: str | None = None) -> EvaluationReport:
        if report_id is None:
            records = self.list(limit=1)
            if not records:
                raise RecordNotFound("No evaluation reports found. Run evaluate first.")
            return records[0]
        normalized = report_id.lower()
        if re.fullmatch(r"[a-f0-9]{8,32}", normalized) is None:
            raise ValueError("Report ID must be 8 to 32 hexadecimal characters.")
        matches = list(self.directory.glob(f"{normalized}*.json"))
        if not matches:
            raise RecordNotFound(f"Report '{report_id}' was not found.")
        if len(matches) > 1:
            raise ValueError("Report ID prefix is ambiguous. Supply a longer ID.")
        return EvaluationReport.model_validate_json(matches[0].read_text(encoding="utf-8"))


def report_summary(report: EvaluationReport) -> dict:
    return {
        "id": report.id, "task_id": report.task_id, "evaluated_at": report.evaluated_at,
        "score": report.score, "success": report.success,
        "passed_checks": report.passed_checks, "total_checks": report.total_checks,
        "failed_guards": [guard.id for guard in report.guards if not guard.passed],
    }
