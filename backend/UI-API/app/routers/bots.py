"""Read-only bot registry endpoints used by the Playground."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db import get_session
from app.models import Bot, BotType
from app.schemas import BotOut, BotTypeCode, BotTypeOut

router = APIRouter(prefix="/api/v1", tags=["bots"])


def to_bot_out(bot: Bot) -> BotOut:
    return BotOut(
        id=str(bot.bot_id),
        name=bot.bot_name,
        type=bot.bot_type.code,
        description=bot.description,
        endpoint_url=bot.bot_url,
    )


@router.get("/bot-types", response_model=list[BotTypeOut])
def list_bot_types(session: Session = Depends(get_session)) -> list[BotTypeOut]:
    rows = session.scalars(select(BotType).where(BotType.is_active).order_by(BotType.bot_type_id)).all()
    return [BotTypeOut(id=str(t.bot_type_id), code=t.code, name=t.type_name, description=t.description) for t in rows]


@router.get("/bots", response_model=list[BotOut])
def list_bots(
    type: BotTypeCode | None = Query(default=None, description="Filter by bot type code"),
    session: Session = Depends(get_session),
) -> list[BotOut]:
    stmt = (
        select(Bot)
        .join(Bot.bot_type)
        .options(joinedload(Bot.bot_type))
        .where(Bot.is_active, BotType.is_active)
        .order_by(Bot.bot_id)
    )
    if type is not None:
        stmt = stmt.where(BotType.code == type)
    return [to_bot_out(b) for b in session.scalars(stmt).unique().all()]


@router.get("/bots/{bot_id}", response_model=BotOut)
def get_bot(bot_id: str, session: Session = Depends(get_session)) -> BotOut:
    # Ids are exposed as strings; anything that isn't a positive integer simply isn't a bot.
    if not bot_id.isdigit() or int(bot_id) > 2_147_483_647:
        raise HTTPException(status_code=404, detail="Bot not found")
    stmt = (
        select(Bot)
        .join(Bot.bot_type)
        .options(joinedload(Bot.bot_type))
        .where(Bot.bot_id == int(bot_id), Bot.is_active, BotType.is_active)
    )
    bot = session.scalars(stmt).first()
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    return to_bot_out(bot)
