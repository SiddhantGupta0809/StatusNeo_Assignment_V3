"""Plain-language findings: deterministic templates over the computed numbers (no LLM). One sentence per check and, for a failure, why."""
from __future__ import annotations

PLAIN = {"auc": "AUC", "f1": "F1", "accuracy": "Accuracy"}


def _n(x: float) -> str:
    return f"{x:.3f}"


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _ci(m: dict) -> str:
    return f"95% CI {_n(m['lower'])} to {_n(m['upper'])}"


def _metric(check: dict, report: dict) -> str:
    m = report["performance"][check["checkId"]]
    name = PLAIN[check["checkId"]]
    head = f"{name} {_n(m['estimate'])} ({_ci(m)})"
    if check["status"] == "pass":
        return f"{head} meets the {check['threshold']:g} threshold (the lower bound counts)."
    text = f"{head} fails the {check['threshold']:g} threshold: the lower bound {_n(m['lower'])} is below it"
    if m["estimate"] >= check["threshold"]:
        text += ", although the point estimate alone would pass: the result is not certain enough to meet the threshold"
    if check["checkId"] == "f1":
        pos = report["classMetrics"][1]
        text += f". For {pos['label']}, precision is {_pct(pos['precision'])} and recall {_pct(pos['recall'])}"
    if check["checkId"] == "auc":
        text += f". A random {report['settings']['positiveLabel']} case is ranked above a random other case only {_pct(m['estimate'])} of the time"
    return text + "."


def _calibration(check: dict, report: dict) -> str:
    cal = report["calibration"]
    head = f"Calibration error (ECE) {_n(cal['ece']['estimate'])} ({_ci(cal['ece'])}), Brier score {_n(cal['brier'])}"
    if check["status"] == "pass":
        return f"{head}, is within the {check['threshold']:g} limit (the upper bound counts)."
    worst = max((b for b in cal["bins"] if b["count"]), key=lambda b: b["count"] * abs(b["observedRate"] - b["meanPredicted"]))
    direction = "over-confident" if worst["meanPredicted"] > worst["observedRate"] else "under-confident"
    return (f"{head}, exceeds the {check['threshold']:g} limit (the upper bound {_n(cal['ece']['upper'])} is above it). The largest miss is the "
            f"{worst['lower']:.1f} to {worst['upper']:.1f} band ({worst['count']} rows): the model says {_pct(worst['meanPredicted'])} on average but "
            f"{_pct(worst['observedRate'])} really are {report['settings']['positiveLabel']} ({direction}).")


def _not_assessed(check_name: str, report: dict) -> str:
    declared = report["fairness"]["declared"]
    if not declared:
        return f"{check_name} was not assessed: no sensitive attribute was declared for this test set, so fairness is not applicable."
    return (f"{check_name} was not assessed: none of the declared attributes ({', '.join(declared)}) has two groups with at least "
            f"{report['settings']['minGroupRows']} rows and {report['settings']['minGroupPositives']} true positives.")


def _fairness(check: dict, report: dict) -> str:
    kind = "ratio" if check["checkId"] == "selection_rate_ratio" else "gap"
    label = "Selection-rate ratio" if kind == "ratio" else "Equal-opportunity gap"
    if check["status"] == "not_applicable":
        return _not_assessed(label, report)
    attr = next(a for a in report["fairness"]["attributes"] if a["attribute"] == report["fairness"]["worst"][kind])
    rated = [g for g in attr["groups"] if g["assessed"]]
    pos = report["settings"]["positiveLabel"]
    if kind == "ratio":
        lo, hi = min(rated, key=lambda g: g["selectionRate"]), max(rated, key=lambda g: g["selectionRate"])
        detail = (f"rows with {attr['attribute']}={lo['group']} are predicted {pos} {_pct(lo['selectionRate'])} of the time "
                  f"versus {_pct(hi['selectionRate'])} for {attr['attribute']}={hi['group']}")
    else:
        lo, hi = min(rated, key=lambda g: g["tpr"]), max(rated, key=lambda g: g["tpr"])
        detail = (f"the model finds {_pct(lo['tpr'])} of true {pos} cases with {attr['attribute']}={lo['group']} "
                  f"versus {_pct(hi['tpr'])} with {attr['attribute']}={hi['group']}")
    m = attr[kind]
    head = f"{label} for {attr['attribute']} is {_n(m['estimate'])} ({_ci(m)})"
    word = "at least" if check["comparator"] == "gte" else "at most"
    if check["status"] == "pass":
        return f"{head}: {detail}. It meets the threshold ({word} {check['threshold']:g})."
    bound = "lower" if check["comparator"] == "gte" else "upper"
    return f"{head}: {detail}. Threshold {word} {check['threshold']:g}; the {bound} bound {_n(m[bound])} does not meet it."


def _drift(check: dict, report: dict) -> str:
    drift = report["drift"]
    top = drift["features"][0]
    moved = max(top["bins"], key=lambda b: abs(b["current"] - b["reference"]))
    verb = "rose" if moved["current"] > moved["reference"] else "fell"
    detail = f"the share in `{moved['label']}` {verb} from {_pct(moved['reference'])} to {_pct(moved['current'])}"
    moderate = [f["feature"] for f in drift["features"][1:] if f["reading"] == "moderate"]
    extra = f" Moderate shifts (0.10 to 0.25) are also seen in: {', '.join(moderate)}." if moderate else ""
    if check["status"] == "pass":
        return f"Drift is within the {check['threshold']:g} limit: the largest shift is `{top['feature']}` (PSI {_n(top['psi'])}, {top['reading']}): {detail}.{extra}"
    significant = [f["feature"] for f in drift["features"][1:] if f["reading"] == "significant"]
    more = f" Also significant: {', '.join(significant)}." if significant else ""
    return f"Drift: the largest shift is `{top['feature']}` (PSI {_n(top['psi'])}, {top['reading']}, limit {check['threshold']:g}): {detail}.{more}{extra}"


_BUILDERS = {"auc": _metric, "f1": _metric, "accuracy": _metric, "calibration_ece": _calibration,
             "selection_rate_ratio": _fairness, "equal_opportunity_gap": _fairness, "drift_psi": _drift}


def build_findings(checks: list[dict], report: dict) -> list[dict]:
    """[{checkId, status, text}] in check order. A check that errored says so; every sentence carries its numbers."""
    out = []
    for c in checks:
        if c["status"] == "error":
            text = f"{c['label']} could not be computed: {report.get('error') or 'the model could not be scored'}. It counts as a failure."
        else:
            text = _BUILDERS[c["checkId"]](c, report)
        out.append({"checkId": c["checkId"], "status": c["status"], "text": text})
    return out
