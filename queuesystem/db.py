"""SQLite storage.

Every query uses `?` placeholders, so user-supplied values are never
pasted into SQL strings (no SQL injection, even through queue names).
"""

from __future__ import annotations

import aiosqlite

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS queues (
    channel_id        INTEGER PRIMARY KEY,
    guild_id          INTEGER NOT NULL,
    name              TEXT    NOT NULL,
    team_size         INTEGER NOT NULL CHECK (team_size BETWEEN 1 AND 8),
    panel_message_id  INTEGER
);

CREATE TABLE IF NOT EXISTS queue_members (
    channel_id  INTEGER NOT NULL REFERENCES queues(channel_id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL,
    joined_at   REAL    NOT NULL,
    PRIMARY KEY (channel_id, user_id)
);

CREATE TABLE IF NOT EXISTS players (
    guild_id  INTEGER NOT NULL,
    user_id   INTEGER NOT NULL,
    rating    INTEGER NOT NULL DEFAULT 1000,
    wins      INTEGER NOT NULL DEFAULT 0,
    losses    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS matches (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id       INTEGER NOT NULL,
    channel_id     INTEGER NOT NULL,
    team_a         TEXT    NOT NULL,  -- JSON list of user IDs
    team_b         TEXT    NOT NULL,
    status         TEXT    NOT NULL DEFAULT 'open'
                   CHECK (status IN ('open', 'finished', 'cancelled')),
    winner         TEXT    CHECK (winner IN ('a', 'b')),
    rating_change  INTEGER,
    created_at     REAL    NOT NULL,
    finished_at    REAL
);

CREATE TABLE IF NOT EXISTS match_votes (
    match_id  INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    user_id   INTEGER NOT NULL,
    vote      TEXT    NOT NULL CHECK (vote IN ('a', 'b', 'cancel')),
    PRIMARY KEY (match_id, user_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    actor_id    INTEGER NOT NULL,
    action      TEXT    NOT NULL,
    detail      TEXT    NOT NULL DEFAULT '',
    created_at  REAL    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_matches_guild_status ON matches (guild_id, status);
CREATE INDEX IF NOT EXISTS idx_audit_guild ON audit_log (guild_id, id);
"""


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.executescript(SCHEMA)
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("database is not connected")
        return self._conn

    async def fetchone(self, sql: str, params: tuple = ()) -> aiosqlite.Row | None:
        async with self.conn.execute(sql, params) as cur:
            return await cur.fetchone()

    async def fetchall(self, sql: str, params: tuple = ()) -> list[aiosqlite.Row]:
        async with self.conn.execute(sql, params) as cur:
            return list(await cur.fetchall())

    async def execute(self, sql: str, params: tuple = ()) -> int:
        """Run a statement and return the new row ID (for INSERTs)."""
        async with self.conn.execute(sql, params) as cur:
            return cur.lastrowid or 0

    async def commit(self) -> None:
        await self.conn.commit()

    async def rollback(self) -> None:
        await self.conn.rollback()
