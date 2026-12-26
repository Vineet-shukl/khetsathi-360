"""
app/db.py — Unified Dual-Engine Persistence Layer (PostgreSQL + SQLite).

Automatically uses managed PostgreSQL (`DATABASE_URL`) when configured in
production (Render, Neon, Supabase, Cloud SQL) while falling back seamlessly
to local SQLite (WAL mode + foreign keys) for zero-config dev and isolated
test runs.
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

logger = logging.getLogger(__name__)

DbBackend = Literal["sqlite", "postgres"]


class DatabaseUnavailable(RuntimeError):
    """Sanitized dependency failure. Never silently redirect production writes."""

    def __init__(self, retry_after: int):
        super().__init__("Database temporarily unavailable.")
        self.retry_after = max(1, retry_after)


def _postgres_failure_category(exc: Exception) -> str:
    state = getattr(exc, "sqlstate", None) or ""
    message = str(exc).lower()
    if "quota" in message or "compute time limit" in message:
        return "quota"
    if state.startswith("28") or state in {"3D000", "42501"} or "password authentication failed" in message:
        return "configuration"
    return "connectivity"


def _is_connection_failure(exc: Exception) -> bool:
    state = getattr(exc, "sqlstate", None)
    # Do not treat transaction conflicts or query/schema errors as outages.
    return (
        not state
        or state.startswith("08")
        or state in {"57P01", "57P02", "57P03"}
        or _postgres_failure_category(exc) == "quota"
    )


class _PostgresCircuit:
    """Per-target process-local cooldown with one recovery probe after an outage."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._until = 0.0
        self._probing = False
        self._failures = 0

    def permit(self) -> bool:
        """Return True for the single half-open probe; otherwise normal request."""
        with self._lock:
            now = self._clock()
            if self._until > now:
                raise DatabaseUnavailable(math.ceil(self._until - now))
            if self._until:
                if self._probing:
                    raise DatabaseUnavailable(5)
                self._probing = True
                return True
            return False

    def connected(self, probe: bool) -> None:
        if probe:
            with self._lock:
                self._until = 0.0
                self._probing = False
                self._failures = 0

    def cancel_probe(self, probe: bool) -> None:
        if probe:
            with self._lock:
                self._probing = False

    def fail(self, exc: Exception) -> DatabaseUnavailable:
        category = _postgres_failure_category(exc)
        with self._lock:
            now = self._clock()
            if self._until > now:
                # Concurrent failed normal requests must not keep extending the cooldown.
                return DatabaseUnavailable(math.ceil(self._until - now))
            self._failures += 1
            delay = 900 if category in {"quota", "configuration"} else min(300, 30 * 2 ** min(self._failures - 1, 4))
            self._until = now + delay
            self._probing = False
        logger.warning("PostgreSQL unavailable (%s); connection cooldown %ss", category, delay)
        return DatabaseUnavailable(delay)


_POSTGRES_CIRCUITS: dict[str, _PostgresCircuit] = {}
_POSTGRES_CIRCUITS_LOCK = threading.Lock()


def _circuit_for_dsn(dsn: str | None) -> _PostgresCircuit:
    key = hashlib.sha256((dsn or "").encode("utf-8")).hexdigest()
    with _POSTGRES_CIRCUITS_LOCK:
        if key not in _POSTGRES_CIRCUITS:
            _POSTGRES_CIRCUITS[key] = _PostgresCircuit()
        return _POSTGRES_CIRCUITS[key]


@dataclass(frozen=True)
class DbTarget:
    backend: DbBackend
    sqlite_path: Path | None = None
    postgres_dsn: str | None = None


def _normalize_postgres_dsn(raw_dsn: str) -> str:
    dsn = raw_dsn.strip()
    if dsn.startswith("postgres://"):
        return "postgresql://" + dsn[len("postgres://") :]
    return dsn


def resolve_db_target(
    db_path: Path | str | None,
    sqlite_env_var: str,
    default_sqlite_path: Path,
) -> DbTarget:
    """
    Resolve database engine target with strict test-isolation precedence:
    1. Explicit `db_path` argument -> SQLite
    2. Store-specific SQLite override env var -> SQLite
    3. `DATABASE_URL` env var (`postgres://` / `postgresql://`) -> PostgreSQL
    4. Default local SQLite path -> SQLite
    """
    if db_path is not None and str(db_path).strip():
        return DbTarget(backend="sqlite", sqlite_path=Path(db_path))

    sqlite_override = os.getenv(sqlite_env_var, "").strip()
    if sqlite_override:
        return DbTarget(backend="sqlite", sqlite_path=Path(sqlite_override))

    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url.startswith(("postgres://", "postgresql://")):
        return DbTarget(backend="postgres", postgres_dsn=_normalize_postgres_dsn(database_url))

    return DbTarget(backend="sqlite", sqlite_path=default_sqlite_path)


def translate_qmarks_to_pg(sql: str) -> str:
    """Convert SQLite `?` bind placeholders to psycopg `%s` outside string literals."""
    if "?" not in sql:
        return sql
    out: list[str] = []
    in_single_quote = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            in_single_quote = not in_single_quote
            out.append(ch)
        elif ch == "?" and not in_single_quote:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class DbConnection:
    """Thin dialect-safe wrapper offering uniform execute/fetch/insert/script operations."""

    def __init__(self, backend: DbBackend, raw_conn: Any):
        self.backend = backend
        self.raw = raw_conn

    def _prepare_sql(self, sql: str) -> str:
        return translate_qmarks_to_pg(sql) if self.backend == "postgres" else sql

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        prepared = self._prepare_sql(sql)
        return self.raw.execute(prepared, tuple(params) if params else ())

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> None:
        if not seq_of_params:
            return
        prepared = self._prepare_sql(sql)
        rows = [tuple(p) for p in seq_of_params]
        if self.backend == "postgres":
            with self.raw.cursor() as cur:
                cur.executemany(prepared, rows)
            return
        self.raw.executemany(prepared, rows)

    def fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        row = self.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        rows = self.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def insert_returning_id(self, sql: str, params: Sequence[Any] = (), id_col: str = "id") -> int:
        if self.backend == "postgres":
            pg_sql = sql.rstrip().rstrip(";")
            if "returning" not in pg_sql.lower():
                pg_sql = f"{pg_sql} RETURNING {id_col}"
            row = self.execute(pg_sql, params).fetchone()
            return int(row[id_col])
        cur = self.execute(sql, params)
        return int(cur.lastrowid)

    def executescript(self, sqlite_ddl: str, postgres_ddl: str) -> None:
        if self.backend == "sqlite":
            self.raw.executescript(sqlite_ddl)
            return
        for stmt in postgres_ddl.split(";"):
            cleaned = stmt.strip()
            if cleaned:
                self.raw.execute(cleaned)


class DatabaseManager:
    """Connection provider supporting both SQLite and PostgreSQL backends."""

    def __init__(self, target: DbTarget):
        self.target = target
        if target.backend == "sqlite" and target.sqlite_path is not None:
            target.sqlite_path.parent.mkdir(parents=True, exist_ok=True)

    @property
    def backend(self) -> DbBackend:
        return self.target.backend

    @contextmanager
    def connect(self) -> Iterator[DbConnection]:
        if self.target.backend == "postgres":
            try:
                import psycopg
                from psycopg.rows import dict_row
            except ImportError as exc:
                raise RuntimeError(
                    "DATABASE_URL is configured for PostgreSQL, but 'psycopg' is not installed. "
                    "Add psycopg[binary]>=3.2.0 to requirements.txt."
                ) from exc

            circuit = _circuit_for_dsn(self.target.postgres_dsn)
            probe = circuit.permit()
            try:
                conn = psycopg.connect(
                    self.target.postgres_dsn,
                    row_factory=dict_row,
                    connect_timeout=10,
                )
            except psycopg.OperationalError as exc:
                # No immediate retry: quota/auth outages are not fixed by a second connection.
                raise circuit.fail(exc) from None
            except BaseException:
                circuit.cancel_probe(probe)
                raise
            circuit.connected(probe)
            wrapped = DbConnection("postgres", conn)
            try:
                yield wrapped
                conn.commit()
            except psycopg.OperationalError as exc:
                if _is_connection_failure(exc):
                    try:
                        conn.rollback()
                    except psycopg.Error:
                        pass
                    # Never retry an interrupted transaction; its commit outcome may be unknown.
                    raise circuit.fail(exc) from None
                conn.rollback()
                raise
            except Exception:
                try:
                    conn.rollback()
                except psycopg.OperationalError as exc:
                    if _is_connection_failure(exc):
                        raise circuit.fail(exc) from None
                    raise
                raise
            finally:
                conn.close()
            return

        assert self.target.sqlite_path is not None
        conn = sqlite3.connect(str(self.target.sqlite_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        wrapped = DbConnection("sqlite", conn)
        try:
            yield wrapped
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def ensure_sqlite_wal(self) -> None:
        if self.target.backend != "sqlite":
            return
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")

    def health_check(self) -> dict[str, Any]:
        try:
            with self.connect() as conn:
                row = conn.fetchone("SELECT 1 AS ok")
                return {
                    "backend": self.backend,
                    "ok": bool(row and row.get("ok") == 1),
                }
        except Exception as exc:
            logger.warning("Database health check failed (%s): %s", self.backend, type(exc).__name__)
            return {
                "backend": self.backend,
                "ok": False,
                "error": type(exc).__name__,
            }
