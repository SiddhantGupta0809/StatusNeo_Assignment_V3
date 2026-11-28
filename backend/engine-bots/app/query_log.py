"""Write one query_logs row. A logging failure must never fail a request."""
from __future__ import annotations

import logging

from core import store

log = logging.getLogger("engine.query_log")


def log_turn(pool, bot_name: str | None, fields: dict) -> str | None:
    try:
        with pool.connection() as conn:
            fields["bot_id"] = store.get_bot_id(conn, fields["kb_id"], bot_name)
            return store.log_query(conn, **fields)
    except Exception:  # noqa: BLE001
        log.exception("Could not write query_logs row")
        return None
