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


# ----------------------------------------------------------------------------- Test Arena
from typing import Annotated, Any, Union  # noqa: E402

from pydantic import Field  # noqa: E402


class CheckDefinitionOut(CamelModel):
    bot_type: str
    id: str
    label: str
    description: str
    comparator: Literal["gte", "lte"]
    threshold: float
    unit: Literal["ratio", "ms", "number"]


class SourceRef(CamelModel):
    document: str = Field(default="", max_length=500)  # may be blank in a draft; publish checks it
    page: int = Field(ge=1)


class _CaseBase(CamelModel):
    id: str | None = None  # ignored on create; the path decides on update
    origin: Literal["human", "llm"] = "human"
    reviewed: bool | None = None  # None: human cases start reviewed, LLM cases do not


class RagCaseIn(_CaseBase):
    bot_type: Literal["rag"]
    question: str = Field(default="", max_length=2000)  # drafts may be incomplete; publish checks
    expected_answer: str = Field(default="", max_length=4000)
    expected_sources: list[SourceRef] = Field(default_factory=list)  # empty = out of scope
    expected_context: str = Field(default="", max_length=6000)  # the passage the answer comes from (optional)


class ConversationTurn(CamelModel):
    user: str = Field(default="")
    expected_behaviour: str = ""


class ConversationalCaseIn(_CaseBase):
    bot_type: Literal["conversational"]
    title: str = Field(default="")
    turns: list[ConversationTurn] = Field(min_length=1)
    expects_refusal: bool = False
    expected_context: str = Field(default="", max_length=6000)  # the policy text the case was written from (optional)


class ClassifierCaseIn(_CaseBase):
    """A classifier test set holds ONE dataset case: which labelled dataset to score, which current batch to compare for drift, which
    declared sensitive attributes to audit (none = fairness not applicable). The checksums are the ones the Engine reported when the datasets were chosen."""
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")  # the old document-classifier shape is rejected
    bot_type: Literal["classifier"]
    scoring_dataset: str = Field(default="", max_length=100)
    scoring_checksum: str = Field(default="", max_length=64)
    current_dataset: str = Field(default="", max_length=100)
    current_checksum: str = Field(default="", max_length=64)
    sensitive_attributes: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field(default_factory=list, max_length=20)
    notes: str = Field(default="", max_length=2000)


CaseIn = Annotated[Union[RagCaseIn, ConversationalCaseIn, ClassifierCaseIn], Field(discriminator="bot_type")]


class TestSetCreate(CamelModel):
    name: str = Field(min_length=1, max_length=200)
    bot_type: BotTypeCode


class TestSetSummaryOut(CamelModel):
    id: str
    name: str
    bot_type: str
    version: int
    status: Literal["draft", "published"]
    checksum: str  # "" while a draft
    case_count: int
    reviewed_count: int
    updated_at: str
    source_document: str | None = None


class RunSummaryOut(CamelModel):
    id: str
    name: str
    bot_type: str
    bot_name: str
    outcome: Literal["certified", "not_certified"] | None = None
    status: Literal["queued", "running", "completed", "failed"]
    started_at: str


class ReportOut(CamelModel):
    id: str
    name: str
    bot_type: str
    bot_name: str
    result: Literal["pass", "fail"]
    run_id: str
    created_at: str


JsonObject = dict[str, Any]
