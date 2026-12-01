"""Score persistence: in-memory SQLite by default, PostgreSQL when DATABASE_URL is set."""

import os
import sqlite3
import threading
import time

MAX_SCORES = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS scores (
    id BIGSERIAL PRIMARY KEY,
    event_id TEXT UNIQUE,
    player_name TEXT NOT NULL,
    score INTEGER NOT NULL,
    created_at BIGINT NOT NULL
)
"""
SQLITE_SCHEMA = SCHEMA.replace("BIGSERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")


class ScoreStore:
    """Stores scores; `event_id` makes recording idempotent (Kafka redelivery)."""

    def __init__(self, database_url: str = ""):
        database_url = database_url or os.environ.get("DATABASE_URL", "")
        self._lock = threading.Lock()
        self._postgres = database_url.startswith(("postgres://", "postgresql://"))
        if self._postgres:
            self._url = database_url
            self._placeholder = "%s"
            with self._connect() as conn, conn.cursor() as cur:
                cur.execute(SCHEMA)
        else:
            self._placeholder = "?"
            self._conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._conn.execute(SQLITE_SCHEMA)

    @property
    def backend(self) -> str:
        return "postgresql" if self._postgres else "sqlite-memory"

    def _connect(self):
        import psycopg2

        return psycopg2.connect(self._url)

    def _execute(self, query: str, params: tuple = (), fetch: bool = False):
        query = query.replace("?", self._placeholder)
        if self._postgres:
            # The connection context manager commits the transaction on exit.
            with self._connect() as conn, conn.cursor() as cur:
                cur.execute(query, params)
                return cur.fetchall() if fetch else None
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
            self._conn.commit()
            return rows if fetch else None

    def record(self, player_name: str, score: int, event_id: str = None) -> bool:
        """Insert a score; returns False if this event was already recorded."""
        rows = self._execute(
            "INSERT INTO scores (event_id, player_name, score, created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (event_id) DO NOTHING RETURNING id",
            (event_id, player_name, score, int(time.time() * 1000)),
            fetch=True,
        )
        return bool(rows)

    def top(self, limit: int = MAX_SCORES) -> list:
        limit = min(limit if limit > 0 else MAX_SCORES, MAX_SCORES)
        rows = self._execute(
            "SELECT player_name, score, created_at FROM scores "
            "ORDER BY score DESC, created_at ASC LIMIT ?",
            (limit,),
            fetch=True,
        )
        return [{"player_name": name, "score": score, "timestamp": ts} for name, score, ts in rows]
