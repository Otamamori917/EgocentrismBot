from typing import Final, Optional, Union
import discord
import clearing
import economy
import items
import safety
from games import busy_players, ChallengeView

TRADE_TIME: Final[int] = 180
TRADE_RULES: Final[str] = (
    '**Trading**\n'
    'Add items, equipment or lunar coins to your side, then both press **Confirm**.\n'
    'Any change clears both confirmations. You can offer nothing to receive a gift.'
)


def new_offer():
    return {'coins': 0, 'items': {}, 'equipment': None}


def offer_text(offer):
    lines = []
    if offer['coins']:
        lines.append(f"{offer['coins']} {economy.COIN}")
    lines += [f'{items.label(key)} x{amount}' for key, amount in offer['items'].items()]
    if offer['equipment']:
        lines.append(items.label(offer['equipment']))
    return '\n'.join(lines) or 'Nothing'


class CoinModal(discord.ui.Modal, title='Offer lunar coins'):
    amount = discord.ui.TextInput(label='How many coins? (0 removes them)', max_length=9)

    def __init__(self, view, user_id):
        super().__init__(timeout=TRADE_TIME)
        self.view = view
        self.user_id = user_id

    async def on_submit(self, interaction):
        text = self.amount.value.strip()
        owned = economy.get_coins(self.user_id)
        if self.view.is_finished():
            reply = 'That trade is over.'
        elif not text.isdecimal() or int(text) > owned:
            reply = f'Enter a whole number from 0 to {owned}.'
        else:
            self.view.offers[self.user_id]['coins'] = int(text)
            reply = 'Offer updated.'
        await interaction.response.send_message(reply, ephemeral=True)
        if reply == 'Offer updated.':
            await self.view.changed()


class OfferItemView(discord.ui.View):
    def __init__(self, trade, user_id, keys):
        super().__init__(timeout=TRADE_TIME)
        select = discord.ui.Select(placeholder='Add one of...', options=[
            discord.SelectOption(label=items.ALL[key][0], value=key,
                                 emoji=discord.PartialEmoji.from_str(items.icon(key)))
            for key in keys])

        async def callback(interaction):
            key = select.values[0]
            if trade.is_finished() or key not in trade.available(user_id):
                await interaction.response.edit_message(content="You can't add that.", view=None)
                return
            offer = trade.offers[user_id]
            if key in items.EQUIPMENT:
                offer['equipment'] = key
            else:
                offer['items'][key] = offer['items'].get(key, 0) + 1
            await interaction.response.edit_message(content=f'Added {items.label(key)}.', view=None)
            await trade.changed()

        select.callback = callback
        self.add_item(select)


class TradeView(discord.ui.View):
    def __init__(self, first, second, make_embed):
        super().__init__(timeout=TRADE_TIME)
        self.members = (first, second)
        self.make_embed = make_embed
        self.offers = {first.id: new_offer(), second.id: new_offer()}
        self.confirmed = set()
        self.note = 'Add to your side, then both confirm.'
        self.result = None
        self.message = None

    def embed(self):
        sides = '\n\n'.join(
            f"**{member.display_name}** {'✅' if member.id in self.confirmed else ''}\n"
            f"{offer_text(self.offers[member.id])}" for member in self.members)
        return self.make_embed(self.members[0], 'Trade', f'{self.note}\n\n{sides}')

    def available(self, user_id):
        offer = self.offers[user_id]
        keys = [key for key, amount in economy.get_items(user_id).items() if amount > offer['items'].get(key, 0)]
        equipment = economy.get_equipment(user_id)
        if equipment and offer['equipment'] != equipment:
            keys.append(equipment)
        return keys

    async def interaction_check(self, interaction):
        if interaction.user.id not in self.offers:
            await interaction.response.send_message("You're not in this trade.", ephemeral=True)
            return False
        return True

    async def changed(self, note='Offers changed. Both players need to confirm.'):
        self.confirmed.clear()
        self.note = note
        await self.message.edit(embed=self.embed(), view=self)

    @discord.ui.button(label='Add item', style=discord.ButtonStyle.primary)
    async def add_thing(self, interaction, button):
        keys = self.available(interaction.user.id)
        if not keys:
            await interaction.response.send_message('You have nothing left to add.', ephemeral=True)
            return
        await interaction.response.send_message(view=OfferItemView(self, interaction.user.id, keys), ephemeral=True)

    @discord.ui.button(label='Add coins', style=discord.ButtonStyle.primary)
    async def add_coins(self, interaction, button):
        await interaction.response.send_modal(CoinModal(self, interaction.user.id))

    @discord.ui.button(label='Clear mine', style=discord.ButtonStyle.secondary)
    async def clear_mine(self, interaction, button):
        self.offers[interaction.user.id] = new_offer()
        await interaction.response.defer()
        await self.changed()

    @discord.ui.button(label='Confirm', style=discord.ButtonStyle.success, row=1)
    async def confirm(self, interaction, button):
        await interaction.response.defer()
        if self.is_finished():
            return
        self.confirmed.add(interaction.user.id)
        if len(self.confirmed) < 2:
            await self.message.edit(embed=self.embed(), view=self)
            return
        first, second = (member.id for member in self.members)
        if self.offers[first] == new_offer() and self.offers[second] == new_offer():
            await self.changed('There is nothing to trade yet.')
            return
        error = economy.trade(first, self.offers[first], second, self.offers[second])
        if error:
            names = {member.id: member.display_name for member in self.members}
            await self.changed(error[1].format(names[error[0]]))
            return
        self.result = 'Trade complete!'
        self.stop()

    @discord.ui.button(label='Cancel', style=discord.ButtonStyle.danger, row=1)
    async def cancel(self, interaction, button):
        await interaction.response.defer()
        if not self.is_finished():
            self.result = 'Trade cancelled.'
            self.stop()


def register_trade(bot, create_fancy_embed):
    def make_embed(author, title, content):
        return create_fancy_embed(author, discord.Color.dark_red(), title, content)

    @bot.command()
    async def trade(ctx, other: Optional[Union[discord.Member, discord.User]] = None):
        async def say(text):
            await ctx.send(embed=make_embed(ctx.author, 'Trade', text))

        if other is None or ctx.guild is None:
            await say('Use `$trade @user` in a server.')
            return
        if other.bot or other.id == ctx.author.id:
            await say('Trade with another person.')
            return
        if ctx.author.id in busy_players or other.id in busy_players:
            await say('One of you is busy.')
            return

        busy_players.update((ctx.author.id, other.id))
        message = None
        try:
            challenge = ChallengeView(ctx.author, other, TRADE_RULES)
            text = f'{other.mention}, **{ctx.author.display_name}** wants to trade!'
            message = await ctx.send(embed=make_embed(ctx.author, 'Trade', text), view=challenge)
            clearing.hold(message)
            await challenge.wait()
            if not challenge.accepted:
                result = 'Trade declined.' if challenge.accepted is False else 'Trade request expired.'
                await safety.edit(message, embed=make_embed(ctx.author, 'Trade', result), view=None)
                return
            view = TradeView(ctx.author, other, make_embed)
            view.message = message
            await safety.edit(message, embed=view.embed(), view=view)
            await view.wait()
            if view.result == 'Trade complete!':
                view.note = view.result
                final = view.embed()
            else:
                final = make_embed(ctx.author, 'Trade', view.result or 'Trade timed out.')
            await safety.edit(message, embed=final, view=None)
        except discord.NotFound:
            print('A trade message was deleted, ending that trade')
        except (discord.HTTPException, *safety.FLAKY):
            await safety.give_up(ctx, message)
            raise
        finally:
            clearing.release(message)
            busy_players.difference_update((ctx.author.id, other.id))