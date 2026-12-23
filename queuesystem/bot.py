"""Entry point: `python -m queuesystem`."""

from __future__ import annotations

import logging
import os

import discord
from discord.ext import commands
from dotenv import load_dotenv

from queuesystem.cogs.queue_cog import QueuePanel
from queuesystem.core.service import QueueService
from queuesystem.db import Database
from queuesystem.utils.ratelimit import RateLimiter

log = logging.getLogger("queuesystem")

EXTENSIONS = (
    "queuesystem.cogs.queue_cog",
    "queuesystem.cogs.match_cog",
    "queuesystem.cogs.stats_cog",
)


class QueueSystemBot(commands.Bot):
    def __init__(self, db_path: str, dev_guild_id: int | None = None) -> None:
        # Only the default intents: the bot runs on slash commands and buttons,
        # so it never needs to read message content or the member list.
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=discord.Intents.default(),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.db = Database(db_path)
        self.service = QueueService(self.db)
        self.limiter = RateLimiter(max_actions=5, per_seconds=10)
        self.dev_guild_id = dev_guild_id
        self.queue_panel: QueuePanel

    async def setup_hook(self) -> None:
        await self.db.connect()
        self.queue_panel = QueuePanel(self)
        self.add_view(self.queue_panel)
        for ext in EXTENSIONS:
            await self.load_extension(ext)

        if self.dev_guild_id:
            # Syncing to one test server is instant; global sync can take a while.
            guild = discord.Object(id=self.dev_guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()
        log.info("Slash commands synced")

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s)", self.user, self.user.id if self.user else "?")

    async def close(self) -> None:
        await self.db.close()
        await super().close()


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise SystemExit("DISCORD_TOKEN is not set. Copy .env.example to .env and add your bot token.")

    dev_guild = os.getenv("DEV_GUILD_ID")
    bot = QueueSystemBot(
        db_path=os.getenv("DATABASE_PATH", "queuesystem.db"),
        dev_guild_id=int(dev_guild) if dev_guild else None,
    )
    bot.run(token, log_handler=None)


if __name__ == "__main__":
    main()
