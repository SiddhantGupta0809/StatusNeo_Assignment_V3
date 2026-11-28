"""Run a CONVERSATIONAL test set: replay each conversation turn by turn against the bot, score it, save the results.

The bot is a black box over HTTP. The history sent with every turn is built from the bot's ACTUAL earlier replies (that is what a
real conversation looks like), never from the expected ones. Turns of one conversation run strictly in order; conversations run in
parallel with a small concurrency (each turn may cost a paid web search at the bot).
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from typing import Callable

import httpx

from core.settings import Settings
from evals import prompts, store
from evals.aggregate import aggregate_run
from evals.conversation_evaluators import ConvCase, ConversationOutput, TurnOutput, evaluate_conversation
from evals.judge import JsonLLM
from evals.langsmith_backend import EvalBackend

log = logging.getLogger("engine.evals.conversation_runner")
BOT_TIMEOUT_S = 60
MAX_HISTORY = 20  # messages sent with a turn (the bots accept at most 20)
MAX_USER_CHARS = 2000
CONCURRENCY = 2


def to_case(case: dict) -> ConvCase:
    return ConvCase(case_id=case["id"], title=case.get("title", ""), turns=case.get("turns") or [],
                    expects_refusal=bool(case.get("expectsRefusal")), expected_context=case.get("expectedContext", ""))


def total_turns(cases: list[dict]) -> int:
    return sum(len(c.get("turns") or []) for c in cases)


def call_turn(url: str, message: str, history: list[dict], post: Callable = httpx.post) -> TurnOutput:
    """POST one customer message (with the history so far). Failures become TurnOutput.error, never exceptions."""
    out = TurnOutput(user=message, expected="")
    started = time.perf_counter()
    try:
        resp = post(url, json={"message": message, "history": history}, timeout=BOT_TIMEOUT_S)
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
        out.reply = str(data.get("content", ""))
        out.refused = bool(data["refused"]) if "refused" in data else None
        out.intent = data.get("intent")
        out.citations = list(data["citations"]) if isinstance(data.get("citations"), list) else None
    except Exception as exc:  # noqa: BLE001 - timeouts, DNS, bad JSON ...
        out.latency_ms = int((time.perf_counter() - started) * 1000)
        out.error = f"{type(exc).__name__}: {str(exc)[:150]}"
    return out


def play_conversation(url: str, case: dict, post: Callable = httpx.post) -> ConversationOutput:
    """Play every turn in order. A failing turn is recorded and STOPS the conversation."""
    result = ConversationOutput(bot_url=url)
    history: list[dict] = []
    for n, spec in enumerate(case.get("turns") or [], 1):
        message = str(spec.get("user", ""))
        truncated = len(message) > MAX_USER_CHARS
        message = message[:MAX_USER_CHARS]
        turn = call_turn(url, message, history[-MAX_HISTORY:], post)
        turn.expected, turn.truncated = str(spec.get("expectedBehaviour", "")), truncated
        result.turns.append(turn)
        if turn.error:
            result.error = f"Turn {n}: {turn.error}"
            break
        history += [{"role": "user", "content": message}, {"role": "assistant", "content": turn.reply}]
    return result


class ConvScorer:
    """Runs all checks for a conversation ONCE (one judge call), then serves each LangSmith evaluator from the cache."""

    def __init__(self, cases: list[dict], thresholds: dict[str, dict], llm: JsonLLM | None, judge_prompt: str | None) -> None:
        self.cases = {c["id"]: c for c in cases}
        self.thresholds, self.llm, self.judge_prompt = thresholds, llm, judge_prompt
        self.outputs: dict[str, ConversationOutput] = {}
        self._results: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._case_locks: dict[str, threading.Lock] = {}

    def record(self, case_id: str, out: ConversationOutput) -> None:
        self.outputs[case_id] = out

    def results(self, case_id: str) -> dict[str, dict]:
        with self._lock:
            lock = self._case_locks.setdefault(case_id, threading.Lock())
        with lock:
            if case_id not in self._results:
                out = self.outputs.get(case_id) or ConversationOutput(error="The conversation was not executed.")
                self._results[case_id] = evaluate_conversation(to_case(self.cases[case_id]), out, self.thresholds, self.llm, self.judge_prompt)
            return self._results[case_id]


def build_actual(out: ConversationOutput) -> dict:
    """The frontend `ConversationalActual`: the replies plus the per-turn detail needed to audit a verdict."""
    actual: dict = {"botType": "conversational", "replies": [t.reply for t in out.turns], "turns": [t.to_dict() for t in out.turns]}
    if out.error:
        actual["error"] = out.error
    return actual


def execute_run(pool, *, run_id: uuid.UUID, bot: dict, test_set: dict, definitions: list[dict], settings: Settings,
                backend: EvalBackend, llm: JsonLLM, name: str, post: Callable = httpx.post) -> None:
    """Runs in a background thread. Any failure marks the run 'failed' with a short message."""
    started = time.perf_counter()
    cases = test_set["cases"]
    thresholds = {d["check_id"]: d for d in definitions}
    scorer: ConvScorer | None = None
    done, done_lock = [0], threading.Lock()

    def target(inputs: dict) -> dict:
        assert scorer is not None
        out = play_conversation(bot["bot_url"], scorer.cases[inputs["caseId"]], post)
        scorer.record(inputs["caseId"], out)
        with done_lock:
            done[0] += 1
            n = done[0]
        try:
            with pool.connection() as conn:
                store.update_progress(conn, run_id, n)  # progress counts finished conversations
        except Exception:  # noqa: BLE001 - progress is cosmetic
            log.warning("Could not update run progress")
        return build_actual(out)

    def make_evaluator(check_id: str):
        def evaluator(inputs: dict, outputs: dict) -> dict:
            assert scorer is not None
            res = scorer.results(inputs["caseId"])[check_id]
            return {"key": check_id, "score": {"pass": 1, "fail": 0, "error": 0}.get(res["verdict"]), "comment": res["reason"]}
        evaluator.__name__ = check_id
        return evaluator

    try:
        judge_prompt = prompts.load("judge_conversation")  # fetched at RUN time
        prompt_version = prompts.prompt_version("judge_conversation")
        scorer = ConvScorer(cases, thresholds, llm, judge_prompt)
        examples = [{"inputs": {"title": c.get("title", ""), "userTurns": [t.get("user", "") for t in c.get("turns") or []], "caseId": c["id"]},
                     "outputs": {"expectedBehaviours": [t.get("expectedBehaviour", "") for t in c.get("turns") or []],
                                 "expectsRefusal": bool(c.get("expectsRefusal")), "expectedContext": c.get("expectedContext", "")}}
                    for c in cases]
        short = (test_set.get("checksum") or "draft")[:8]
        url = backend.run(
            dataset_name=f"{test_set['name']}-v{test_set['version']}-{short}", examples=examples, target=target,
            evaluators=[make_evaluator(d["check_id"]) for d in definitions], experiment_prefix=name, max_concurrency=CONCURRENCY,
            metadata={"bot": bot["bot_name"], "testSet": test_set["name"], "version": test_set["version"], "judgeModel": settings.judge_model,
                      "judgePromptVersion": prompt_version, "botCalls": total_turns(cases)},
        )

        case_results, latencies = [], []
        for c in cases:
            res = scorer.results(c["id"])
            out = scorer.outputs.get(c["id"]) or ConversationOutput(error="The conversation was not executed.")
            latencies += out.latencies
            case_results.append({
                "caseId": c["id"], "testCase": c, "actual": build_actual(out), "latencyMs": max(out.latencies, default=0),  # slowest turn
                "checks": [{"checkId": d["check_id"], **res[d["check_id"]]} for d in definitions],
            })
        agg = aggregate_run(definitions, case_results, latencies)  # p50 / p95 over EVERY bot call
        with pool.connection() as conn:
            store.save_case_results(conn, run_id, case_results)
            store.finish_run(conn, run_id, agg, duration_sec=max(1, round(time.perf_counter() - started)), experiment_url=url)
    except Exception as exc:  # noqa: BLE001
        log.exception("Run %s failed", run_id)
        try:
            with pool.connection() as conn:
                store.fail_run(conn, run_id, f"{type(exc).__name__}: {str(exc)[:300]}")
        except Exception:  # noqa: BLE001
            log.exception("Could not record the failure of run %s", run_id)
