import logging

import discord
from discord.ext import commands

log = logging.getLogger(__name__)


class ErrorHandlerCog(commands.Cog):
    # One place that replies to every command error, so each error gets one reply
    # (v1 had a handler in each cog, and the combined bot replied twice).
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_command_error(self, ctx, error):
        # errors raised inside a command arrive wrapped; unwrap to the real cause
        while hasattr(error, 'original'):
            error = error.original

        if isinstance(error, commands.CommandNotFound):
            return  # ignore typos and other bots' commands
        if isinstance(error, commands.NoPrivateMessage):
            message = 'This command only works in a server.'
        elif isinstance(error, commands.MissingPermissions):
            message = 'You don\'t have permission to use that command.'
        elif isinstance(error, commands.BotMissingPermissions):
            missing = ', '.join(p.replace('_', ' ') for p in error.missing_permissions)
            message = f'I\'m missing permissions I need for that: {missing}.'
        elif isinstance(error, commands.MemberNotFound):
            message = 'Member not found.'
        elif isinstance(error, commands.RangeError):
            if error.maximum is None:
                message = f'That number must be at least {error.minimum}.'
            else:
                message = f'That number must be between {error.minimum} and {error.maximum}.'
        elif isinstance(error, commands.MissingRequiredArgument):
            message = f'Missing `{error.param.name}`. Usage: `{self.usage(ctx)}`'
        elif isinstance(error, commands.BadArgument):
            message = f'Invalid argument. Usage: `{self.usage(ctx)}`'
        elif isinstance(error, commands.CommandOnCooldown):
            message = f'Slow down, try again in {error.retry_after:.0f}s.'
        elif isinstance(error, commands.CheckFailure):
            message = 'You can\'t use that command here.'
        elif isinstance(error, discord.Forbidden):
            message = ('I don\'t have permission to do that. Check my role is above the '
                       'member\'s and that I have the permissions this command needs.')
        else:
            log.error('Unhandled error in %s', ctx.command, exc_info=error)
            message = 'Something went wrong running that command.'

        # ephemeral: with slash commands only the person who ran it sees the error
        # (ignored for ! commands, which reply in the channel as before)
        await ctx.send(f'❌ {message}', ephemeral=True)

    @staticmethod
    def usage(ctx):
        command = ctx.command
        if command is None:
            return ''
        return f'{ctx.clean_prefix}{command.qualified_name} {command.signature}'.strip()


async def setup(bot):
    await bot.add_cog(ErrorHandlerCog(bot))
