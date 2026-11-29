"""Run history and reports. Runs are CREATED by the Engine (it calls the bot and scores it); this API only reads."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db import get_session
from app.models import BotType, Run
from app.schemas import BotTypeCode, JsonObject, ReportOut, RunSummaryOut

router = APIRouter(prefix="/api/v1", tags=["runs"])


def _iso(dt) -> str:
    return dt.isoformat() if dt else ""


def _run_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(404, "Run not found") from None


def run_summary(r: Run) -> RunSummaryOut:
    return RunSummaryOut(id=str(r.run_id), name=r.name, bot_type=r.bot_type.code, bot_name=r.bot_name,
                         outcome=r.outcome, status=r.status, started_at=_iso(r.started_at))


def run_detail(r: Run) -> JsonObject:
    """The frontend `Run` type, plus status/progress for a run that is still going."""
    return {
        "id": str(r.run_id), "name": r.name, "botType": r.bot_type.code,
        "botId": str(r.bot_id) if r.bot_id is not None else "", "botName": r.bot_name,
        "testSetId": str(r.test_set_id) if r.test_set_id else "", "testSetName": r.test_set_name,
        "testSetVersion": r.test_set_version, "testSetChecksum": r.test_set_checksum or "",
        "startedAt": _iso(r.started_at), "durationSec": r.duration_sec or 0,
        "outcome": r.outcome, "exitCode": r.exit_code,
        "checks": r.checks or [],
        "latency": {"p50": r.latency_p50 or 0, "p95": r.latency_p95 or 0},
        "totals": r.totals or {"pass": 0, "fail": 0, "error": 0, "notApplicable": 0},
        "caseResults": [
            {"caseId": str(c.case_id), "testCase": c.test_case, "actual": c.actual,
             "latencyMs": c.latency_ms, "checks": c.checks}
            for c in r.case_results
        ],
        "status": r.status, "progress": {"current": r.progress_current, "total": r.progress_total},
        "judgeModel": r.judge_model, "langsmithExperimentUrl": r.langsmith_experiment_url, "error": r.error,
        "report": r.report,  # classifier runs only; null otherwise
    }


def _load(session: Session, run_id: uuid.UUID) -> Run:
    r = session.scalars(
        select(Run).where(Run.run_id == run_id).options(joinedload(Run.bot_type), joinedload(Run.case_results))
    ).unique().first()
    if r is None:
        raise HTTPException(404, "Run not found")
    return r


@router.get("/runs", response_model=list[RunSummaryOut])
def list_runs(session: Session = Depends(get_session)) -> list[RunSummaryOut]:
    rows = session.scalars(select(Run).options(joinedload(Run.bot_type)).order_by(Run.started_at.desc())).unique().all()
    return [run_summary(r) for r in rows]


@router.get("/runs/{run_id}")
def get_run(run_id: str, session: Session = Depends(get_session)) -> JsonObject:
    return run_detail(_load(session, _run_uuid(run_id)))


@router.get("/reports", response_model=list[ReportOut])
def list_reports(
    search: str | None = None,
    bot_type: BotTypeCode | None = Query(default=None, alias="botType"),
    result: str | None = Query(default=None, pattern="^(pass|fail)$"),
    session: Session = Depends(get_session),
) -> list[ReportOut]:
    """A report is a completed run: pass = certified, fail = not certified."""
    stmt = select(Run).join(Run.bot_type).options(joinedload(Run.bot_type)).where(Run.status == "completed")
    if search and search.strip():
        stmt = stmt.where(Run.name.ilike(f"%{search.strip()}%"))
    if bot_type:
        stmt = stmt.where(BotType.code == bot_type)
    if result:
        stmt = stmt.where(Run.outcome == ("certified" if result == "pass" else "not_certified"))
    rows = session.scalars(stmt.order_by(Run.started_at.desc())).unique().all()
    return [
        ReportOut(id=f"rep-{r.run_id}", name=r.name, bot_type=r.bot_type.code, bot_name=r.bot_name,
                  result="pass" if r.outcome == "certified" else "fail", run_id=str(r.run_id),
                  created_at=_iso(r.started_at))
        for r in rows
    ]


@router.get("/reports/{report_id}/data")
def get_report_data(report_id: str, session: Session = Depends(get_session)) -> JsonObject:
    if not report_id.startswith("rep-"):
        raise HTTPException(404, "Report not found")
    try:
        run_id = uuid.UUID(report_id[4:])
    except ValueError:
        raise HTTPException(404, "Report not found") from None
    run = _load(session, run_id)
    if run.status != "completed":
        raise HTTPException(409, "This run has not completed, so it has no report yet.")
    return run_detail(run)
