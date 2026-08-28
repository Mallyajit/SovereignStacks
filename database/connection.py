"""
=============================================================================
  MRPL Sovereign AI Workbench — Database Connection Adapter
  ==========================================================
  Dual-mode adapter supporting SQLite (VTE) and PostgreSQL (production).
  All database interactions in the project flow through this module.
=============================================================================
"""

from __future__ import annotations

import sqlite3
import logging
import threading
from contextlib import contextmanager
from typing import Any, Generator, Optional

logger = logging.getLogger("MRPL.DB.CONN")

# ─────────────────────────────────────────────────────────────────────────────
# Thread-local storage for SQLite connections (SQLite is not thread-safe by default)
# ─────────────────────────────────────────────────────────────────────────────
_local = threading.local()


def _get_db_config() -> tuple[str, Any]:
    """Import config at call time to avoid circular imports."""
    import config
    return config.DB_MODE, config


def get_connection() -> Any:
    """
    Returns a database connection based on the configured DB_MODE.

    - SQLite mode: Returns a thread-local sqlite3.Connection with WAL journal
      for concurrent read/write support.
    - PostgreSQL mode: Returns a new psycopg2 connection from the DSN.

    Returns:
        sqlite3.Connection or psycopg2.connection
    """
    db_mode, cfg = _get_db_config()

    if db_mode == "sqlite":
        # Reuse thread-local connection for SQLite
        conn = getattr(_local, "sqlite_conn", None)
        if conn is None:
            logger.info(f"[DB-ADAPTER] Opening SQLite connection → {cfg.SQLITE_PATH}")
            conn = sqlite3.connect(
                str(cfg.SQLITE_PATH),
                check_same_thread=False,
                timeout=30.0,
            )
            # Enable WAL mode for concurrent reads during simulation
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA cache_size=-64000")  # 64MB cache
            conn.row_factory = sqlite3.Row
            _local.sqlite_conn = conn
        return conn

    elif db_mode == "postgresql":
        try:
            import psycopg2
            import psycopg2.extras
            logger.info("[DB-ADAPTER] Opening PostgreSQL connection")
            conn = psycopg2.connect(cfg.PG_DSN)
            conn.autocommit = False
            return conn
        except ImportError:
            raise RuntimeError(
                "psycopg2 is required for PostgreSQL mode. "
                "Install with: pip install psycopg2-binary"
            )
    else:
        raise ValueError(f"[DB-ADAPTER] Unknown DB_MODE: {db_mode!r}. Must be 'sqlite' or 'postgresql'.")


@contextmanager
def db_session() -> Generator[Any, None, None]:
    """
    Context manager for safe database sessions.
    Commits on success, rolls back on error, and handles cleanup.

    Usage:
        with db_session() as conn:
            conn.execute("INSERT INTO ...", params)
    """
    db_mode, _ = _get_db_config()
    conn = get_connection()

    try:
        yield conn
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error(f"[DB-ADAPTER] Transaction rolled back: {exc}")
        raise
    finally:
        # Only close non-thread-local connections (PostgreSQL)
        if db_mode == "postgresql":
            conn.close()


def execute_query(
    sql: str,
    params: Optional[tuple] = None,
    fetch: bool = True,
) -> dict[str, Any]:
    """
    Execute a SQL query safely and return results as a dictionary.

    This function wraps all database interactions with comprehensive error
    handling.  When a query fails, the raw error string is returned so
    the LLM agent can self-correct (Missing Link #4).

    Args:
        sql:    The SQL query string with ? placeholders (SQLite) or %s (PG).
        params: Tuple of parameter values for the query.
        fetch:  If True, returns fetched rows.  If False, returns row count.

    Returns:
        dict with keys:
            - "success": bool
            - "data":    list[dict] (if fetch=True and success)
            - "rowcount": int (if fetch=False and success)
            - "error":   str (if success=False — the raw DB error for LLM self-correction)
            - "sql":     str (the executed SQL, for debugging)
    """
    db_mode, _ = _get_db_config()

    # Normalize placeholder syntax
    if db_mode == "sqlite" and params and "%s" in sql:
        sql = sql.replace("%s", "?")

    try:
        with db_session() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params or ())

            if fetch:
                rows = cursor.fetchall()
                if db_mode == "sqlite":
                    # Convert sqlite3.Row to dict
                    data = [dict(row) for row in rows]
                else:
                    # psycopg2 — use column names from description
                    columns = [desc[0] for desc in cursor.description] if cursor.description else []
                    data = [dict(zip(columns, row)) for row in rows]

                logger.debug(f"[DB-ADAPTER] Query returned {len(data)} rows")
                return {
                    "success": True,
                    "data": data,
                    "count": len(data),
                    "sql": sql,
                }
            else:
                rowcount = cursor.rowcount
                logger.debug(f"[DB-ADAPTER] Query affected {rowcount} rows")
                return {
                    "success": True,
                    "rowcount": rowcount,
                    "sql": sql,
                }

    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {str(exc)}"
        logger.error(f"[DB-ADAPTER] Query failed: {error_msg}")
        logger.error(f"[DB-ADAPTER] Failed SQL: {sql}")
        logger.error(f"[DB-ADAPTER] Params: {params}")
        return {
            "success": False,
            "error": error_msg,
            "sql": sql,
        }


def close_all_connections() -> None:
    """Close all open database connections. Call during shutdown."""
    conn = getattr(_local, "sqlite_conn", None)
    if conn is not None:
        try:
            conn.close()
            logger.info("[DB-ADAPTER] SQLite connection closed")
        except Exception:
            pass
        _local.sqlite_conn = None
