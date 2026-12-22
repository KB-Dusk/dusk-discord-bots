import logging
import os

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

log = logging.getLogger('dusk')


class DuskBot(commands.Bot):
    # Shared setup for every entry point, so the bots only differ in which cogs they load.
    def __init__(self, label, extensions):
        intents = discord.Intents.default()
        intents.message_content = True  # needed for ! commands and auto-moderation
        intents.members = True          # needed for member lookups and the leaderboard
        super().__init__(
            command_prefix='!',
            intents=intents,
            # slash commands only show up in servers, never in DMs
            allowed_contexts=app_commands.AppCommandContext(guild=True),
        )
        self.label = label
        self.initial_extensions = ['cogs.errors', *extensions]

    async def setup_hook(self):
        # runs once, after login and before the bot connects to Discord
        for extension in self.initial_extensions:
            await self.load_extension(extension)
            log.info('Loaded %s', extension)
        await self.sync_slash_commands()

    async def sync_slash_commands(self):
        # Sends the slash command list to Discord. With TEST_GUILD_ID set, they go to that
        # one server and appear straight away; without it they go to every server.
        test_guild_id = os.getenv('TEST_GUILD_ID')
        if test_guild_id:
            guild = discord.Object(id=int(test_guild_id))
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info('Synced %d slash commands to test server %s', len(synced), test_guild_id)
        else:
            synced = await self.tree.sync()
            log.info('Synced %d slash commands to all servers', len(synced))

    async def on_ready(self):
        log.info('%s is online as %s', self.label, self.user)


def run_bot(label, extensions):
    load_dotenv()
    token = os.getenv('TOKEN')
    if not token:
        raise SystemExit('TOKEN is not set. Add it to .env, or as a Codespaces secret.')
    # bot.run also sets up logging, so errors and connection info show in the terminal
    DuskBot(label, extensions).run(token)
