"""
app/db.py — Unified Dual-Engine Persistence Layer (PostgreSQL + SQLite).

Automatically uses managed PostgreSQL (`DATABASE_URL`) when configured in
production (Render, Neon, Supabase, Cloud SQL) while falling back seamlessly
to local SQLite (WAL mode + foreign keys) for zero-config dev and isolated
test runs.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

logger = logging.getLogger(__name__)

DbBackend = Literal["sqlite", "postgres"]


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

            try:
                conn = psycopg.connect(
                    self.target.postgres_dsn,
                    row_factory=dict_row,
                    connect_timeout=10,
                )
            except psycopg.OperationalError:
                # Retry once on transient Neon cold-start / NAT64 DNS hiccup
                time.sleep(0.4)
                conn = psycopg.connect(
                    self.target.postgres_dsn,
                    row_factory=dict_row,
                    connect_timeout=10,
                )
            wrapped = DbConnection("postgres", conn)
            try:
                yield wrapped
                conn.commit()
            except Exception:
                conn.rollback()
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
            logger.warning("Database health check failed (%s): %s", self.backend, exc)
            return {
                "backend": self.backend,
                "ok": False,
                "error": str(exc)[:120],
            }
