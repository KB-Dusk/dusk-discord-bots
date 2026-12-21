from datetime import datetime

import discord
from discord.ext import commands
from cogs.database import get_database

# how many warnings !warnings lists before summarising the rest
WARNINGS_SHOWN = 10


class ModerationCog(commands.Cog):
    def __init__(self, bot):
        # runs when the cog is loaded, gives it access to the bot and the shared database
        self.bot = bot
        self.db = get_database()

    async def cog_check(self, ctx):
        # every command here needs a server: data is stored per server
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    def hierarchy_problem(self, ctx, member, bot_acts=True):
        # returns why the moderator (or the bot) can't act on this member, or None if they can
        guild = ctx.guild
        if member == ctx.author:
            return 'You can\'t use that on yourself.'
        if member == guild.me:
            return 'I can\'t use that on myself.'
        if member.id == guild.owner_id:
            return 'You can\'t use that on the server owner.'
        if ctx.author.id != guild.owner_id and member.top_role >= ctx.author.top_role:
            return f'{member.display_name}\'s highest role is the same as or above yours.'
        if bot_acts and member.top_role >= guild.me.top_role:
            return f'{member.display_name}\'s highest role is the same as or above mine, so I can\'t act on them.'
        return None

    # --- KICK ---
    @commands.command()
    @commands.has_permissions(kick_members=True)
    @commands.bot_has_permissions(kick_members=True)
    async def kick(self, ctx, member: discord.Member, *, reason="No reason given"):
        # kicks the member from the server
        problem = self.hierarchy_problem(ctx, member)
        if problem:
            await ctx.send(f'❌ {problem}')
            return
        await member.kick(reason=f'{reason} (by {ctx.author})')
        await ctx.send(f'✅ {member.name} has been kicked. Reason: {reason}')

    # --- BAN ---
    @commands.command()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def ban(self, ctx, member: discord.Member, *, reason="No reason given"):
        # bans the member permanently
        problem = self.hierarchy_problem(ctx, member)
        if problem:
            await ctx.send(f'❌ {problem}')
            return
        await member.ban(reason=f'{reason} (by {ctx.author})')
        await ctx.send(f'🔨 {member.name} has been banned. Reason: {reason}')

    # --- WARN ---
    @commands.command()
    @commands.has_permissions(kick_members=True)
    async def warn(self, ctx, member: discord.Member, *, reason="No reason given"):
        # saves the warning to the database then reports the total
        # (the bot only records it, so only the moderator's rank matters)
        problem = self.hierarchy_problem(ctx, member, bot_acts=False)
        if problem:
            await ctx.send(f'❌ {problem}')
            return
        count = self.db.add_warning(ctx.guild.id, member.id, reason, ctx.author.id)
        await ctx.send(f'⚠️ {member.name} has been warned. Reason: {reason} (Total warnings: {count})')

    # --- WARNINGS ---
    @commands.command()
    async def warnings(self, ctx, member: discord.Member = None):
        # members can see their own warnings; moderators can see anyone's
        member = member or ctx.author
        if member != ctx.author and not ctx.author.guild_permissions.kick_members:
            raise commands.MissingPermissions(['kick_members'])

        all_warnings = self.db.get_warnings(ctx.guild.id, member.id)
        if not all_warnings:
            await ctx.send(f'{member.name} has no warnings.')
            return

        # newest last; long lists show only the most recent ones
        shown = all_warnings[-WARNINGS_SHOWN:]
        first_number = len(all_warnings) - len(shown) + 1
        lines = []
        for number, (reason, moderator_id, created_at) in enumerate(shown, start=first_number):
            when = int(datetime.fromisoformat(created_at).timestamp())
            by = f' by <@{moderator_id}>' if moderator_id else ''
            lines.append(f'**{number}.** {reason}{by}, <t:{when}:R>')

        embed = discord.Embed(
            title=f'⚠️ Warnings for {member.name} ({len(all_warnings)})',
            description='\n'.join(lines),
            color=discord.Color.orange()
        )
        if len(all_warnings) > len(shown):
            embed.set_footer(text=f'Showing the latest {len(shown)}.')
        await ctx.send(embed=embed)

    # --- CLEAR WARNINGS ---
    @commands.command()
    @commands.has_permissions(kick_members=True)
    async def clearwarnings(self, ctx, member: discord.Member):
        # wipes all of that member's warnings in this server
        removed = self.db.clear_warnings(ctx.guild.id, member.id)
        await ctx.send(f'✅ Cleared {removed} warning(s) for {member.name}.')

    # --- CLEAR MESSAGES ---
    @commands.command()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def clear(self, ctx, amount: commands.Range[int, 1, 100]):
        # deletes X messages plus the command message itself
        deleted = await ctx.channel.purge(limit=amount + 1)
        await ctx.send(f'🧹 Cleared {max(len(deleted) - 1, 0)} messages.', delete_after=3)


async def setup(bot):
    await bot.add_cog(ModerationCog(bot))
