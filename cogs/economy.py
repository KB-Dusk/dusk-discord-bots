import discord
from discord import app_commands
from discord.ext import commands
from cogs.database import get_database
from datetime import datetime, timezone

DAILY_REWARD = 100
DAILY_COOLDOWN = 86400  # seconds (24 hours)


class EconomyCog(commands.Cog):
    def __init__(self, bot):
        # runs when the cog is loaded, gives it access to the bot and the shared database
        self.bot = bot
        self.db = get_database()

    async def cog_check(self, ctx):
        # coins, shops and leaderboards are per server, so these need a server
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    # --- BALANCE ---
    @commands.hybrid_command(description='Check your coin balance, or someone else\'s')
    @app_commands.describe(member='Whose balance to check (leave empty for your own)')
    async def balance(self, ctx, member: discord.Member = None):
        # if no member is mentioned, check the command author's balance
        member = member or ctx.author
        balance = self.db.get_balance(ctx.guild.id, member.id)
        embed = discord.Embed(
            title=f'💰 {member.name}\'s Balance',
            description=f'**{balance} coins**',
            color=discord.Color.gold()
        )
        await ctx.send(embed=embed)

    # --- DAILY ---
    @commands.hybrid_command(description='Claim your daily coins (once every 24 hours)')
    async def daily(self, ctx):
        # gives the user DAILY_REWARD coins once every 24 hours
        last_daily = self.db.get_last_daily(ctx.guild.id, ctx.author.id)

        if last_daily:
            # calculates how much time has passed since last claim
            last_time = datetime.fromisoformat(last_daily)
            now = datetime.now(timezone.utc)
            seconds_left = DAILY_COOLDOWN - (now - last_time).total_seconds()

            if seconds_left > 0:
                # converts remaining seconds into hours and minutes
                hours = int(seconds_left // 3600)
                minutes = int((seconds_left % 3600) // 60)
                await ctx.send(f'⏰ {ctx.author.name}, you already claimed your daily! Come back in **{hours}h {minutes}m**.', ephemeral=True)
                return

        # gives coins and updates the cooldown timestamp together
        self.db.claim_daily(ctx.guild.id, ctx.author.id, DAILY_REWARD)
        embed = discord.Embed(
            title='✅ Daily Claimed!',
            description=f'{ctx.author.name} received **{DAILY_REWARD} coins**!',
            color=discord.Color.green()
        )
        await ctx.send(embed=embed)

    # --- PAY ---
    @commands.hybrid_command(description='Send some of your coins to another member')
    @app_commands.describe(member='Who to pay', amount='How many coins to send')
    async def pay(self, ctx, member: discord.Member, amount: commands.Range[int, 1]):
        # transfers coins from the command author to another member
        if member == ctx.author:
            await ctx.send('❌ You cannot pay yourself.', ephemeral=True)
            return
        if member.bot:
            await ctx.send('❌ You cannot pay a bot.', ephemeral=True)
            return
        if not self.db.transfer(ctx.guild.id, ctx.author.id, member.id, amount):
            balance = self.db.get_balance(ctx.guild.id, ctx.author.id)
            await ctx.send(f'❌ You don\'t have enough coins. Your balance: **{balance} coins**.', ephemeral=True)
            return
        embed = discord.Embed(
            title='💸 Transfer Successful',
            description=f'{ctx.author.name} sent **{amount} coins** to {member.name}.',
            color=discord.Color.blue()
        )
        await ctx.send(embed=embed)

    # --- SHOP ---
    @commands.hybrid_command(description='See what is for sale in this server\'s shop')
    async def shop(self, ctx):
        # displays all items in this server's shop, cheapest first
        items = self.db.get_shop(ctx.guild.id)
        if not items:
            await ctx.send('🛒 The shop is empty.')
            return
        embed = discord.Embed(
            title='🛒 Shop',
            color=discord.Color.purple()
        )
        for item_name, price, description in items:
            embed.add_field(
                name=f'{item_name} — {price} coins',
                value=description,
                inline=False
            )
        await ctx.send(embed=embed)

    # --- BUY ---
    @commands.hybrid_command(description='Buy an item from the shop')
    @app_commands.describe(item_name='The item to buy (capitals don\'t matter)')
    async def buy(self, ctx, *, item_name: str):
        # attempts to purchase an item from the shop (capitals don't matter)
        result, name = self.db.buy_item(ctx.guild.id, ctx.author.id, item_name)
        if result == 'item_not_found':
            await ctx.send(f'❌ Item **{item_name}** not found in the shop.', ephemeral=True)
        elif result == 'insufficient_funds':
            balance = self.db.get_balance(ctx.guild.id, ctx.author.id)
            await ctx.send(f'❌ Not enough coins. Your balance: **{balance} coins**.', ephemeral=True)
        else:
            embed = discord.Embed(
                title='✅ Purchase Successful',
                description=f'{ctx.author.name} bought **{name}**!',
                color=discord.Color.green()
            )
            await ctx.send(embed=embed)

    # --- INVENTORY ---
    @commands.hybrid_command(description='See the items you own, or someone else\'s')
    @app_commands.describe(member='Whose inventory to show (leave empty for your own)')
    async def inventory(self, ctx, member: discord.Member = None):
        # shows all items a user owns
        member = member or ctx.author
        items = self.db.get_inventory(ctx.guild.id, member.id)
        if not items:
            await ctx.send(f'🎒 {member.name} has no items.')
            return
        item_list = '\n'.join([f'• {item[0]}' for item in items])
        embed = discord.Embed(
            title=f'🎒 {member.name}\'s Inventory',
            description=item_list,
            color=discord.Color.orange()
        )
        await ctx.send(embed=embed)

    # --- LEADERBOARD ---
    @commands.hybrid_command(description='The 10 richest members of this server')
    async def leaderboard(self, ctx):
        # shows the top 10 richest members of this server
        rows = self.db.get_leaderboard(ctx.guild.id)
        if not rows:
            await ctx.send('📊 No users found.')
            return
        embed = discord.Embed(
            title='🏆 Leaderboard',
            color=discord.Color.gold()
        )
        for i, (user_id, balance) in enumerate(rows):
            # members are cached (members intent), so no extra API call per row
            member = ctx.guild.get_member(int(user_id))
            name = member.display_name if member else 'Former member'
            embed.add_field(
                name=f'{i+1}. {name}',
                value=f'{balance} coins',
                inline=False
            )
        await ctx.send(embed=embed)

    # --- ADD SHOP ITEM (admin only) ---
    @commands.hybrid_command(description='Add an item to this server\'s shop (admins only)')
    @app_commands.describe(
        price='Cost in coins',
        item_name='Item name (for ! commands, use quotes for several words: "Gold Badge")',
        description='What the item is'
    )
    @app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def additem(self, ctx, price: commands.Range[int, 1], item_name: str, *, description: str):
        # allows admins to add items to this server's shop
        if not self.db.add_shop_item(ctx.guild.id, item_name, price, description):
            await ctx.send(f'❌ The shop already has an item called **{item_name}**.', ephemeral=True)
            return
        await ctx.send(f'✅ Added **{item_name}** to the shop for **{price} coins**.')


async def setup(bot):
    await bot.add_cog(EconomyCog(bot))
