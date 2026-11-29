"""Run history, reports and thresholds (the Engine writes runs; this API reads them)."""
import uuid
from datetime import datetime, timezone

import pytest

from app.models import CheckDefinition, Run, RunCaseResult


@pytest.fixture
def seeded(factory):
    ok, bad, going = (uuid.uuid4() for _ in range(3))
    case_id = uuid.uuid4()
    with factory() as s:
        s.add_all([
            CheckDefinition(bot_type_id=1, check_id="faithfulness", label="Faithfulness", description="d",
                            comparator="gte", threshold=0.85, unit="ratio", position=1),
            CheckDefinition(bot_type_id=1, check_id="latency_p95", label="Latency p95", description="d",
                            comparator="lte", threshold=3000, unit="ms", position=2),
            CheckDefinition(bot_type_id=3, check_id="accuracy", label="Accuracy", description="d",
                            comparator="gte", threshold=0.85, unit="ratio", position=1),
        ])
        def run(rid, name, status, outcome, hour):
            return Run(run_id=rid, name=name, bot_id=1, bot_name="HR_Policy_Rag_bot", bot_type_id=1,
                       test_set_name="HR set", test_set_version=1, test_set_checksum="abc", status=status,
                       outcome=outcome, exit_code={"certified": 0, "not_certified": 1}.get(outcome),
                       started_at=datetime(2026, 11, 28, hour, tzinfo=timezone.utc), duration_sec=40,
                       latency_p50=900, latency_p95=2100, judge_model="gpt-6.2-astra",
                       progress_current=1, progress_total=2,
                       totals={"pass": 5, "fail": 1, "error": 0, "notApplicable": 2},
                       checks=[{"checkId": "faithfulness", "status": "pass"}])
        s.add_all([run(ok, "RAG_Bot_20261128_100000", "completed", "certified", 10),
                   run(bad, "RAG_Bot_20261128_110000", "completed", "not_certified", 11),
                   run(going, "RAG_Bot_20261128_120000", "running", None, 12)])
        s.flush()
        s.add(RunCaseResult(run_id=ok, case_id=case_id, position=0, test_case={"id": str(case_id), "botType": "rag"},
                            actual={"botType": "rag", "answer": "12 days"}, latency_ms=900,
                            checks=[{"checkId": "faithfulness", "verdict": "pass", "reason": "ok",
                                     "evidence": {"kind": "response_excerpt", "label": "l", "text": "t"}}]))
        s.commit()
    return {"ok": ok, "bad": bad, "going": going}


def test_check_definitions_are_served_in_order_and_filterable(client, seeded):
    allc = client.get("/api/v1/check-definitions").json()
    # latency_p95 is seeded in the database but is NOT a check: it is reported as p50 / p95 and never judged
    assert [(c["botType"], c["id"]) for c in allc] == [("rag", "faithfulness"), ("classifier", "accuracy")]
    rag = client.get("/api/v1/check-definitions?botType=rag").json()
    assert rag == [{"botType": "rag", "id": "faithfulness", "label": "Faithfulness", "description": "d",
                    "comparator": "gte", "threshold": 0.85, "unit": "ratio"}]


def test_runs_are_listed_newest_first_with_status(client, seeded):
    runs = client.get("/api/v1/runs").json()
    assert [r["name"] for r in runs] == ["RAG_Bot_20261128_120000", "RAG_Bot_20261128_110000", "RAG_Bot_20261128_100000"]
    assert runs[0]["status"] == "running" and runs[0]["outcome"] is None
    assert runs[2]["outcome"] == "certified" and runs[2]["botType"] == "rag"


def test_run_detail_matches_the_frontend_run_shape(client, seeded):
    run = client.get(f"/api/v1/runs/{seeded['ok']}").json()
    assert run["id"] == str(seeded["ok"]) and run["botName"] == "HR_Policy_Rag_bot" and run["botId"] == "1"
    assert run["outcome"] == "certified" and run["exitCode"] == 0
    assert run["latency"] == {"p50": 900, "p95": 2100} and run["totals"]["notApplicable"] == 2
    assert run["judgeModel"] == "gpt-6.2-astra" and run["status"] == "completed"
    assert run["progress"] == {"current": 1, "total": 2}
    cr = run["caseResults"][0]
    assert cr["actual"]["answer"] == "12 days" and cr["latencyMs"] == 900 and cr["checks"][0]["verdict"] == "pass"


def test_run_detail_has_a_null_report_for_judged_runs_and_the_full_report_for_a_classifier_run(client, seeded, factory):
    assert client.get(f"/api/v1/runs/{seeded['ok']}").json()["report"] is None
    ml = uuid.uuid4()
    report = {"performance": {"auc": {"estimate": 0.9, "lower": 0.89, "upper": 0.91}}, "findings": [{"checkId": "auc", "status": "pass", "text": "AUC 0.900"}]}
    with factory() as s:
        s.add(Run(run_id=ml, name="ML_Adult_20261129_100000", bot_id=5, bot_name="Adult_LogReg_ML_bot", bot_type_id=3, test_set_name="Adult", test_set_version=1,
                  status="completed", outcome="not_certified", exit_code=1, started_at=datetime(2026, 11, 29, 10, tzinfo=timezone.utc), report=report,
                  checks=[{"checkId": "auc", "unit": "ratio", "ci": {"lower": 0.89, "upper": 0.91}}], totals={"pass": 1, "fail": 0, "error": 0, "notApplicable": 0}))
        s.commit()
    run = client.get(f"/api/v1/runs/{ml}").json()
    assert run["report"] == report and run["caseResults"] == [] and run["checks"][0]["ci"] == {"lower": 0.89, "upper": 0.91}
    assert client.get(f"/api/v1/reports/rep-{ml}/data").json()["report"] == report


def test_the_number_unit_is_served_in_check_definitions(client, factory):
    with factory() as s:
        s.add(CheckDefinition(bot_type_id=3, check_id="drift_psi", label="Drift", description="d", comparator="lte", threshold=0.25, unit="number", position=7))
        s.commit()
    assert client.get("/api/v1/check-definitions?botType=classifier").json()[0]["unit"] == "number"


def test_unknown_run_is_404(client, seeded):
    assert client.get(f"/api/v1/runs/{uuid.uuid4()}").status_code == 404
    assert client.get("/api/v1/runs/nope").status_code == 404


def test_reports_are_completed_runs_with_pass_or_fail(client, seeded):
    reports = client.get("/api/v1/reports").json()
    assert [(r["result"], r["id"]) for r in reports] == [("fail", f"rep-{seeded['bad']}"), ("pass", f"rep-{seeded['ok']}")]
    assert [r["result"] for r in client.get("/api/v1/reports?result=pass").json()] == ["pass"]
    assert len(client.get("/api/v1/reports?search=110000").json()) == 1
    assert client.get("/api/v1/reports?botType=classifier").json() == []


def test_report_data_is_the_run_and_only_for_completed_runs(client, seeded):
    ok = client.get(f"/api/v1/reports/rep-{seeded['ok']}/data")
    assert ok.status_code == 200 and ok.json()["caseResults"][0]["caseId"]
    assert client.get(f"/api/v1/reports/rep-{seeded['going']}/data").status_code == 409
    assert client.get("/api/v1/reports/rep-nope/data").status_code == 404
    assert client.get(f"/api/v1/reports/{seeded['ok']}/data").status_code == 404
