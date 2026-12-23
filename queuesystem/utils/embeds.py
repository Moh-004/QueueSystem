"""Discord embeds, kept in one place so the bot looks consistent."""

from __future__ import annotations

import discord

from queuesystem.core.service import Match

BRAND = discord.Colour.from_rgb(88, 101, 242)
SUCCESS = discord.Colour.from_rgb(67, 181, 129)
DANGER = discord.Colour.from_rgb(240, 71, 71)
MUTED = discord.Colour.from_rgb(114, 118, 125)


def _mentions(user_ids: list[int]) -> str:
    return "\n".join(f"<@{u}>" for u in user_ids) or "*empty*"


def queue_embed(name: str, team_size: int, members: list[int]) -> discord.Embed:
    capacity = team_size * 2
    filled = len(members)
    bar = "🟦" * filled + "⬛" * (capacity - filled)
    embed = discord.Embed(
        title=f"🎮  {name}  ·  {team_size}v{team_size}",
        description=f"{bar}\n**{filled}/{capacity}** players in queue",
        colour=BRAND,
    )
    embed.add_field(name="Players", value=_mentions(members), inline=False)
    embed.set_footer(text="Teams are balanced by rating when the queue fills")
    return embed


def match_embed(match: Match, tally: dict[str, int] | None = None, needed: int = 0) -> discord.Embed:
    embed = discord.Embed(
        title=f"⚔️  Match #{match.id}",
        description="Play your game, then vote for the winner below.\n"
        "A result counts once a **majority of players** agree.",
        colour=BRAND,
    )
    embed.add_field(name="🔵  Team A", value=_mentions(match.team_a), inline=True)
    embed.add_field(name="🔴  Team B", value=_mentions(match.team_b), inline=True)
    if tally:
        embed.add_field(
            name=f"Votes (need {needed})",
            value=f"Team A: **{tally['a']}** · Team B: **{tally['b']}** · Cancel: **{tally['cancel']}**",
            inline=False,
        )
    return embed


def result_embed(match: Match) -> discord.Embed:
    if match.status == "cancelled":
        return discord.Embed(
            title=f"🚫  Match #{match.id} cancelled",
            description="No ratings were changed.",
            colour=MUTED,
        )
    won = "A" if match.winner == "a" else "B"
    winners = match.team_a if match.winner == "a" else match.team_b
    losers = match.team_b if match.winner == "a" else match.team_a
    embed = discord.Embed(title=f"🏆  Match #{match.id}: Team {won} wins!", colour=SUCCESS)
    embed.add_field(name=f"Winners  (+{match.rating_change})", value=_mentions(winners), inline=True)
    embed.add_field(name=f"Losers  (-{match.rating_change})", value=_mentions(losers), inline=True)
    return embed


def error_embed(message: str) -> discord.Embed:
    return discord.Embed(description=f"⚠️  {message}", colour=DANGER)


def info_embed(message: str) -> discord.Embed:
    return discord.Embed(description=message, colour=BRAND)
