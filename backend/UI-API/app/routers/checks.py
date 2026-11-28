"""Pass/fail thresholds (check definitions). The Engine reads the same table to decide a run's verdict."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db import get_session
from app.models import BotType, CheckDefinition
from app.schemas import BotTypeCode, CheckDefinitionOut

router = APIRouter(prefix="/api/v1", tags=["checks"])

# Latency is reported as p50 / p95 on every run but is not a pass/fail check, whatever an older database still lists.
INFORMATIONAL_CHECKS = {"latency_p95"}


@router.get("/check-definitions", response_model=list[CheckDefinitionOut])
def list_check_definitions(
    bot_type: BotTypeCode | None = Query(default=None, alias="botType"),
    session: Session = Depends(get_session),
) -> list[CheckDefinitionOut]:
    stmt = (
        select(CheckDefinition).join(CheckDefinition.bot_type).options(joinedload(CheckDefinition.bot_type))
        .where(CheckDefinition.is_active, CheckDefinition.check_id.not_in(INFORMATIONAL_CHECKS)).order_by(BotType.bot_type_id, CheckDefinition.position)
    )
    if bot_type:
        stmt = stmt.where(BotType.code == bot_type)
    return [
        CheckDefinitionOut(bot_type=c.bot_type.code, id=c.check_id, label=c.label, description=c.description,
                           comparator=c.comparator, threshold=c.threshold, unit=c.unit)
        for c in session.scalars(stmt).unique().all()
    ]
