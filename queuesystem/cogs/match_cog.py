"""Match voting buttons and admin /match commands."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from queuesystem.core.service import VoteStatus
from queuesystem.utils.embeds import error_embed, info_embed, match_embed, result_embed

if TYPE_CHECKING:
    from queuesystem.bot import QueueSystemBot

CHOICES = {
    "a": ("Team A won", "🔵", discord.ButtonStyle.primary),
    "b": ("Team B won", "🔴", discord.ButtonStyle.danger),
    "cancel": ("Cancel match", "🚫", discord.ButtonStyle.secondary),
}


class VoteButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"qs:vote:(?P<match_id>\d+):(?P<choice>a|b|cancel)",
):
    """The match ID lives in the button's custom_id, so votes keep working after a restart.

    The regex only accepts digits and a fixed set of choices, so a forged
    custom_id can't smuggle anything odd into the vote logic.
    """

    def __init__(self, match_id: int, choice: str) -> None:
        label, emoji, style = CHOICES[choice]
        super().__init__(
            discord.ui.Button(
                label=label, emoji=emoji, style=style, custom_id=f"qs:vote:{match_id}:{choice}"
            )
        )
        self.match_id = match_id
        self.choice = choice

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str]
    ) -> VoteButton:
        return cls(int(match["match_id"]), match["choice"])

    async def callback(self, interaction: discord.Interaction) -> None:
        bot: QueueSystemBot = interaction.client  # type: ignore[assignment]
        wait = bot.limiter.check(interaction.user.id)
        if wait:
            await interaction.response.send_message(
                embed=error_embed(f"Slow down! Try again in {wait}s."), ephemeral=True
            )
            return

        result = await bot.service.vote(self.match_id, interaction.user.id, self.choice)

        if result.status is VoteStatus.NOT_A_PLAYER:
            await interaction.response.send_message(
                embed=error_embed("Only players in this match can vote."), ephemeral=True
            )
        elif result.status is VoteStatus.MATCH_CLOSED:
            await interaction.response.send_message(
                embed=error_embed("This match is already over."), ephemeral=True
            )
        elif result.status is VoteStatus.RECORDED:
            await interaction.response.edit_message(
                embed=match_embed(result.match, result.tally, result.needed)
            )
        else:  # FINISHED or CANCELLED
            await interaction.response.edit_message(embed=result_embed(result.match), view=None)


def vote_view(match_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for choice in CHOICES:
        view.add_item(VoteButton(match_id, choice))
    return view


@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
class MatchCog(commands.GroupCog, group_name="match", group_description="Admin tools for matches"):
    def __init__(self, bot: QueueSystemBot) -> None:
        self.bot = bot
        super().__init__()

    @app_commands.command(name="override", description="Set a match result (for disputes)")
    @app_commands.choices(
        winner=[
            app_commands.Choice(name="Team A", value="a"),
            app_commands.Choice(name="Team B", value="b"),
        ]
    )
    async def override(
        self,
        interaction: discord.Interaction,
        match_id: app_commands.Range[int, 1],
        winner: app_commands.Choice[str],
    ) -> None:
        match = await self.bot.service.force_result(
            interaction.guild_id, match_id, winner.value, interaction.user.id
        )
        if match is None:
            await interaction.response.send_message(
                embed=error_embed(f"No open match #{match_id} on this server."), ephemeral=True
            )
            return
        await interaction.response.send_message(embed=result_embed(match))

    @app_commands.command(name="cancel", description="Cancel an open match without changing ratings")
    async def cancel(self, interaction: discord.Interaction, match_id: app_commands.Range[int, 1]) -> None:
        match = await self.bot.service.cancel(interaction.guild_id, match_id, interaction.user.id)
        if match is None:
            await interaction.response.send_message(
                embed=error_embed(f"No open match #{match_id} on this server."), ephemeral=True
            )
            return
        await interaction.response.send_message(embed=info_embed(f"Match #{match_id} cancelled."))


async def setup(bot: QueueSystemBot) -> None:
    await bot.add_cog(MatchCog(bot))
