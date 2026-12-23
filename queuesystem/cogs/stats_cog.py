"""Leaderboard, player stats and the admin audit log."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from queuesystem.utils.embeds import BRAND, info_embed

if TYPE_CHECKING:
    from queuesystem.bot import QueueSystemBot

MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


class StatsCog(commands.Cog):
    def __init__(self, bot: QueueSystemBot) -> None:
        self.bot = bot

    @app_commands.command(name="leaderboard", description="Top players on this server")
    @app_commands.guild_only()
    async def leaderboard(self, interaction: discord.Interaction) -> None:
        rows = await self.bot.service.leaderboard(interaction.guild_id)
        if not rows:
            await interaction.response.send_message(embed=info_embed("No matches played yet."))
            return
        lines = [
            f"{MEDALS.get(i, f'`#{i}`')} <@{r['user_id']}> · **{r['rating']}** "
            f"({r['wins']}W / {r['losses']}L)"
            for i, r in enumerate(rows, start=1)
        ]
        embed = discord.Embed(title="🏆  Leaderboard", description="\n".join(lines), colour=BRAND)
        await interaction.response.send_message(
            embed=embed, allowed_mentions=discord.AllowedMentions.none()
        )

    @app_commands.command(name="stats", description="See a player's rating and record")
    @app_commands.guild_only()
    async def stats(self, interaction: discord.Interaction, member: discord.Member | None = None) -> None:
        member = member or interaction.user
        p = await self.bot.service.player(interaction.guild_id, member.id)
        games = p["wins"] + p["losses"]
        win_rate = f"{p['wins'] / games:.0%}" if games else "-"
        embed = discord.Embed(title=f"📊  {member.display_name}", colour=BRAND)
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="Rating", value=str(p["rating"]))
        embed.add_field(name="Record", value=f"{p['wins']}W / {p['losses']}L")
        embed.add_field(name="Win rate", value=win_rate)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="audit", description="Recent admin and match actions")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def audit(self, interaction: discord.Interaction) -> None:
        rows = await self.bot.service.recent_audit(interaction.guild_id, limit=15)
        if not rows:
            await interaction.response.send_message(embed=info_embed("Nothing logged yet."), ephemeral=True)
            return
        lines = []
        for r in rows:
            actor = "bot" if r["actor_id"] == 0 else f"<@{r['actor_id']}>"
            lines.append(f"<t:{int(r['created_at'])}:R> · `{r['action']}` · {actor} · {r['detail']}")
        embed = discord.Embed(title="🧾  Audit log", description="\n".join(lines), colour=BRAND)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: QueueSystemBot) -> None:
    await bot.add_cog(StatsCog(bot))
