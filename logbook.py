from typing import Final
import discord
import enemies
import items

LOGBOOK_TIME: Final[int] = 180

DESCRIPTIONS: Final[dict] = {
    'purity': 'Your chance effects get 1 reroll (+1 per extra) and keep the best result. This covers your hits, '
              'item and equipment chances, and finding nothing on a look around.',
    'convergence': 'Gain 1 extra bomb (+1 per extra) when you orbit, but orbit then recharges for 1 round. '
                   'You cannot go over your storage.',
    'ego': 'Your bombs deal 1 more damage (+1 per extra) but have 5% less chance to hit (+5% per extra). '
           'Hit chance cannot drop below 10%.',
    'tithe': 'You cannot guard, but gain a 10 point forcefield. At 100% it resists 30% of damage (+5% per extra, '
             'up to 80%), fading as the forcefield drains. Healing does not restore it.',
    'transcendence': 'Your bomb storage is 1 larger (+1 per extra), but you can only throw up to half your '
                     'storage at once, rounded down.',
    'light_pauldron': 'Use your equipment 1 more time per fight (+1 per extra), with at least 2 rounds between uses.',
    'stone_pauldron': 'Each bomb you block with has a 40% chance (+5% per extra) not to be used up. '
                      'With Tithe of Glass, each one adds 2 forcefield instead.',
    'corpsebloom': 'Each successful hit has a 10% chance (+2% per extra) to heal 1 health.',
    'crown': 'Lunar coins you earn are tripled (+0.5x per extra) and coins you lose are doubled (+0.25x per extra). '
             'Buying, selling and trading are not affected.',
    'effigyofgrief': 'Each enemy has an 80% chance to be crippled for 8 rounds, making its cooldowns 1 round longer. '
                     'Does not take your turn.',
    'hellfire': 'Ends your turn. For 8 rounds, every enemy has a 40% chance each round to take 2 burn damage.',
    'totem': '20% chance that the winner of this battle gets a random item. The totem is used up. '
             'Does not take your turn.',
}


def describe(key):
    return f'**{items.label(key)}**\n{DESCRIPTIONS[key]}'


class LogbookView(discord.ui.View):
    def __init__(self, owner, make_embed):
        super().__init__(timeout=LOGBOOK_TIME)
        self.owner = owner
        self.make_embed = make_embed
        self.tab = 'items'
        self.show_list()

    def list_embed(self):
        text = 'Pick an item or equipment to read about it.' if self.tab == 'items' else 'Pick an enemy to read about it.'
        return self.make_embed(self.owner, 'Logbook', text)

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner.id:
            await interaction.response.send_message("This isn't your logbook. Use `$logbook`.", ephemeral=True)
            return False
        return True

    def add_button(self, label, callback, style, row, emoji=None):
        button = discord.ui.Button(label=label, style=style, row=row, emoji=emoji)
        button.callback = callback
        self.add_item(button)

    def show_list(self):
        self.clear_items()
        for tab, label in (('items', 'Items'), ('enemies', 'Enemies')):
            style = discord.ButtonStyle.primary if tab == self.tab else discord.ButtonStyle.secondary
            self.add_button(label, self.make_tab(tab), style, 0)
        if self.tab == 'items':
            for index, key in enumerate(items.ALL):
                name, emoji_id, _ = items.ALL[key]
                style = discord.ButtonStyle.success if key in items.EQUIPMENT else discord.ButtonStyle.secondary
                self.add_button(name, self.make_item(key), style, 1 + index // 4,
                                discord.PartialEmoji(name=key, id=emoji_id))
        else:
            for index, (key, enemy) in enumerate(enemies.ENEMIES.items()):
                self.add_button(enemy['name'], self.make_enemy(key), discord.ButtonStyle.secondary, 1 + index // 4,
                                discord.PartialEmoji.from_str(enemy['emoji']))
        self.add_button('Close logbook', self.close, discord.ButtonStyle.danger, 4)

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
            await self.show_page(interaction, items.label(key),
                                 f'*{"Rare " if rare else ""}{kind}*\n\n{DESCRIPTIONS[key]}')

        return callback

    def make_enemy(self, key):
        async def callback(interaction):
            enemy = enemies.ENEMIES[key]
            await self.show_page(interaction, f'{enemy["emoji"]} {enemy["name"]}', enemies.describe(key))

        return callback

    async def back(self, interaction):
        self.show_list()
        await interaction.response.edit_message(embed=self.list_embed(), view=self)

    async def close(self, interaction):
        self.stop()
        await interaction.response.defer()
        await interaction.delete_original_response()


def register_logbook(bot, create_fancy_embed):
    def make_embed(author, title, content):
        return create_fancy_embed(author, discord.Color.dark_red(), title, content)

    @bot.command()
    async def logbook(ctx):
        view = LogbookView(ctx.author, make_embed)
        message = await ctx.send(embed=view.list_embed(), view=view)
        await view.wait()
        try:
            await message.edit(view=None)
        except discord.HTTPException:
            pass