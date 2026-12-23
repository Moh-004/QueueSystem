"""Queue panel: /queue commands plus the Join and Leave buttons."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from queuesystem.cogs.match_cog import VoteButton, vote_view
from queuesystem.core.service import JoinStatus
from queuesystem.utils.embeds import error_embed, info_embed, match_embed, queue_embed

if TYPE_CHECKING:
    from queuesystem.bot import QueueSystemBot

JOIN_ERRORS = {
    JoinStatus.ALREADY_IN: "You're already in this queue.",
    JoinStatus.IN_OTHER_QUEUE: "You're already in another queue on this server. Leave it first.",
    JoinStatus.IN_OPEN_MATCH: "You're still in an unfinished match. Vote on its result first.",
    JoinStatus.NO_QUEUE: "This queue no longer exists.",
}


class QueuePanel(discord.ui.View):
    """Persistent view: the buttons keep working after the bot restarts."""

    def __init__(self, bot: QueueSystemBot) -> None:
        super().__init__(timeout=None)
        self.bot = bot

    async def _rate_limited(self, interaction: discord.Interaction) -> bool:
        wait = self.bot.limiter.check(interaction.user.id)
        if wait:
            await interaction.response.send_message(
                embed=error_embed(f"Slow down! Try again in {wait}s."), ephemeral=True
            )
            return True
        return False

    async def _refresh(self, interaction: discord.Interaction) -> None:
        queue = await self.bot.service.get_queue(interaction.channel_id)
        members = await self.bot.service.members(interaction.channel_id)
        await interaction.response.edit_message(
            embed=queue_embed(queue["name"], queue["team_size"], members), view=self
        )

    @discord.ui.button(
        label="Join", emoji="✅", style=discord.ButtonStyle.success, custom_id="qs:queue:join"
    )
    async def join(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if await self._rate_limited(interaction):
            return
        result = await self.bot.service.join(
            interaction.guild_id, interaction.channel_id, interaction.user.id
        )

        if result.status in JOIN_ERRORS:
            await interaction.response.send_message(
                embed=error_embed(JOIN_ERRORS[result.status]), ephemeral=True
            )
            return

        await self._refresh(interaction)
        if result.status is JoinStatus.MATCH_STARTED and result.match:
            match = result.match
            pings = " ".join(f"<@{u}>" for u in match.players)
            await interaction.channel.send(
                content=f"Queue full! {pings}",
                embed=match_embed(match),
                view=vote_view(match.id),
                allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False),
            )

    @discord.ui.button(
        label="Leave", emoji="🚪", style=discord.ButtonStyle.secondary, custom_id="qs:queue:leave"
    )
    async def leave(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if await self._rate_limited(interaction):
            return
        if not await self.bot.service.leave(interaction.channel_id, interaction.user.id):
            await interaction.response.send_message(
                embed=error_embed("You're not in this queue."), ephemeral=True
            )
            return
        await self._refresh(interaction)


@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
class QueueCog(commands.GroupCog, group_name="queue", group_description="Set up and manage queues"):
    def __init__(self, bot: QueueSystemBot) -> None:
        self.bot = bot
        super().__init__()

    @app_commands.command(name="create", description="Create a queue panel in this channel")
    @app_commands.describe(name="Queue name, e.g. 'Ranked 5v5'", team_size="Players per team (1-8)")
    async def create(
        self,
        interaction: discord.Interaction,
        name: app_commands.Range[str, 1, 32],
        team_size: app_commands.Range[int, 1, 8],
    ) -> None:
        clean = await self.bot.service.create_queue(
            interaction.guild_id, interaction.channel_id, name, team_size, interaction.user.id
        )
        await interaction.response.send_message(
            embed=info_embed(f"Created queue **{clean}**."), ephemeral=True
        )
        panel = await interaction.channel.send(
            embed=queue_embed(clean, team_size, []), view=self.bot.queue_panel
        )
        await self.bot.service.set_panel_message(interaction.channel_id, panel.id)

    @app_commands.command(name="delete", description="Delete the queue in this channel")
    async def delete(self, interaction: discord.Interaction) -> None:
        ok = await self.bot.service.delete_queue(
            interaction.guild_id, interaction.channel_id, interaction.user.id
        )
        embed = info_embed("Queue deleted.") if ok else error_embed("There's no queue in this channel.")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="kick", description="Remove a player from this channel's queue")
    async def kick(self, interaction: discord.Interaction, member: discord.Member) -> None:
        ok = await self.bot.service.kick(
            interaction.guild_id, interaction.channel_id, member.id, interaction.user.id
        )
        embed = (
            info_embed(f"Removed {member.mention} from the queue.")
            if ok
            else error_embed(f"{member.mention} isn't in this queue.")
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: QueueSystemBot) -> None:
    bot.add_dynamic_items(VoteButton)
    await bot.add_cog(QueueCog(bot))
