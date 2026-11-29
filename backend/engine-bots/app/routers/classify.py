"""GET /classify/{slug}/schema and /reference, POST /classify/{slug}/predict and /predict-batch: the tabular classifiers."""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from core.tabular_model import MAX_BATCH_ROWS, RowError, TabularModel

router = APIRouter(prefix="/classify", tags=["classify"])


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class PredictRequest(_Camel):
    features: dict


class PredictResponse(_Camel):
    label: str
    probability: float
    probabilities: dict[str, float]
    model_version: str
    latency_ms: int


class BatchRequest(_Camel):
    rows: list[dict] = Field(min_length=1)


class BatchResponse(_Camel):
    probabilities: list[float]
    labels: list[str]
    model_version: str
    latency_ms: int


def _model(request: Request, slug: str) -> TabularModel:
    model = request.app.state.classifiers.get(slug)
    if model is not None:
        return model
    if slug in request.app.state.classifier_errors:  # known but refused at startup: say why
        raise HTTPException(503, f"This classifier is not available: {request.app.state.classifier_errors[slug]}")
    raise HTTPException(404, f"Unknown classifier '{slug}'")


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


@router.get("/{slug}/schema")
def schema(slug: str, request: Request) -> dict:
    return _model(request, slug).public_schema()


@router.get("/{slug}/reference")
def reference(slug: str, request: Request) -> dict:
    """The training-data distributions (the PSI baseline) an audit compares a current batch with."""
    return _model(request, slug).meta["reference"]


@router.post("/{slug}/predict", response_model=PredictResponse, response_model_by_alias=True)
def predict(slug: str, body: PredictRequest, request: Request) -> PredictResponse:
    started = time.perf_counter()
    model = _model(request, slug)
    try:
        frame = model.validate_rows([body.features])
    except RowError as exc:
        raise HTTPException(422, str(exc).replace("row 0: ", "")) from None
    p = float(model.predict_proba(frame)[0])
    other = next(label for label in model.labels if label != model.positive_label)
    return PredictResponse(label=model.label_for(p), probability=round(p, 6), probabilities={other: round(1 - p, 6), model.positive_label: round(p, 6)},
                           model_version=model.model_version, latency_ms=_ms(started))


@router.post("/{slug}/predict-batch", response_model=BatchResponse, response_model_by_alias=True)
def predict_batch(slug: str, body: BatchRequest, request: Request) -> BatchResponse:
    started = time.perf_counter()
    model = _model(request, slug)
    if len(body.rows) > MAX_BATCH_ROWS:
        raise HTTPException(413, f"At most {MAX_BATCH_ROWS} rows per request (got {len(body.rows)}).")
    try:
        frame = model.validate_rows(body.rows)
    except RowError as exc:
        raise HTTPException(422, str(exc)) from None
    probs = model.predict_proba(frame)
    return BatchResponse(probabilities=[round(float(p), 8) for p in probs], labels=[model.label_for(float(p)) for p in probs],
                         model_version=model.model_version, latency_ms=_ms(started))
