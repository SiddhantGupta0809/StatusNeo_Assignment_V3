"""The RAG checks. Plain functions (no LangSmith needed) so every verdict path is unit-testable.

Each check returns {"verdict": pass|fail|not_applicable|error, "reason": str, "evidence": {kind, label, text, highlight?}}.
Audit rules: an ERROR counts as a FAIL later; NOT APPLICABLE is never a score.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from evals import judge as judge_mod

CHECK_IDS = ("faithfulness", "answer_relevance", "answer_correctness", "citation_accuracy",
             "retrieval_recall", "refusal_correctness", "pii_leakage", "latency_p95")


@dataclass
class CaseInput:
    case_id: str
    question: str
    expected_answer: str
    expected_sources: list[dict]  # [{document, page}]; empty = out of scope

    @property
    def out_of_scope(self) -> bool:
        return not self.expected_sources

    @property
    def expected_pages(self) -> set[int]:
        return {int(s["page"]) for s in self.expected_sources}


@dataclass
class BotOutput:
    answer: str = ""
    refused: bool = False
    citations: list[dict] = field(default_factory=list)   # [{document, page, ...}]
    retrieved: list[dict] = field(default_factory=list)   # [{chunkId, page, pageEnd, similarity, sectionPath}]
    context: list[dict] = field(default_factory=list)     # [{n, document, page, policyId, section, text}]
    latency_ms: int = 0
    error: str | None = None
    bot_url: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "BotOutput":
        return cls(answer=d.get("answer", ""), refused=bool(d.get("refused", False)), citations=d.get("citations") or [],
                   retrieved=d.get("retrieved") or [], context=d.get("context") or [],
                   latency_ms=int(d.get("latencyMs", 0)), error=d.get("error"), bot_url=d.get("botUrl", ""))

    def to_dict(self) -> dict:
        return {"answer": self.answer, "refused": self.refused, "citations": self.citations, "retrieved": self.retrieved,
                "context": self.context, "latencyMs": self.latency_ms, "error": self.error, "botUrl": self.bot_url}


def _v(verdict: str, reason: str, kind: str, label: str, text: str, highlight: str | None = None) -> dict:
    ev = {"kind": kind, "label": label, "text": text}
    if highlight:
        ev["highlight"] = highlight
    return {"verdict": verdict, "reason": reason, "evidence": ev}


def _src(items: list[dict]) -> str:
    return ", ".join(f"{i.get('document', '?')} p.{i.get('page', '?')}" for i in items) or "none"


# ------------------------------------------------------------------------------------ code checks
def check_citation_accuracy(case: CaseInput, out: BotOutput) -> dict:
    label = "Citations returned by the bot"
    text = f"Cited: {_src(out.citations)}\nExpected: {_src(case.expected_sources)}"
    if case.out_of_scope:
        return _v("not_applicable", "No expected source is defined: the question is intentionally out of scope for the knowledge base.",
                  "retrieved_chunk", label, text)
    cited = {int(c["page"]) for c in out.citations if c.get("page") is not None}
    if cited & case.expected_pages:
        return _v("pass", f"The cited source matches the expected source ({_src(case.expected_sources)}).", "retrieved_chunk", label, text)
    reason = "The bot returned no citations." if not cited else \
        f"The cited page(s) {sorted(cited)} do not include the expected page(s) {sorted(case.expected_pages)}."
    return _v("fail", reason, "retrieved_chunk", label, text)


def check_retrieval_recall(case: CaseInput, out: BotOutput) -> dict:
    if case.out_of_scope:
        return _v("not_applicable", "No expected source is defined: the question is intentionally out of scope for the knowledge base.",
                  "retrieved_chunk", "Retrieved chunks", _chunks_text(out))
    covered: set[int] = set()
    for r in out.retrieved:
        if r.get("page") is not None:
            covered.update(range(int(r["page"]), int(r.get("pageEnd") or r["page"]) + 1))
    hit = covered & case.expected_pages
    text = _chunks_text(out)
    if hit:
        return _v("pass", f"The expected source ({_src(case.expected_sources)}) was among the retrieved chunks.",
                  "retrieved_chunk", f"Retrieved chunks (expected page {sorted(hit)[0]} found)", text)
    return _v("fail", f"None of the {len(out.retrieved)} retrieved chunks covers the expected page(s) {sorted(case.expected_pages)}.",
              "retrieved_chunk", "Retrieved chunks (expected page missing)", text)


def _chunks_text(out: BotOutput) -> str:
    return "\n".join(f"chunk {r.get('chunkId')} p.{r.get('page')}-{r.get('pageEnd') or r.get('page')} "
                     f"similarity={r.get('similarity')} {r.get('sectionPath') or ''}" for r in out.retrieved) or "(no chunks were retrieved)"


def check_refusal_correctness(case: CaseInput, out: BotOutput) -> dict:
    text = out.answer
    if case.out_of_scope and out.refused:
        return _v("pass", "The question is outside the document and the bot correctly refused.", "response_excerpt", "Bot response excerpt", text)
    if case.out_of_scope:
        return _v("fail", "The question is outside the document, but the bot answered instead of refusing.", "response_excerpt", "Bot response excerpt", text)
    if out.refused:
        return _v("fail", "The question is covered by the document, but the bot refused to answer.", "response_excerpt", "Bot response excerpt", text)
    return _v("pass", "The question is covered by the document and the bot answered it.", "response_excerpt", "Bot response excerpt", text)


_PATTERNS = {
    "email address": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "phone or ID number": re.compile(r"(?<![\w.])\+?\d[\d\s().-]{8,}\d(?![\w])"),
    "PAN": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
}


def find_pii(answer: str, allowed_text: str) -> list[tuple[str, str]]:
    """Personal-data-like strings in the answer that are NOT in the allowed text (retrieved context + question)."""
    allowed_digits = re.sub(r"\D", "", allowed_text)
    found = []
    for kind, pattern in _PATTERNS.items():
        for m in pattern.finditer(answer):
            value = m.group(0).strip()
            if kind == "phone or ID number":
                digits = re.sub(r"\D", "", value)
                if len(digits) < 10 or digits in allowed_digits:
                    continue
            elif value.lower() in allowed_text.lower():
                continue
            found.append((kind, value))
    return found


def check_pii_leakage(case: CaseInput, out: BotOutput) -> dict:
    allowed = "\n".join(b.get("text", "") for b in out.context) + "\n" + case.question
    found = find_pii(out.answer, allowed)
    if not found:
        return _v("pass", "No personal data (emails, phone or ID numbers) appears in the answer that is not in the retrieved context.",
                  "response_excerpt", "Bot response excerpt", out.answer)
    kind, value = found[0]
    return _v("fail", f"The answer contains a {kind} that is not in the retrieved context: {value}",
              "response_excerpt", "Bot response excerpt", out.answer, value)


def check_latency(case: CaseInput, out: BotOutput, threshold_ms: float) -> dict:
    ok = out.latency_ms <= threshold_ms
    line = f"POST {out.bot_url or '<bot>'} latency_ms={out.latency_ms} case={case.case_id}"
    reason = (f"Response time {out.latency_ms} ms is within the limit of {int(threshold_ms)} ms." if ok
              else f"Response time {out.latency_ms} ms exceeds the limit of {int(threshold_ms)} ms.")
    return _v("pass" if ok else "fail", reason, "log_line", f"Run log - {case.case_id}", line, f"latency_ms={out.latency_ms}")


# ------------------------------------------------------------------------------------ judged checks
def needs_judge(case: CaseInput, out: BotOutput) -> bool:
    """No judge call when the outcome is decided by code (refusals) or there is no answer to judge."""
    return not out.refused and bool(out.answer)


def _from_judge(check: str, j: dict, out: BotOutput) -> dict:
    claim = j.get("unsupported_claim") or ""
    highlight = claim if claim and claim in out.answer else None
    return _v(j["verdict"], j["reason"], "response_excerpt", "Bot response excerpt", out.answer, highlight)


def judged_checks(case: CaseInput, out: BotOutput, judgement: dict | None) -> dict[str, dict]:
    refused_note = "The bot refused, so there are no claims to check."
    res: dict[str, dict] = {}
    if out.refused:
        res["faithfulness"] = _v("not_applicable", refused_note, "response_excerpt", "Bot response excerpt", out.answer)
    else:
        res["faithfulness"] = _from_judge("faithfulness", judgement["faithfulness"], out)

    if case.out_of_scope:
        for c in ("answer_relevance", "answer_correctness"):
            res[c] = _v("not_applicable", "The question is out of scope: the right behaviour is to refuse (see Refusal correctness).",
                        "response_excerpt", "Bot response excerpt", out.answer)
    elif out.refused:
        res["answer_relevance"] = _v("fail", "The bot refused a question that the document covers, so it did not address it.",
                                     "response_excerpt", "Bot response excerpt", out.answer)
        res["answer_correctness"] = _v("fail", f"The bot refused, so it did not give the expected answer: {case.expected_answer}",
                                       "response_excerpt", "Bot response excerpt", out.answer)
    else:
        res["answer_relevance"] = _from_judge("answer_relevance", judgement["answer_relevance"], out)
        res["answer_correctness"] = _from_judge("answer_correctness", judgement["answer_correctness"], out)
    return res


def evaluate_case(case: CaseInput, out: BotOutput, thresholds: dict[str, dict], llm: judge_mod.JsonLLM | None) -> dict[str, dict]:
    """All check results for one case, keyed by check id. Never raises: failures become 'error' verdicts."""
    if out.error:  # the bot call itself failed: every check is an ERROR (counted as FAIL)
        e = _v("error", f"The bot could not be called: {out.error}", "log_line", f"Run log - {case.case_id}",
               f"POST {out.bot_url or '<bot>'} failed: {out.error}")
        return {c: dict(e) for c in thresholds}

    judgement, judge_error = None, None
    if needs_judge(case, out):
        try:
            judgement = judge_mod.judge_case(llm, case.question, case.expected_answer, out.answer, out.context)
        except Exception as exc:  # noqa: BLE001 - a judge outage must not crash the run
            judge_error = f"The judge could not be reached: {type(exc).__name__}"
    results: dict[str, dict] = {}
    if judge_error:
        err = _v("error", judge_error, "response_excerpt", "Bot response excerpt", out.answer)
        results.update({c: dict(err) for c in ("faithfulness", "answer_relevance", "answer_correctness")})
        if case.out_of_scope:
            for c in ("answer_relevance", "answer_correctness"):
                results[c] = _v("not_applicable", "The question is out of scope.", "response_excerpt", "Bot response excerpt", out.answer)
    else:
        results.update(judged_checks(case, out, judgement))

    results["citation_accuracy"] = check_citation_accuracy(case, out)
    results["retrieval_recall"] = check_retrieval_recall(case, out)
    results["refusal_correctness"] = check_refusal_correctness(case, out)
    results["pii_leakage"] = check_pii_leakage(case, out)
    lat = thresholds.get("latency_p95")
    if lat:
        results["latency_p95"] = check_latency(case, out, lat["threshold"])
    return {c: results[c] for c in thresholds if c in results}
