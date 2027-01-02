import asyncio
from typing import Final
import discord
import clearing
import empact
import enemies
import items
from replies import Window, open_window


DESCRIPTIONS: Final[dict] = {
    'purity': 'Your chance effects get 1 reroll (+1 per extra) and keep the best result. This covers your hits, '
              'item and equipment chances, and finding nothing on a look around.',
    'convergence': 'Your secondary can be used 1 more time in a turn (+1 per extra), but each use takes 1 more '
                   'round to recharge (+1 per extra). Spent uses all come back together. Orbit is your secondary; ',
    'ego': 'Your base damage is 0.4 higher (+0.4 per extra) but your hits have 10% less chance to hit (+5% per '
           'extra), Hit chance cannot drop below 10%.',
    'tithe': 'Your Guard raises a forcefield instead, costing no bombs. It is as large as your max health. '
             'it takes everything that round, and keeps its damage until the battle ends. At '
             '100% it resists 10% of damage (+2% per extra, up to 90%), fading as it drains.',
    'transcendence': 'All your health becomes shield and you get 10% more (+5% per extra). They regain 5% '
                     'each round you are not hit, but it cannot be healed.',
    'light_pauldron': 'Use your equipment 1 more time per fight (+1 per extra), with at least 2 rounds between uses.',
    'stone_pauldron': 'Guarding is 10% stronger (+5% per extra)',
    'corpsebloom': 'Each successful hit has a 10% chance (+2% per extra) to heal 1 health. All your healing, '
                   'arrives a round late.',
    'crown': 'Lunar coins you earn are doubled (+0.25x per extra) and coins you lose are doubled (+0.25x per extra). '
             'Buying, selling and trading are not affected.',
    'glass': 'Every hit that does damage has a 5% chance (+5% per extra) to hit once more, but you lose 0.5 max '
             'health (+0.5 per extra). You can hold up to 19.',
    'pearl': 'Gain 0.5 max health (+0.5 per extra). Only from a Cleansing Pool. Cannot be sold.',
    'irradiant': 'Health and damage are 10% higher (+5% per extra), applied after all other items. Hit and item '
                 'chances are 5% higher, with each extra adding less, up to 25%. '
                 'Only from a Cleansing Pool. Cannot be sold.',
    'gland': "Summon a Beetle Guard ally. Takes your turn, 1 use per fight (+1 per extra), up to 2 guards at once, "
             '8 round recharge, not in the first 3 rounds. Drops from the Beetle Queen. Can be traded, not sold.',
    'armor': "Each time you're hit you gain Rage until the battle ends: +1% damage and hit chance (+1% per extra). "
             "Rage can't raise hit chance above 80%. Drops from the Elder Lemurian. Can be traded, not sold.",
    'planula': 'When you take damage, 20% chance to heal 10% (+3.5% per extra) of it. Drops from the Grandparent. '
               'Can be traded, not sold.',
    'disciple': 'When you Wait, send 1-2 minor wisps (+1 to the max per extra). Each has a 50% chance to hit for 300% of your base '
                'damage, then stays 1 round with a 15% chance to hit again for 100%.'
                'Drops from the Grovetender. Can be '
                'traded, not sold.',
    'effigyofgrief': 'Each enemy has a 50% chance (25% if already crippled) to be crippled for 8 rounds, making its '
                     'cooldowns 1 round longer. Repeat uses stack and all end with the first. Does not take your turn.',
    'hellfire': 'Ends your turn. For 8 rounds, every enemy has a 40% chance each round to take 2 burn damage. '
                'Repeat uses stack and all end with the first.',
    'totem': '20% chance that the winner of this battle gets a random item. The totem is used up. '
             'Does not take your turn.',
}


CATEGORIES: Final[dict] = {
    'Lunar': tuple(key for key in items.ITEMS if key not in items.SPECIAL),
    'Lunar Equipment': tuple(items.EQUIPMENT),
    'Boss': items.SPECIAL,
}
FAMILY_LINES: Final[dict] = {
    'Lemurian': (('lemurian', 'elder'), "The ground's temperature begins to rise.."),
    'Beetle': (('beetle', 'guard', 'queen'), 'The ground begins to shift beneath you..'),
    'Planula': (('child', 'parent', 'grandparent'), 'The earth shifts and changes..'),
    'Wisp': (('lesser', 'greater', 'grovetender'), 'The air begins to burn..'),
    'Chimera': (empact.LUNAR, 'The bulwark begins to falter..'),
}


def describe(key):
    return f'**{items.label(key)}**\n{DESCRIPTIONS[key]}'


class LogbookView(Window):
    def __init__(self, owner, make_embed, channel_id):
        super().__init__(owner, channel_id, 'logbook')
        self.make_embed = make_embed
        self.tab = 'items'
        self.group = {'items': 'Lunar', 'enemies': 'Lemurian'}
        self.show_list()

    def list_embed(self):
        group = self.group[self.tab]
        if self.tab == 'items':
            text = f'**{group}**\nPick one to read about it.'
        else:
            text = f'**{group}**\n*{FAMILY_LINES[group][1]}*\n\nPick an enemy to read about it.'
        return self.make_embed(self.owner, 'Logbook', text)

    def add_button(self, label, callback, style, row, emoji=None):
        button = discord.ui.Button(label=label, style=style, row=row, emoji=emoji)
        button.callback = callback
        self.add_item(button)

    def show_list(self):
        self.clear_items()
        for tab, label in (('items', 'Items'), ('enemies', 'Enemies')):
            style = discord.ButtonStyle.primary if tab == self.tab else discord.ButtonStyle.secondary
            self.add_button(label, self.make_tab(tab), style, 0)
        for group in (CATEGORIES if self.tab == 'items' else FAMILY_LINES):
            style = discord.ButtonStyle.success if group == self.group[self.tab] else discord.ButtonStyle.secondary
            self.add_button(group, self.make_group(group), style, 1)
        if self.tab == 'items':
            for index, key in enumerate(CATEGORIES[self.group['items']]):
                self.add_button(items.ALL[key][0], self.make_item(key), discord.ButtonStyle.secondary,
                                2 + index // 5, discord.PartialEmoji.from_str(items.icon(key)))
        else:
            for index, key in enumerate(FAMILY_LINES[self.group['enemies']][0]):
                enemy = enemies.ENEMIES[key]
                self.add_button(enemy['name'], self.make_enemy(key), discord.ButtonStyle.secondary, 2 + index // 5,
                                discord.PartialEmoji.from_str(enemy['emoji']))
        self.add_button('Close logbook', self.close, discord.ButtonStyle.danger, 4)

    def make_group(self, group):
        async def callback(interaction):
            self.group[self.tab] = group
            self.show_list()
            await interaction.response.edit_message(embed=self.list_embed(), view=self)

        return callback

    def make_tab(self, tab):
        async def callback(interaction):
            self.tab = tab
            self.show_list()
            await interaction.response.edit_message(embed=self.list_embed(), view=self)

        return callback

    async def show_page(self, interaction, title, text):
        self.clear_items()
        self.add_button('Back', self.back, discord.ButtonStyle.primary, 0)
        await interaction.response.edit_message(embed=self.make_embed(self.owner, title, text), view=self)

    def make_item(self, key):
        async def callback(interaction):
            rare = items.ALL[key][2]
            kind = 'Equipment (1 use per fight)' if key in items.EQUIPMENT else 'Passive item'
            if key == 'totem':
                kind = 'Equipment (consumed on use)'
            if key in items.SPECIAL:
                kind = 'Boss item'
            await self.show_page(interaction, items.label(key),
                                 f'*{"Rare " if rare else ""}{kind}*\n\n{DESCRIPTIONS[key]}')

        return callback

    def make_enemy(self, key):
        async def callback(interaction):
            enemy = enemies.ENEMIES[key]
            from lookaround import BOSS_CHANCE, BOSS_DROPS
            text = enemies.describe(key)
            if key in BOSS_DROPS:
                text += f'\n\n**Drops:** {items.label(BOSS_DROPS[key])} ({BOSS_CHANCE:.0%} when defeated)'
            await self.show_page(interaction, f'{enemy["emoji"]} {enemy["name"]}', text)

        return callback

    async def back(self, interaction):
        self.show_list()
        await interaction.response.edit_message(embed=self.list_embed(), view=self)


def register_logbook(bot, create_fancy_embed):
    def make_embed(author, title, content):
        return create_fancy_embed(author, discord.Color.dark_red(), title, content)

    @bot.command()
    async def logbook(ctx):
        view = LogbookView(ctx.author, make_embed, ctx.channel.id)
        await open_window(ctx, view.list_embed(), view)
        if ctx.channel.id in clearing.communal_channels():
            await asyncio.sleep(clearing.COMMUNAL_WINDOW_TIME)
            if not view.is_finished():
                await view.shut()
