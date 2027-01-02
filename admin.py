import asyncio
import re
from typing import Union
import discord
import clearing
import economy
import empact
import items
import lookaround
from replies import Window, open_window
from enemies import ENEMIES
from games import busy_players
from lookaround import InventoryView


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


class PeekView(InventoryView):
    def __init__(self, viewer, target, create_fancy_embed, channel_id):
        def make_embed(_, title, text):
            return create_fancy_embed(viewer, discord.Color.dark_red(), f"{target.display_name}'s {title}", text)

        super().__init__(target, make_embed, channel_id)
        self.viewer_id = viewer.id

    async def interaction_check(self, interaction):
        if interaction.user.id != self.viewer_id:
            await interaction.response.send_message("This isn't yours.", ephemeral=True)
            return False
        return True


def shares(table):
    total = sum(weight for _, weight in table)
    return [(name, weight / total) for name, weight in table]


def table_text(table, names=None):
    return '\n'.join(f'{(names or {}).get(name, name.title())}: {share:.3g}%'
                     for name, share in ((name, share * 100) for name, share in shares(table)))


def encounter_odds(tier):
    ranks = empact.RANK_ODDS[tier]
    table = empact.ENCOUNTERS[min(tier, max(empact.ENCOUNTERS))]
    odds = {}
    for rank, chance in ranks.items():
        if not chance:
            continue
        if tier >= empact.PURE_TIER and rank == 3:
            for group, share in empact.pure_groups(tuple(ENEMIES)).items():
                odds[group] = chance / sum(ranks.values()) * share
            continue
        groups = [(weight, group) for weight, group in table if empact.rank_of(group) == rank]
        if not groups:
            groups = [(1, (kind,)) for kind, stats in ENEMIES.items() if stats['rank'] == rank]
        total = sum(weight for weight, _ in groups)
        for weight, group in groups:
            odds[group] = chance / sum(ranks.values()) * weight / total
    return sorted(odds.items(), key=lambda entry: -entry[1])


def odds_pages():
    seer_names = {kind: lookaround.seer_name(kind) for kind, _ in lookaround.SEER_ODDS}
    pool = '\n'.join(f'{offer.title()} offering: ' + ', '.join(f'{name} {share * 100:g}%' for name, share in shares(table))
                     for offer, table in lookaround.POOL_ODDS.items())
    lunar = [(key, items.RARE_WEIGHT if items.ALL[key][2] else items.COMMON_WEIGHT)
             for key in items.ALL if key not in items.SPECIAL]
    names = {key: items.label(key) for key, _ in lunar}
    rooms = '\n'.join(f'Tier {empact.TIERS[tier]["name"]}: {low}-{high}'
                      for tier in empact.TIERS for low, high in (lookaround.cave_rooms(tier),))
    return {
        'Look around': (f'**Result**\n{table_text(lookaround.BASE_ODDS)}\n\n'
                        f'**Interactable**\n{table_text(lookaround.INTERACT_ODDS, seer_names)}\n\n'
                        f'**Seer pedestals**\n{table_text(lookaround.SEER_ODDS, seer_names)}\n\n'
                        'Purity rerolls a "nothing" result.'),
        'Interactables': (f'**Cave room**\n{table_text(lookaround.CAVE_ODDS)}\n\n'
                          f'**Cave depth**\n{rooms}\n\n'
                          f'**Cleansing Pool**\n{pool}\n\n'
                          f'**Lunar Shrine:** {lookaround.SHRINE_CHANCE:.0%} to give an item\n'
                          f'**Guarded pods:** {lookaround.GUARDED_PODS[0]}-{lookaround.GUARDED_PODS[1]} pods\n'
                          f'**Boss drop:** {lookaround.BOSS_CHANCE:.0%} per boss defeated\n'
                          f'**Totem giving the boss item:** {lookaround.TOTEM_BOSS_CHANCE:.0%} of rewards'),
        'Items': f'**Lunar pods and bazaar stock**\n{table_text(lunar, names)}',
    }


def enemy_odds_text(tier):
    lines = []
    for group, share in encounter_odds(tier):
        names = [ENEMIES[kind]['name'] for kind in group]
        label = ', '.join(f'{names.count(name)}x {name}' for name in dict.fromkeys(names))
        lines.append(f'{label}: {share * 100:.3g}%')
    return f'**Enemy fights at Tier {empact.TIERS[tier]["name"]}**\n' + '\n'.join(lines)


class OddsView(Window):
    def __init__(self, owner, make_embed, channel_id):
        super().__init__(owner, channel_id, 'odds')
        self.make_embed = make_embed
        for name in odds_pages():
            button = discord.ui.Button(label=name, style=discord.ButtonStyle.secondary, row=0)
            button.callback = self.make_page(name)
            self.add_item(button)
        select = discord.ui.Select(placeholder='Enemy odds by tier...', row=1, options=[
            discord.SelectOption(label=f'Tier {data["name"]}', value=str(tier))
            for tier, data in empact.TIERS.items()])

        async def callback(interaction):
            await interaction.response.edit_message(embed=make_embed(enemy_odds_text(int(select.values[0]))))

        select.callback = callback
        self.add_item(select)
        close = discord.ui.Button(label='Close odds', style=discord.ButtonStyle.danger, row=2)
        close.callback = self.close
        self.add_item(close)

    def make_page(self, name):
        async def callback(interaction):
            await interaction.response.edit_message(embed=self.make_embed(odds_pages()[name]))

        return callback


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
    async def peek(ctx, user: Union[discord.Member, discord.User] = None):
        if ctx.author.id not in owner_ids:
            await reply(ctx, "You don't have permission to use this command.")
            return
        if user is None:
            await reply(ctx, 'Use `$peek @user`')
            return
        view = PeekView(ctx.author, user, create_fancy_embed, ctx.channel.id)
        view.message = await ctx.send(embed=view.embed(), view=view)
        if ctx.channel.id in clearing.communal_channels():
            await asyncio.sleep(clearing.COMMUNAL_WINDOW_TIME)
            if not view.is_finished():
                await view.shut()

    @bot.command()
    async def playas(ctx, *, text: str = ''):
        if ctx.author.id not in owner_ids:
            await reply(ctx, "You don't have permission to use this command.")
            return
        user = ctx.message.mentions[0] if ctx.message.mentions else ctx.author
        wanted = ' '.join(re.sub(r'<@!?\d+>', ' ', text).lower().split())
        names = {stats['name'].lower(): kind for kind, stats in ENEMIES.items()}
        kind = wanted if wanted in ENEMIES else names.get(wanted)
        if kind is None and wanted != 'ego':
            options = ', '.join(['ego', *ENEMIES])
            await reply(ctx, f'Use `$playas <monster> @user`\nMonsters: {options}')
        elif user.id in busy_players:
            await reply(ctx, f'**{user.display_name}** is in a game. Try again after it ends.')
        else:
            economy.set_morph(user.id, kind)
            name = ENEMIES[kind]['name'] if kind else 'Egocentrism'
            await reply(ctx, f'**{user.display_name}** now plays as {name}.')

    @bot.command()
    async def odds(ctx):
        def make_embed(text):
            return create_fancy_embed(ctx.author, discord.Color.dark_red(), 'Odds', text)

        view = OddsView(ctx.author, make_embed, ctx.channel.id)
        await open_window(ctx, make_embed(odds_pages()['Look around']), view)
        if ctx.channel.id in clearing.communal_channels():
            await asyncio.sleep(clearing.COMMUNAL_WINDOW_TIME)
            if not view.is_finished():
                await view.shut()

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
        text = f"Wipe **{user.display_name}**'s coins, items, equipment, win bonus and timers? This can't be undone."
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
