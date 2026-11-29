"""Start and execute a test run: call the bot, score every answer through the eval backend, save the results."""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from datetime import datetime
from typing import Callable

import httpx

from core.settings import Settings
from evals import conversation_runner, prompts, retrieval_metrics, store
from evals.aggregate import INFORMATIONAL_CHECKS, aggregate_run
from evals.evaluators import BotOutput, CaseInput, evaluate_case
from evals.judge import JsonLLM
from evals.langsmith_backend import EvalBackend
from evals.tabular import datasets as tabular_datasets
from evals.tabular import runner as tabular_runner

log = logging.getLogger("engine.evals.runner")
BOT_TIMEOUT_S = 60
MAX_CONCURRENCY = 4


class RunRequestError(Exception):
    """A run cannot start (reported as a clean HTTP error)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


# What differs per bot type: the run-name prefix, the judge prompt file and the function that executes the run.
_PROFILES = {
    "rag": ("RAG", "judge", None),  # executed by execute_run below
    "conversational": ("CONV", "judge_conversation", conversation_runner.execute_run),
    "classifier": ("ML", None, tabular_runner.execute_run),  # exact computations: no judge prompt, no LangSmith, no OpenAI key
}


def run_name(bot_name: str, now: datetime, prefix: str = "RAG") -> str:
    compact = re.sub(r"\s+", "", bot_name)
    return f"{prefix}_{compact}_{now:%Y%m%d_%H%M%S}"


def _case_input(case: dict) -> CaseInput:
    return CaseInput(case_id=case["id"], question=case["question"], expected_answer=case.get("expectedAnswer", ""),
                     expected_sources=case.get("expectedSources") or [], expected_context=case.get("expectedContext", ""))


def call_bot(url: str, question: str, post: Callable = httpx.post) -> BotOutput:
    """POST one question to the bot under test (a black box). Failures become BotOutput.error, never exceptions."""
    started = time.perf_counter()
    out = BotOutput(bot_url=url)
    try:
        resp = post(url, json={"message": question, "history": [], "includeContext": True}, timeout=BOT_TIMEOUT_S)
        out.latency_ms = int((time.perf_counter() - started) * 1000)
        if resp.status_code != 200:
            detail = ""
            try:
                detail = str(resp.json().get("detail", ""))[:150]
            except Exception:  # noqa: BLE001
                pass
            out.error = f"HTTP {resp.status_code} {detail}".strip()
            return out
        data = resp.json()
        out.answer = str(data.get("content", ""))
        out.refused = bool(data.get("refused", False))
        out.citations = data.get("citations") or []
        out.retrieved = data.get("retrieved") or []
        out.context = data.get("context") or []
        out.has_retrieval = isinstance(data.get("retrieved"), list)  # an empty list still means "retrieval ran"
    except Exception as exc:  # noqa: BLE001 - timeouts, DNS, bad JSON ...
        out.latency_ms = int((time.perf_counter() - started) * 1000)
        out.error = f"{type(exc).__name__}: {str(exc)[:150]}"
    return out


class Scorer:
    """Runs all checks for a case ONCE (one judge call), then serves each LangSmith evaluator from the cache."""

    def __init__(self, cases: list[dict], thresholds: dict[str, dict], llm: JsonLLM | None, judge_prompt: str | None = None) -> None:
        self.cases = {c["id"]: c for c in cases}
        self.thresholds, self.llm, self.judge_prompt = thresholds, llm, judge_prompt
        self.outputs: dict[str, BotOutput] = {}
        self._results: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._case_locks: dict[str, threading.Lock] = {}

    def record(self, case_id: str, out: BotOutput) -> None:
        self.outputs[case_id] = out

    def results(self, case_id: str) -> dict[str, dict]:
        with self._lock:
            lock = self._case_locks.setdefault(case_id, threading.Lock())
        with lock:
            if case_id not in self._results:
                out = self.outputs.get(case_id) or BotOutput(error="The case was not executed.")
                self._results[case_id] = evaluate_case(_case_input(self.cases[case_id]), out, self.thresholds, self.llm, self.judge_prompt)
            return self._results[case_id]


def build_actual(out: BotOutput, case: CaseInput | None = None) -> dict:
    """The frontend `RagActual` (plus a few optional extras)."""
    actual = {
        "botType": "rag", "answer": out.answer, "refused": out.refused,
        "citations": [{"document": c.get("document", ""), "page": c.get("page"), "policyId": c.get("policyId"),
                       "section": c.get("section"), "score": c.get("score")} for c in out.citations],
        "retrievedChunks": [{"document": b.get("document", ""), "page": b.get("page"), "text": b.get("text", "")}
                            for b in out.context],
    }
    if out.error:
        actual["error"] = out.error
    if case is not None and out.has_retrieval:  # the ranking behind the retrieval metrics (relevance is unknown for unanswerable cases)
        flags = None if case.out_of_scope else retrieval_metrics.relevance_flags(case, out.retrieved)
        actual["retrieval"] = retrieval_metrics.retrieval_record(out.retrieved, flags, out.context)
    return actual


def execute_run(pool, *, run_id: uuid.UUID, bot: dict, test_set: dict, definitions: list[dict], settings: Settings,
                backend: EvalBackend, llm: JsonLLM, name: str, post: Callable = httpx.post) -> None:
    """Runs in a background thread. Any failure marks the run 'failed' with a short message."""
    started = time.perf_counter()
    cases = test_set["cases"]
    thresholds = {d["check_id"]: d for d in definitions}
    scorer: Scorer | None = None
    done, done_lock = [0], threading.Lock()

    def target(inputs: dict) -> dict:
        assert scorer is not None
        out = call_bot(bot["bot_url"], inputs["question"], post)
        scorer.record(inputs["caseId"], out)
        with done_lock:
            done[0] += 1
            n = done[0]
        try:
            with pool.connection() as conn:
                store.update_progress(conn, run_id, n)
        except Exception:  # noqa: BLE001 - progress is cosmetic
            log.warning("Could not update run progress")
        return out.to_dict()

    def make_evaluator(check_id: str):
        def evaluator(inputs: dict, outputs: dict) -> dict:
            assert scorer is not None
            if inputs["caseId"] not in scorer.outputs and outputs:
                scorer.record(inputs["caseId"], BotOutput.from_dict(outputs))
            res = scorer.results(inputs["caseId"])[check_id]
            # retrieval metrics report their own 0..1 score; other checks 1 / 0; not applicable: no score
            score = res.get("score") if res.get("score") is not None else {"pass": 1, "fail": 0, "error": 0}.get(res["verdict"])
            return {"key": check_id, "score": score, "comment": res["reason"]}
        evaluator.__name__ = check_id
        return evaluator

    try:
        # Fetch the eval prompt at RUN time (from evals/prompts/judge.txt) and note which wording scored this run.
        judge_prompt = prompts.load("judge")
        prompt_version = prompts.prompt_version("judge")
        scorer = Scorer(cases, thresholds, llm, judge_prompt)
        examples = [{"inputs": {"question": c["question"], "caseId": c["id"]},
                     "outputs": {"expectedAnswer": c.get("expectedAnswer", ""),
                                 "expectedSources": c.get("expectedSources") or [],
                                 "outOfScope": not c.get("expectedSources")}} for c in cases]
        short = (test_set.get("checksum") or "draft")[:8]
        url = backend.run(
            dataset_name=f"{test_set['name']}-v{test_set['version']}-{short}", examples=examples, target=target,
            evaluators=[make_evaluator(d["check_id"]) for d in definitions], experiment_prefix=name,
            max_concurrency=MAX_CONCURRENCY,
            metadata={"bot": bot["bot_name"], "testSet": test_set["name"], "version": test_set["version"],
                      "judgeModel": settings.judge_model, "judgePromptVersion": prompt_version},
        )

        case_results = []
        for c in cases:
            res = scorer.results(c["id"])
            out = scorer.outputs.get(c["id"]) or BotOutput(error="The case was not executed.")
            case_results.append({
                "caseId": c["id"], "testCase": c, "actual": build_actual(out, _case_input(c)), "latencyMs": out.latency_ms,
                "checks": [{"checkId": d["check_id"], **res[d["check_id"]]} for d in definitions],
            })
        agg = aggregate_run(definitions, case_results)
        with pool.connection() as conn:
            store.save_case_results(conn, run_id, case_results)
            store.finish_run(conn, run_id, agg, duration_sec=max(1, round(time.perf_counter() - started)), experiment_url=url)
    except Exception as exc:  # noqa: BLE001
        log.exception("Run %s failed", run_id)
        message = f"{type(exc).__name__}: {str(exc)[:300]}"
        try:
            with pool.connection() as conn:
                store.fail_run(conn, run_id, message)
        except Exception:  # noqa: BLE001
            log.exception("Could not record the failure of run %s", run_id)


def start_run(pool, settings: Settings, bot_id: str, test_set_id: str, *, backend_factory: Callable[[Settings], EvalBackend],
              llm_factory: Callable[[Settings], JsonLLM], post: Callable = httpx.post, background: bool = True,
              now: Callable[[], datetime] = datetime.now, get: Callable = httpx.get) -> tuple[str, str]:
    """Validate, create the run row and start the background execution. Returns (run_id, name)."""
    if not str(bot_id).isdigit():
        raise RunRequestError(404, "Bot not found")
    try:
        set_uuid = uuid.UUID(test_set_id)
    except ValueError:
        raise RunRequestError(404, "Test set not found") from None

    with pool.connection() as conn:
        bot = store.get_bot(conn, int(bot_id))
        if bot is None:
            raise RunRequestError(404, "Bot not found")
        if bot["bot_type"] not in _PROFILES:
            raise RunRequestError(400, "Only RAG, conversational and classifier bots can be run for now. Other bot types are coming soon.")
        prefix, judge_prompt_name, executor = _PROFILES[bot["bot_type"]]
        if judge_prompt_name is not None:  # judged runs need the eval services; a classifier run needs none of them
            if not settings.langsmith_api_key:
                raise RunRequestError(503, "LANGSMITH_API_KEY is not set on the Engine, so runs are disabled.")
            if not settings.openai_api_key:
                raise RunRequestError(503, "OPENAI_API_KEY is not set on the Engine, so runs are disabled.")
            try:  # fail up front, not halfway through a run
                prompts.load(judge_prompt_name)
            except prompts.PromptError as exc:
                raise RunRequestError(500, str(exc)) from None
        if not bot["bot_url"]:
            raise RunRequestError(400, "This bot has no endpoint URL yet. Set bots.bot_url first.")
        test_set = store.get_test_set(conn, set_uuid)
        if test_set is None:
            raise RunRequestError(404, "Test set not found")
        if test_set["bot_type"] != bot["bot_type"]:
            raise RunRequestError(400, "A test set can only run against bots of its own type.")
        if test_set["status"] != "published":
            raise RunRequestError(409, "Only published test sets can be run.")
        if not test_set["cases"]:
            raise RunRequestError(409, "This test set has no cases.")
        # latency is reported (p50 / p95) but is not a check, whatever an older database still lists
        definitions = [d for d in store.get_check_definitions(conn, bot["bot_type_id"]) if d["check_id"] not in INFORMATIONAL_CHECKS]
        if not definitions:
            raise RunRequestError(500, "No check definitions are configured for this bot type.")

        if bot["bot_type"] == "classifier":
            try:  # a classifier set is ONE dataset case; its datasets must still be the ones the case recorded
                tabular_datasets.resolve_case(test_set["cases"][0])
            except tabular_datasets.DatasetError as exc:
                raise RunRequestError(409, str(exc)) from None

        name = run_name(bot["bot_name"], now(), prefix)
        suffix = 2
        while store.run_name_exists(conn, name if suffix == 2 else f"{name}_{suffix - 1}"):
            suffix += 1
        name = name if suffix == 2 else f"{name}_{suffix - 1}"
        judged = judge_prompt_name is not None
        run_id = store.create_run(conn, name=name, bot=bot, test_set=test_set,
                                  total=len(test_set["cases"]) if judged else tabular_runner.PROGRESS_STEPS,
                                  judge_model=settings.judge_model if judged else None)

    args = dict(run_id=run_id, bot=bot, test_set=test_set, definitions=definitions, settings=settings, name=name, post=post)
    if judged:
        args.update(backend=backend_factory(settings), llm=llm_factory(settings))
    else:
        args["get"] = get
    run = executor or execute_run
    if background:
        threading.Thread(target=run, args=(pool,), kwargs=args, daemon=True, name=f"run-{name}").start()
    else:
        run(pool, **args)
    return str(run_id), name
