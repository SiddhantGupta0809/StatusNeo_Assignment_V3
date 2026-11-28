"""Response models. Python uses snake_case; JSON uses camelCase (matches the frontend types)."""
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

BotTypeCode = Literal["rag", "conversational", "classifier"]


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class BotOut(CamelModel):
    """Matches the frontend `Bot` type exactly."""
    id: str  # bot_id (int) returned as a string
    name: str
    type: str  # the bot type's `code`
    description: str | None = None
    endpoint_url: str | None = None  # may be null: "not configured yet"


class BotTypeOut(CamelModel):
    id: str
    code: str
    name: str
    description: str | None = None
