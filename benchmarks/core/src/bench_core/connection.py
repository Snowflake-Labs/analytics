from __future__ import annotations

import sys
import threading
import time
from contextlib import contextmanager

import snowflake.connector

from bench_core import config as _cfg


def resolve_connection_name(override: str | None = None) -> str:
    name = override or _cfg.DEFAULT_CONNECTION_NAME
    if not name:
        raise RuntimeError(
            f"Missing connection name. Pass --connection or set CONNECTION_NAME "
            f"in {_cfg.ROOT / '.env'} or your shell."
        )
    return name


def _connect_kwargs(*, connection_name: str | None = None) -> dict:
    return {"connection_name": resolve_connection_name(connection_name)}


def disable_cached_results(cur) -> None:
    cur.execute("ALTER SESSION SET USE_CACHED_RESULT = FALSE")


def use_benchmark_context(cur, database: str, schema: str, warehouse: str) -> None:
    cur.execute(f"USE DATABASE {database}")
    cur.execute(f"USE SCHEMA {schema}")
    cur.execute(f"USE WAREHOUSE {warehouse}")


@contextmanager
def progress(label: str):
    """Print ``label`` then a dot every second until the block finishes."""
    done = threading.Event()

    def _dots() -> None:
        while not done.wait(1.0):
            sys.stdout.write(".")
            sys.stdout.flush()

    sys.stdout.write(label)
    sys.stdout.flush()
    ticker = threading.Thread(target=_dots, daemon=True)
    ticker.start()
    try:
        yield
    finally:
        done.set()
        ticker.join()
        sys.stdout.write("\n")
        sys.stdout.flush()


def connect(*, connection_name: str | None = None):
    """Open a connection using the named connection from connections.toml."""
    kwargs = _connect_kwargs(connection_name=connection_name)
    with progress("Connecting to Snowflake..."):
        conn = snowflake.connector.connect(**kwargs)
        with conn.cursor() as cur:
            disable_cached_results(cur)
    return conn


def _warehouse_row(conn, warehouse: str) -> dict[str, object] | None:
    """Return the SHOW WAREHOUSES row for ``warehouse``, or None if not found."""
    with conn.cursor() as cur:
        cur.execute(f"SHOW WAREHOUSES LIKE '{warehouse}'")
        cols = [c[0].lower() for c in cur.description]
        rows = cur.fetchall()
    if not rows:
        return None
    return dict(zip(cols, rows[0], strict=False))


def _size_from_row(row: dict[str, object]) -> str:
    size = row.get("size")
    return str(size).upper() if size else "unknown"


def ensure_warehouse_started(
    conn,
    warehouse: str,
    *,
    poll_interval_s: float = 5.0,
) -> str:
    """Ensure ``warehouse`` is STARTED; resume and poll if needed.

    Uses ``SHOW WAREHOUSES LIKE '<warehouse>'`` to read state. When not
    STARTED, runs ``ALTER WAREHOUSE ... RESUME IF SUSPENDED`` and polls every
    ``poll_interval_s`` seconds until the state becomes STARTED.

    Run this BEFORE ``USE WAREHOUSE``: a SHOW issued while the interactive
    warehouse is active is subject to its 5s timeout and can be cancelled.

    Returns the warehouse size (e.g. 'XSMALL'), or 'unknown' if unavailable.
    """
    with progress(f"Checking warehouse {warehouse}..."):
        row = _warehouse_row(conn, warehouse)
    if row is None:
        raise RuntimeError(f"Warehouse '{warehouse}' not found.")

    state = str(row["state"]).upper()
    if state != "STARTED":
        with progress(f"Warehouse {warehouse} is {state}; resuming..."):
            with conn.cursor() as cur:
                cur.execute(f"ALTER WAREHOUSE {warehouse} RESUME IF SUSPENDED")
            while True:
                time.sleep(poll_interval_s)
                row = _warehouse_row(conn, warehouse)
                if row is None:
                    raise RuntimeError(f"Warehouse '{warehouse}' not found.")
                state = str(row["state"]).upper()
                if state == "STARTED":
                    break
    return _size_from_row(row)
