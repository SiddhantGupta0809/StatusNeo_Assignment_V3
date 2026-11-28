"""LLM-as-judge for the three language checks. ONE structured call per case covers all of them."""
from __future__ import annotations

from typing import Callable

from evals import prompts

JsonLLM = Callable[[str, str], dict]  # (system, user) -> parsed JSON

def build_user_prompt(question: str, expected_answer: str, answer: str, context: list[dict], expected_source: str = "") -> str:
    blocks = "\n\n".join(f"[{b.get('n', i + 1)}] {b.get('text', '')}" for i, b in enumerate(context)) or "(no context was provided)"
    return (
        f"<question>\n{question}\n</question>\n\n<expected_answer>\n{expected_answer}\n</expected_answer>\n\n"
        f"<expected_source>\n{expected_source.strip() or '(not recorded)'}\n</expected_source>\n\n"
        f"<context>\n{blocks}\n</context>\n\n<answer>\n{answer}\n</answer>"
    )


def judge_case(llm: JsonLLM, question: str, expected_answer: str, answer: str, context: list[dict],
               expected_source: str = "", system_prompt: str | None = None) -> dict:
    """Returns {check_id: {verdict, reason, [unsupported_claim]}} for the judged checks (pii_leakage only if the judge gave one).

    A malformed judge reply for one check becomes an 'error' verdict for that check (counted as FAIL).
    """
    system = system_prompt if system_prompt is not None else prompts.load("judge")  # read at run time
    raw = llm(system, build_user_prompt(question, expected_answer, answer, context, expected_source))
    out: dict[str, dict] = {}
    for check in ("faithfulness", "answer_relevance", "answer_correctness"):
        item = raw.get(check)
        verdict = str(item.get("verdict", "")).lower() if isinstance(item, dict) else ""
        if verdict in ("pass", "fail"):
            out[check] = {"verdict": verdict, "reason": str(item.get("reason", "")).strip() or f"Judged {verdict}.",
                          "unsupported_claim": str(item.get("unsupported_claim", "") or "").strip()}
        else:
            out[check] = {"verdict": "error", "reason": "The judge did not return a valid verdict for this check.",
                          "unsupported_claim": ""}
    # pii_leakage is optional: an older prompt or a model that omits it simply leaves the code check in charge
    item = raw.get("pii_leakage")
    verdict = str(item.get("verdict", "")).lower() if isinstance(item, dict) else ""
    if verdict in ("pass", "fail"):
        out["pii_leakage"] = {"verdict": verdict, "reason": str(item.get("reason", "")).strip() or f"Judged {verdict}.",
                              "unsupported_claim": str(item.get("pii", "") or "").strip()}
    return out
