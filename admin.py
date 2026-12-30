from typing import Union
import discord
import economy
import items
from games import busy_players


class WipeView(discord.ui.View):
    def __init__(self, owner_id):
        super().__init__(timeout=30)
        self.owner_id = owner_id
        self.confirmed = False

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This isn't your command.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label='Wipe', style=discord.ButtonStyle.danger)
    async def yes(self, interaction, button):
        self.confirmed = True
        await interaction.response.defer()
        self.stop()

    @discord.ui.button(label='Cancel', style=discord.ButtonStyle.secondary)
    async def no(self, interaction, button):
        await interaction.response.defer()
        self.stop()


def register_admin(bot, create_fancy_embed, owner_ids):
    async def reply(ctx, text):
        await ctx.send(embed=create_fancy_embed(ctx.author, discord.Color.dark_red(), 'Ego', text))

    def change(user_id, thing, amount):
        if thing == 'coins':
            if amount > 0:
                economy.add_coins(user_id, amount)
            else:
                economy.spend_coins(user_id, min(-amount, economy.get_coins(user_id)))
            return f'now has {economy.get_coins(user_id)} {economy.COIN}'
        if thing in items.EQUIPMENT:
            if amount > 0:
                economy.set_equipment(user_id, thing)
                return f'equipped {items.label(thing)}'
            if economy.get_equipment(user_id) != thing:
                return f"doesn't have {items.label(thing)}"
            economy.set_equipment(user_id, None)
            return f'lost {items.label(thing)}'
        total = economy.change_item(user_id, thing, amount)
        limit = f' (the limit is {items.LIMITS[thing]})' if total == items.LIMITS.get(thing) else ''
        return f'now has {total}x {items.label(thing)}{limit}'

    async def run(ctx, user, thing, amount, sign):
        if ctx.author.id not in owner_ids:
            await reply(ctx, "You don't have permission to use this command.")
            return
        key = thing.lower() if thing else None
        key = items.ALIASES.get(key, key)
        if user is None or (key != 'coins' and key not in items.ALL) or not 1 <= amount <= 1000:
            names = ', '.join(['coins', *items.ALL])
            await reply(ctx, f'Use `${ctx.command.name} @user <name> <amount 1-1000>`\nNames: {names}')
            return
        await reply(ctx, f'**{user.display_name}** {change(user.id, key, sign * amount)}')

    @bot.command()
    async def restock(ctx, user: Union[discord.Member, discord.User] = None):
        if ctx.author.id not in owner_ids:
            await reply(ctx, "You don't have permission to use this command.")
            return
        if user is None:
            await reply(ctx, 'Use `$restock @user`')
            return
        economy.reset_timer(user.id, 'lookaround')
        await reply(ctx, f"**{user.display_name}**'s look around uses are restocked.")

    @bot.command()
    async def wipe(ctx, user: Union[discord.Member, discord.User] = None):
        if ctx.author.id not in owner_ids:
            await reply(ctx, "You don't have permission to use this command.")
            return
        if user is None:
            await reply(ctx, 'Use `$wipe @user`')
            return

        def embed(text):
            return create_fancy_embed(ctx.author, discord.Color.dark_red(), 'Ego', text)

        view = WipeView(ctx.author.id)
        text = f"Wipe **{user.display_name}**'s coins, items, equipment and timers? This can't be undone."
        message = await ctx.send(embed=embed(text), view=view)
        await view.wait()
        if not view.confirmed:
            result = 'Wipe cancelled.'
        elif user.id in busy_players:
            result = f'**{user.display_name}** is in a game or trade. Try again after it ends.'
        else:
            economy.wipe(user.id)
            result = f'**{user.display_name}** has been wiped.'
        await message.edit(embed=embed(result), view=None)

    @bot.command()
    async def looklimit(ctx):
        if ctx.author.id not in owner_ids:
            await reply(ctx, "You don't have permission to use this command.")
            return
        economy.look_limit_enabled = not economy.look_limit_enabled
        await reply(ctx, f"Look around limit: {'on' if economy.look_limit_enabled else 'off'}")

    @bot.command()
    async def give(ctx, user: Union[discord.Member, discord.User] = None, thing: str = None, amount: int = 1):
        await run(ctx, user, thing, amount, 1)

    @bot.command()
    async def take(ctx, user: Union[discord.Member, discord.User] = None, thing: str = None, amount: int = 1):
        await run(ctx, user, thing, amount, -1)