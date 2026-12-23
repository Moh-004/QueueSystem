"""All the queue and match rules, kept separate from Discord.

The cogs only turn button clicks and slash commands into calls on this
class, so the rules here can be tested without a Discord connection.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from enum import Enum

from queuesystem.core.elo import DEFAULT_RATING, rating_change
from queuesystem.core.teams import balance_teams
from queuesystem.db import Database

MAX_QUEUE_NAME = 32


class JoinStatus(Enum):
    JOINED = "joined"
    MATCH_STARTED = "match_started"
    ALREADY_IN = "already_in"
    IN_OTHER_QUEUE = "in_other_queue"
    IN_OPEN_MATCH = "in_open_match"
    NO_QUEUE = "no_queue"


class VoteStatus(Enum):
    RECORDED = "recorded"
    FINISHED = "finished"
    CANCELLED = "cancelled"
    NOT_A_PLAYER = "not_a_player"
    MATCH_CLOSED = "match_closed"


@dataclass
class Match:
    id: int
    guild_id: int
    channel_id: int
    team_a: list[int]
    team_b: list[int]
    status: str
    winner: str | None = None
    rating_change: int | None = None

    @property
    def players(self) -> list[int]:
        return self.team_a + self.team_b


@dataclass
class JoinResult:
    status: JoinStatus
    members: list[int] = field(default_factory=list)
    match: Match | None = None


@dataclass
class VoteResult:
    status: VoteStatus
    match: Match | None = None
    tally: dict[str, int] = field(default_factory=dict)
    needed: int = 0


def clean_queue_name(name: str) -> str:
    """Trim a queue name and drop anything that could ping people or break embeds."""
    cleaned = "".join(ch for ch in name if ch.isprintable()).strip()
    cleaned = cleaned.replace("@", "").replace("`", "")
    if not cleaned:
        raise ValueError("queue name can't be empty")
    return cleaned[:MAX_QUEUE_NAME]


class QueueService:
    def __init__(self, db: Database) -> None:
        self.db = db
        # One lock for every write. Without it, two people clicking Join on
        # the last slot at the same moment could both get in, or start two
        # matches from one queue.
        self._lock = asyncio.Lock()

    # ---------- queues ----------

    async def create_queue(
        self, guild_id: int, channel_id: int, name: str, team_size: int, actor_id: int
    ) -> str:
        if not 1 <= team_size <= 8:
            raise ValueError("team size must be between 1 and 8")
        name = clean_queue_name(name)
        async with self._lock:
            await self.db.execute(
                "INSERT INTO queues (channel_id, guild_id, name, team_size) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(channel_id) DO UPDATE SET name = excluded.name, "
                "team_size = excluded.team_size",
                (channel_id, guild_id, name, team_size),
            )
            await self.db.execute("DELETE FROM queue_members WHERE channel_id = ?", (channel_id,))
            await self._audit(guild_id, actor_id, "queue.create", f"{name} ({team_size}v{team_size})")
            await self.db.commit()
        return name

    async def delete_queue(self, guild_id: int, channel_id: int, actor_id: int) -> bool:
        async with self._lock:
            queue = await self.get_queue(channel_id)
            if queue is None or queue["guild_id"] != guild_id:
                return False
            await self.db.execute("DELETE FROM queues WHERE channel_id = ?", (channel_id,))
            await self._audit(guild_id, actor_id, "queue.delete", queue["name"])
            await self.db.commit()
        return True

    async def get_queue(self, channel_id: int):
        return await self.db.fetchone("SELECT * FROM queues WHERE channel_id = ?", (channel_id,))

    async def set_panel_message(self, channel_id: int, message_id: int) -> None:
        await self.db.execute(
            "UPDATE queues SET panel_message_id = ? WHERE channel_id = ?", (message_id, channel_id)
        )
        await self.db.commit()

    async def members(self, channel_id: int) -> list[int]:
        rows = await self.db.fetchall(
            "SELECT user_id FROM queue_members WHERE channel_id = ? ORDER BY joined_at",
            (channel_id,),
        )
        return [r["user_id"] for r in rows]

    async def join(self, guild_id: int, channel_id: int, user_id: int) -> JoinResult:
        async with self._lock:
            queue = await self.get_queue(channel_id)
            if queue is None or queue["guild_id"] != guild_id:
                return JoinResult(JoinStatus.NO_QUEUE)

            members = await self.members(channel_id)
            if user_id in members:
                return JoinResult(JoinStatus.ALREADY_IN, members)
            if await self._in_other_queue(guild_id, channel_id, user_id):
                return JoinResult(JoinStatus.IN_OTHER_QUEUE, members)
            if await self._in_open_match(guild_id, user_id):
                return JoinResult(JoinStatus.IN_OPEN_MATCH, members)

            await self.db.execute(
                "INSERT INTO queue_members (channel_id, user_id, joined_at) VALUES (?, ?, ?)",
                (channel_id, user_id, time.time()),
            )
            members.append(user_id)

            if len(members) < queue["team_size"] * 2:
                await self.db.commit()
                return JoinResult(JoinStatus.JOINED, members)

            try:
                match = await self._start_match(guild_id, channel_id, members)
                await self.db.commit()
            except Exception:
                await self.db.rollback()
                raise
            return JoinResult(JoinStatus.MATCH_STARTED, [], match)

    async def leave(self, channel_id: int, user_id: int) -> bool:
        async with self._lock:
            async with self.db.conn.execute(
                "DELETE FROM queue_members WHERE channel_id = ? AND user_id = ?",
                (channel_id, user_id),
            ) as cur:
                removed = cur.rowcount > 0
            await self.db.commit()
        return removed

    async def kick(self, guild_id: int, channel_id: int, user_id: int, actor_id: int) -> bool:
        removed = await self.leave(channel_id, user_id)
        if removed:
            await self._audit(guild_id, actor_id, "queue.kick", f"user {user_id}")
            await self.db.commit()
        return removed

    # ---------- matches ----------

    async def _start_match(self, guild_id: int, channel_id: int, members: list[int]) -> Match:
        ratings = {uid: await self._rating(guild_id, uid) for uid in members}
        team_a, team_b = balance_teams(ratings)
        match_id = await self.db.execute(
            "INSERT INTO matches (guild_id, channel_id, team_a, team_b, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (guild_id, channel_id, json.dumps(team_a), json.dumps(team_b), time.time()),
        )
        await self.db.execute("DELETE FROM queue_members WHERE channel_id = ?", (channel_id,))
        await self._audit(guild_id, 0, "match.start", f"#{match_id}")
        return Match(match_id, guild_id, channel_id, team_a, team_b, "open")

    async def get_match(self, match_id: int) -> Match | None:
        row = await self.db.fetchone("SELECT * FROM matches WHERE id = ?", (match_id,))
        if row is None:
            return None
        return Match(
            id=row["id"],
            guild_id=row["guild_id"],
            channel_id=row["channel_id"],
            team_a=json.loads(row["team_a"]),
            team_b=json.loads(row["team_b"]),
            status=row["status"],
            winner=row["winner"],
            rating_change=row["rating_change"],
        )

    async def vote(self, match_id: int, user_id: int, vote: str) -> VoteResult:
        """Record a player's vote. A result only counts once a majority agrees.

        This is the main fix over simpler queue bots, where one player can
        report a fake win: here at least half the lobby plus one has to agree.
        """
        if vote not in ("a", "b", "cancel"):
            raise ValueError("invalid vote")

        async with self._lock:
            match = await self.get_match(match_id)
            if match is None or match.status != "open":
                return VoteResult(VoteStatus.MATCH_CLOSED, match)
            if user_id not in match.players:
                return VoteResult(VoteStatus.NOT_A_PLAYER, match)

            await self.db.execute(
                "INSERT INTO match_votes (match_id, user_id, vote) VALUES (?, ?, ?) "
                "ON CONFLICT(match_id, user_id) DO UPDATE SET vote = excluded.vote",
                (match_id, user_id, vote),
            )
            rows = await self.db.fetchall(
                "SELECT vote, COUNT(*) AS n FROM match_votes WHERE match_id = ? GROUP BY vote",
                (match_id,),
            )
            tally = {"a": 0, "b": 0, "cancel": 0} | {r["vote"]: r["n"] for r in rows}
            needed = len(match.players) // 2 + 1

            if tally["cancel"] >= needed:
                await self._close_cancelled(match, actor_id=0)
                await self.db.commit()
                return VoteResult(VoteStatus.CANCELLED, match, tally, needed)

            for side in ("a", "b"):
                if tally[side] >= needed:
                    match = await self._close_finished(match, side, actor_id=0)
                    await self.db.commit()
                    return VoteResult(VoteStatus.FINISHED, match, tally, needed)

            await self.db.commit()
            return VoteResult(VoteStatus.RECORDED, match, tally, needed)

    async def force_result(self, guild_id: int, match_id: int, winner: str, actor_id: int) -> Match | None:
        """Admin override for disputes. Always written to the audit log."""
        if winner not in ("a", "b"):
            raise ValueError("winner must be 'a' or 'b'")
        async with self._lock:
            match = await self.get_match(match_id)
            if match is None or match.guild_id != guild_id or match.status != "open":
                return None
            match = await self._close_finished(match, winner, actor_id)
            await self.db.commit()
        return match

    async def cancel(self, guild_id: int, match_id: int, actor_id: int) -> Match | None:
        async with self._lock:
            match = await self.get_match(match_id)
            if match is None or match.guild_id != guild_id or match.status != "open":
                return None
            await self._close_cancelled(match, actor_id)
            await self.db.commit()
        return match

    async def _close_finished(self, match: Match, winner: str, actor_id: int) -> Match:
        winners = match.team_a if winner == "a" else match.team_b
        losers = match.team_b if winner == "a" else match.team_a
        change = rating_change(
            [await self._rating(match.guild_id, u) for u in winners],
            [await self._rating(match.guild_id, u) for u in losers],
        )
        for uid in winners:
            await self._ensure_player(match.guild_id, uid)
            await self.db.execute(
                "UPDATE players SET rating = rating + ?, wins = wins + 1 "
                "WHERE guild_id = ? AND user_id = ?",
                (change, match.guild_id, uid),
            )
        for uid in losers:
            await self._ensure_player(match.guild_id, uid)
            await self.db.execute(
                "UPDATE players SET rating = MAX(0, rating - ?), losses = losses + 1 "
                "WHERE guild_id = ? AND user_id = ?",
                (change, match.guild_id, uid),
            )
        await self.db.execute(
            "UPDATE matches SET status = 'finished', winner = ?, rating_change = ?, finished_at = ? "
            "WHERE id = ?",
            (winner, change, time.time(), match.id),
        )
        how = "vote" if actor_id == 0 else "admin override"
        await self._audit(
            match.guild_id, actor_id, "match.finish",
            f"#{match.id} team {winner.upper()} won by {how} (+/-{change})",
        )
        match.status, match.winner, match.rating_change = "finished", winner, change
        return match

    async def _close_cancelled(self, match: Match, actor_id: int) -> None:
        await self.db.execute(
            "UPDATE matches SET status = 'cancelled', finished_at = ? WHERE id = ?",
            (time.time(), match.id),
        )
        how = "vote" if actor_id == 0 else "admin"
        await self._audit(match.guild_id, actor_id, "match.cancel", f"#{match.id} by {how}")
        match.status = "cancelled"

    # ---------- stats ----------

    async def leaderboard(self, guild_id: int, limit: int = 10):
        return await self.db.fetchall(
            "SELECT user_id, rating, wins, losses FROM players WHERE guild_id = ? "
            "ORDER BY rating DESC, wins DESC LIMIT ?",
            (guild_id, limit),
        )

    async def player(self, guild_id: int, user_id: int):
        row = await self.db.fetchone(
            "SELECT rating, wins, losses FROM players WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        if row is None:
            return {"rating": DEFAULT_RATING, "wins": 0, "losses": 0}
        return dict(row)

    async def recent_audit(self, guild_id: int, limit: int = 10):
        return await self.db.fetchall(
            "SELECT actor_id, action, detail, created_at FROM audit_log "
            "WHERE guild_id = ? ORDER BY id DESC LIMIT ?",
            (guild_id, limit),
        )

    # ---------- helpers ----------

    async def _rating(self, guild_id: int, user_id: int) -> int:
        row = await self.db.fetchone(
            "SELECT rating FROM players WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        )
        return row["rating"] if row else DEFAULT_RATING

    async def _ensure_player(self, guild_id: int, user_id: int) -> None:
        await self.db.execute(
            "INSERT OR IGNORE INTO players (guild_id, user_id) VALUES (?, ?)", (guild_id, user_id)
        )

    async def _in_other_queue(self, guild_id: int, channel_id: int, user_id: int) -> bool:
        row = await self.db.fetchone(
            "SELECT 1 FROM queue_members m JOIN queues q ON q.channel_id = m.channel_id "
            "WHERE q.guild_id = ? AND m.user_id = ? AND m.channel_id != ?",
            (guild_id, user_id, channel_id),
        )
        return row is not None

    async def _in_open_match(self, guild_id: int, user_id: int) -> bool:
        rows = await self.db.fetchall(
            "SELECT team_a, team_b FROM matches WHERE guild_id = ? AND status = 'open'",
            (guild_id,),
        )
        return any(user_id in json.loads(r["team_a"]) + json.loads(r["team_b"]) for r in rows)

    async def _audit(self, guild_id: int, actor_id: int, action: str, detail: str = "") -> None:
        """actor_id 0 means the bot did it itself (e.g. a match starting)."""
        await self.db.execute(
            "INSERT INTO audit_log (guild_id, actor_id, action, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (guild_id, actor_id, action, detail, time.time()),
        )
