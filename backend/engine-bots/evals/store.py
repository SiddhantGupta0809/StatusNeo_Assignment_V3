"""Database access for the Test Arena (runs, test sets, generated cases). Parameterised SQL only."""
from __future__ import annotations

import uuid
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def get_bot(conn, bot_id: int) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """select b.bot_id, b.bot_name, b.bot_url, t.bot_type_id, t.code as bot_type
               from public.bots b join public.bot_types t using (bot_type_id)
               where b.bot_id = %s and b.is_active and t.is_active""",
            (bot_id,),
        )
        return cur.fetchone()


def get_test_set(conn, test_set_id: uuid.UUID) -> dict | None:
    """The set plus its cases as flat objects (the frontend TestCase shape)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """select s.test_set_id, s.name, s.version, s.status, s.checksum, s.bot_type_id, t.code as bot_type
               from public.test_sets s join public.bot_types t using (bot_type_id) where s.test_set_id = %s""",
            (test_set_id,),
        )
        ts = cur.fetchone()
        if ts is None:
            return None
        cur.execute(
            """select case_id, origin, reviewed, payload from public.test_cases
               where test_set_id = %s order by position, created_at""",
            (test_set_id,),
        )
        ts["cases"] = [
            {"id": str(c["case_id"]), "origin": c["origin"], "reviewed": c["reviewed"], "botType": ts["bot_type"], **c["payload"]}
            for c in cur.fetchall()
        ]
    return ts


def get_check_definitions(conn, bot_type_id: int) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """select check_id, label, description, comparator, threshold, unit
               from public.check_definitions where bot_type_id = %s and is_active order by position""",
            (bot_type_id,),
        )
        return cur.fetchall()


def create_run(conn, *, name: str, bot: dict, test_set: dict, total: int, judge_model: str) -> uuid.UUID:
    with conn.cursor() as cur:
        cur.execute(
            """insert into public.runs (name, bot_id, bot_name, bot_type_id, test_set_id, test_set_name,
                   test_set_version, test_set_checksum, status, progress_total, judge_model)
               values (%s, %s, %s, %s, %s, %s, %s, %s, 'running', %s, %s) returning run_id""",
            (name, bot["bot_id"], bot["bot_name"], bot["bot_type_id"], test_set["test_set_id"], test_set["name"],
             test_set["version"], test_set["checksum"], total, judge_model),
        )
        return cur.fetchone()[0]


def run_name_exists(conn, name: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("select 1 from public.runs where name = %s", (name,))
        return cur.fetchone() is not None


def update_progress(conn, run_id: uuid.UUID, current: int) -> None:
    with conn.cursor() as cur:
        cur.execute("update public.runs set progress_current = %s where run_id = %s", (current, run_id))


def save_case_results(conn, run_id: uuid.UUID, results: list[dict]) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """insert into public.run_case_results (run_id, case_id, position, test_case, actual, latency_ms, checks)
               values (%s, %s, %s, %s, %s, %s, %s)
               on conflict (run_id, case_id) do update set test_case = excluded.test_case,
                   actual = excluded.actual, latency_ms = excluded.latency_ms, checks = excluded.checks""",
            [(run_id, uuid.UUID(r["caseId"]), i, Jsonb(r["testCase"]), Jsonb(r["actual"]), r["latencyMs"], Jsonb(r["checks"]))
             for i, r in enumerate(results)],
        )


def finish_run(conn, run_id: uuid.UUID, agg: dict, *, duration_sec: int, experiment_url: str | None, report: dict | None = None) -> None:
    """Save the run-level result. `report` (classifier runs only) is the full audit report; it needs migration 007."""
    sql = """update public.runs set status = 'completed', outcome = %s, exit_code = %s, finished_at = now(),
                   duration_sec = %s, latency_p50 = %s, latency_p95 = %s, totals = %s, checks = %s,
                   langsmith_experiment_url = %s, progress_current = progress_total"""
    params: list = [agg["outcome"], agg["exitCode"], duration_sec, agg["latency"]["p50"], agg["latency"]["p95"],
                    Jsonb(agg["totals"]), Jsonb(agg["checks"]), experiment_url]
    if report is not None:
        sql += ", report = %s"
        params.append(Jsonb(report))
    with conn.cursor() as cur:
        cur.execute(sql + " where run_id = %s", (*params, run_id))


def fail_run(conn, run_id: uuid.UUID, error: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "update public.runs set status = 'failed', error = %s, finished_at = now() where run_id = %s",
            (error[:500], run_id),
        )


def mark_stale_runs_failed(conn) -> int:
    """Runs left 'running' by a restart can never finish: mark them failed."""
    with conn.cursor() as cur:
        cur.execute(
            """update public.runs set status = 'failed', finished_at = now(),
                   error = 'Interrupted by a restart of the Engine. Start the run again.'
               where status in ('queued', 'running')"""
        )
        return cur.rowcount


def append_generated_cases(conn, test_set_id: uuid.UUID, payloads: list[dict[str, Any]], source_document: str) -> None:
    """Add LLM-written cases to a draft set: origin 'llm', NOT reviewed."""
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("select coalesce(max(position), -1) + 1 from public.test_cases where test_set_id = %s", (test_set_id,))
            start = cur.fetchone()[0]
            cur.executemany(
                """insert into public.test_cases (test_set_id, position, origin, reviewed, payload)
                   values (%s, %s, 'llm', false, %s)""",
                [(test_set_id, start + i, Jsonb(p)) for i, p in enumerate(payloads)],
            )
            cur.execute(
                "update public.test_sets set source_document = %s, updated_at = now() where test_set_id = %s",
                (source_document, test_set_id),
            )
