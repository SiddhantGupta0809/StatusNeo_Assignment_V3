"""Test sets and test cases. The rules (locked when published, review before publish, ...) are enforced HERE."""
import hashlib
import json
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db import get_session
from app.models import BotType, TestCase, TestSet
from app.schemas import BotTypeCode, CaseIn, JsonObject, TestSetCreate, TestSetSummaryOut

router = APIRouter(prefix="/api/v1/test-sets", tags=["test-sets"])


def _uuid(value: str, what: str = "Test set") -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(404, f"{what} not found") from None


def case_to_dict(case: TestCase, bot_type: str) -> JsonObject:
    """The flat object the frontend expects: id, origin, reviewed, botType, ...fields."""
    return {"id": str(case.case_id), "origin": case.origin, "reviewed": case.reviewed, "botType": bot_type, **case.payload}


def summary(ts: TestSet) -> TestSetSummaryOut:
    return TestSetSummaryOut(
        id=str(ts.test_set_id), name=ts.name, bot_type=ts.bot_type.code, version=ts.version, status=ts.status,
        checksum=ts.checksum or "", case_count=len(ts.cases), reviewed_count=sum(c.reviewed for c in ts.cases),
        updated_at=(ts.updated_at.isoformat() if ts.updated_at else ""), source_document=ts.source_document,
    )


def _load(session: Session, test_set_id: str) -> TestSet:
    ts = session.scalars(
        select(TestSet).where(TestSet.test_set_id == _uuid(test_set_id))
        .options(joinedload(TestSet.bot_type), joinedload(TestSet.cases))
    ).unique().first()
    if ts is None:
        raise HTTPException(404, "Test set not found")
    return ts


def _editable(ts: TestSet) -> None:
    if ts.status == "published":
        raise HTTPException(409, "This test set is published and locked. Create a new version to make changes.")


def _payload(case: Any) -> dict[str, Any]:
    """Type-specific fields only (camelCase), without id/origin/reviewed/botType."""
    data = case.model_dump(by_alias=True, exclude={"id", "origin", "reviewed", "bot_type"})
    return json.loads(json.dumps(data))  # plain JSON types


def canonical_checksum(cases: list[TestCase]) -> str:
    """SHA-256 over the cases in order (content only, no ids/timestamps): the same cases give the same hash."""
    body = json.dumps([c.payload for c in sorted(cases, key=lambda c: c.position)], sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _incomplete(case: TestCase, bot_type: str) -> bool:
    """A draft may hold blank fields while it is being written; a published set may not."""
    p = case.payload
    filled = lambda v: bool(str(v or "").strip())  # noqa: E731
    if bot_type == "rag":
        return not (filled(p.get("question")) and filled(p.get("expectedAnswer"))
                    and all(filled(s.get("document")) for s in p.get("expectedSources", [])))
    if bot_type == "conversational":
        return not (filled(p.get("title")) and all(filled(t.get("user")) and filled(t.get("expectedBehaviour")) for t in p.get("turns", [])))
    return not all(filled(p.get(k)) for k in ("scoringDataset", "scoringChecksum", "currentDataset", "currentChecksum"))  # classifier: the two datasets are chosen


def _touch(session: Session, ts: TestSet) -> None:
    from sqlalchemy import func

    ts.updated_at = func.now()
    session.flush()


@router.get("", response_model=list[TestSetSummaryOut])
def list_test_sets(
    bot_type: BotTypeCode | None = Query(default=None, alias="botType"),
    status: str | None = Query(default=None, pattern="^(draft|published)$"),
    session: Session = Depends(get_session),
) -> list[TestSetSummaryOut]:
    stmt = select(TestSet).join(TestSet.bot_type).options(joinedload(TestSet.bot_type), joinedload(TestSet.cases))
    if bot_type:
        stmt = stmt.where(BotType.code == bot_type)
    if status:
        stmt = stmt.where(TestSet.status == status)
    rows = session.scalars(stmt.order_by(TestSet.updated_at.desc(), TestSet.name)).unique().all()
    return [summary(t) for t in rows]


@router.get("/{test_set_id}")
def get_test_set(test_set_id: str, session: Session = Depends(get_session)) -> JsonObject:
    ts = _load(session, test_set_id)
    return {**summary(ts).model_dump(by_alias=True), "cases": [case_to_dict(c, ts.bot_type.code) for c in ts.cases]}


@router.post("", status_code=201)
def create_test_set(body: TestSetCreate, session: Session = Depends(get_session)) -> JsonObject:
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "A test set needs a name.")
    bot_type = session.scalars(select(BotType).where(BotType.code == body.bot_type, BotType.is_active)).first()
    if bot_type is None:
        raise HTTPException(422, "Unknown bot type")
    exists = session.scalars(
        select(TestSet).where(TestSet.bot_type_id == bot_type.bot_type_id, TestSet.name == name)
    ).first()
    if exists:
        raise HTTPException(409, f'A test set named "{name}" already exists for this bot type.')
    ts = TestSet(bot_type_id=bot_type.bot_type_id, name=name, version=1, status="draft")
    session.add(ts)
    session.commit()
    return get_test_set(str(ts.test_set_id), session)


@router.post("/{test_set_id}/versions", status_code=201)
def create_new_version(test_set_id: str, session: Session = Depends(get_session)) -> JsonObject:
    source = _load(session, test_set_id)
    if source.status != "published":
        raise HTTPException(409, "Only a published test set can be versioned.")
    siblings = session.scalars(
        select(TestSet).where(TestSet.bot_type_id == source.bot_type_id, TestSet.name == source.name)
    ).all()
    if any(s.status == "draft" for s in siblings):
        raise HTTPException(409, f'A draft of "{source.name}" already exists.')
    draft = TestSet(
        bot_type_id=source.bot_type_id, name=source.name, version=max(s.version for s in siblings) + 1,
        status="draft", source_document=source.source_document,
    )
    for c in source.cases:
        draft.cases.append(TestCase(position=c.position, origin=c.origin, reviewed=c.reviewed, payload=dict(c.payload)))
    session.add(draft)
    session.commit()
    return get_test_set(str(draft.test_set_id), session)


def _check_type(ts: TestSet, case: Any) -> None:
    if case.bot_type != ts.bot_type.code:
        raise HTTPException(422, "A test case must match the bot type of its test set.")


@router.post("/{test_set_id}/cases", status_code=201)
def add_case(test_set_id: str, body: CaseIn, session: Session = Depends(get_session)) -> JsonObject:
    ts = _load(session, test_set_id)
    _editable(ts)
    _check_type(ts, body)
    if ts.bot_type.code == "classifier" and ts.cases:
        raise HTTPException(409, "A classifier test set holds exactly one dataset case. Edit that case instead.")
    reviewed = body.reviewed if body.reviewed is not None else body.origin == "human"
    case = TestCase(test_set_id=ts.test_set_id, position=len(ts.cases), origin=body.origin,
                    reviewed=reviewed, payload=_payload(body))
    session.add(case)
    _touch(session, ts)
    session.commit()
    return case_to_dict(case, ts.bot_type.code)


def _case(ts: TestSet, case_id: str) -> TestCase:
    cid = _uuid(case_id, "Case")
    case = next((c for c in ts.cases if c.case_id == cid), None)
    if case is None:
        raise HTTPException(404, "Case not found")
    return case


@router.put("/{test_set_id}/cases/{case_id}")
def update_case(test_set_id: str, case_id: str, body: CaseIn, session: Session = Depends(get_session)) -> JsonObject:
    ts = _load(session, test_set_id)
    _editable(ts)
    _check_type(ts, body)
    case = _case(ts, case_id)
    case.payload = _payload(body)
    if body.reviewed is not None:
        case.reviewed = body.reviewed
    _touch(session, ts)
    session.commit()
    return case_to_dict(case, ts.bot_type.code)


@router.delete("/{test_set_id}/cases/{case_id}", status_code=204)
def delete_case(test_set_id: str, case_id: str, session: Session = Depends(get_session)) -> Response:
    ts = _load(session, test_set_id)
    _editable(ts)
    session.delete(_case(ts, case_id))
    session.flush()
    for i, c in enumerate(c for c in sorted(ts.cases, key=lambda c: c.position) if c.case_id != _uuid(case_id, "Case")):
        c.position = i
    _touch(session, ts)
    session.commit()
    return Response(status_code=204)


@router.post("/{test_set_id}/cases/{case_id}/review")
def review_case(test_set_id: str, case_id: str, session: Session = Depends(get_session)) -> JsonObject:
    ts = _load(session, test_set_id)
    _editable(ts)
    case = _case(ts, case_id)
    case.reviewed = True
    _touch(session, ts)
    session.commit()
    return case_to_dict(case, ts.bot_type.code)


@router.post("/{test_set_id}/publish")
def publish(test_set_id: str, session: Session = Depends(get_session)) -> JsonObject:
    ts = _load(session, test_set_id)
    _editable(ts)
    pending = sum(not c.reviewed for c in ts.cases)
    if pending:
        raise HTTPException(409, f"{pending} case{'' if pending == 1 else 's'} still need review.")
    if not ts.cases:
        raise HTTPException(409, "Add at least one case before publishing.")
    blank = sum(_incomplete(c, ts.bot_type.code) for c in ts.cases)
    if blank:
        raise HTTPException(409, f"{blank} case{' is' if blank == 1 else 's are'} incomplete. Fill in every field before publishing.")
    ts.status = "published"
    ts.checksum = canonical_checksum(ts.cases)
    _touch(session, ts)
    session.commit()
    return get_test_set(test_set_id, session)
