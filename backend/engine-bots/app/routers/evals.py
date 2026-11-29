"""Test Arena endpoints: generate test cases from a PDF, list the audit datasets, and start a run. Results are read through the UI API."""
from __future__ import annotations

import logging
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.config import get_settings
from evals import generate as generate_mod
from evals import runner, services, store
from evals.tabular import datasets as tabular_datasets

log = logging.getLogger("engine.evals")
router = APIRouter(prefix="/evals", tags=["evals"])
MAX_PDF_BYTES = 20 * 1024 * 1024


class StartRunRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)
    bot_id: str = Field(min_length=1, max_length=20)
    test_set_id: str = Field(min_length=1, max_length=64)


def _pool(request: Request):
    pool = request.app.state.pool
    if pool is None:
        raise HTTPException(503, "Database is not configured")
    return pool


@router.post("/runs", status_code=202)
def start_run(body: StartRunRequest, request: Request) -> dict:
    """Validate, create the run and start it in the background. Poll GET /api/v1/runs/{runId} on the UI API."""
    try:
        run_id, name = runner.start_run(
            _pool(request), get_settings(), body.bot_id, body.test_set_id,
            backend_factory=services.make_backend, llm_factory=services.make_judge_llm,
        )
    except runner.RunRequestError as exc:
        raise HTTPException(exc.status, exc.message) from None
    return {"runId": run_id, "name": name}


@router.get("/datasets")
def list_datasets() -> list[dict]:
    """The datasets a classifier audit can use (name, role, rows, checksum, declared sensitive attributes, columns), for the test set editor."""
    return [{k: v for k, v in e.items() if k != "file"} for e in tabular_datasets.catalogue()]


@router.post("/test-sets/{test_set_id}/generate")
def generate_cases(test_set_id: str, request: Request, file: UploadFile = File(...), count: int = Form(30)) -> dict:
    """Upload a PDF and let the LLM write test cases (unreviewed, origin 'llm') into a DRAFT RAG test set."""
    if not 1 <= count <= generate_mod.MAX_CASES:
        raise HTTPException(422, f"count must be between 1 and {generate_mod.MAX_CASES}")
    name = Path(file.filename or "document.pdf").name
    data = file.file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise HTTPException(413, "The PDF is larger than 20 MB.")
    if not name.lower().endswith(".pdf") or not data.startswith(b"%PDF"):
        raise HTTPException(400, "Please upload a PDF file.")
    try:
        set_uuid = uuid.UUID(test_set_id)
    except ValueError:
        raise HTTPException(404, "Test set not found") from None
    settings = get_settings()
    if not settings.openai_api_key:
        raise HTTPException(503, "OPENAI_API_KEY is not set on the Engine.")

    pool = _pool(request)
    with pool.connection() as conn:
        ts = store.get_test_set(conn, set_uuid)
    if ts is None:
        raise HTTPException(404, "Test set not found")
    if ts["status"] != "draft":
        raise HTTPException(409, "Cases can only be generated into a draft test set.")
    if ts["bot_type"] != "rag":
        raise HTTPException(400, "Test case generation is available for RAG test sets only.")

    with tempfile.TemporaryDirectory() as tmp:  # never trust the client's file name for a path
        pdf_path = Path(tmp) / "upload.pdf"
        pdf_path.write_bytes(data)
        generated = generate_mod.generate_cases(pdf_path, name, count, services.make_generator_llm(settings))

    with pool.connection() as conn:
        store.append_generated_cases(conn, set_uuid, generated.cases, name)
    return {"added": len(generated.cases), "inScope": generated.in_scope, "outOfScope": generated.out_of_scope}
