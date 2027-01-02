import asyncio
import logging
import os
import random
from typing import Final
import discord
import battle
import clearing
import combat
import economy
import empact
import items
import safety
from enemies import ENEMIES
from battle import Enemy, Fight
from games import times_select, busy_players, fire_select
from logbook import describe
from replies import Window, open_window, reply

log_steps: Final[logging.Logger] = logging.getLogger('discord.lookaround')
RESULTS: Final[tuple] = ('nothing', 'coins', 'enemy', 'pod', 'portal', 'elder', 'lemurians', 'lemurian', 'beetle', 'guard', 'queen',
                              'child', 'parent', 'grandparent',
                              'lesser', 'greater', 'grovetender',
                              'shrine', 'cave', 'guarded', 'pool')
LOOK_LIMIT: Final[int] = 4
LOOK_PAUSE: Final[float] = 1.5
STAGGER_PAUSE: Final[float] = 3
AUTO_ROUNDS: Final[int] = 60
LOOK_WINDOW: Final[int] = 60 * 60
PROMPT_TIME: Final[int] = 60
SHOP_TIME: Final[int] = 120
POD_COST: Final[int] = 1
SHOP_COST: Final[int] = 2
RARE_COST: Final[int] = 4
BOSS_DROPS: Final[dict] = {'queen': 'gland', 'elder': 'armor', 'grandparent': 'planula', 'grovetender': 'disciple'}
BOSS_CHANCE: Final[float] = 0.02
TOTEM_BOSS_CHANCE: Final[float] = 0.15
SELL_PRICE: Final[int] = 1
RARE_SELL_PRICE: Final[int] = 3
SHOP_SLOTS: Final[int] = 5
REROLL_COST: Final[int] = 4
BASE_ODDS: Final[tuple] = (('nothing', 35), ('coins', 25), ('enemy', 20), ('interact', 15), ('portal', 5))
INTERACT_ODDS: Final[tuple] = (('pod', 65.5), ('shrine', 15), ('cave', 10), ('guarded', 4.5), ('pool', 5))
SEER_COST: Final[int] = 8
SEER_ODDS: Final[tuple] = (('pod', 32.5), ('shrine', 32.5), ('cave', 18), ('guarded', 14), ('pool', 3))
SEER_NAMES: Final[dict] = {
    'pod': f'{economy.POD} Lunar Pod',
    'shrine': f'{economy.SHRINE} Lunar Shrine',
    'cave': 'Cave',
    'guarded': f'{economy.POD} Guarded Pods',
    'pool': f'{economy.POOL} Cleansing Pool',
}
SHRINE_COST: Final[int] = 2
SHRINE_REWARDS: Final[int] = 2
SHRINE_CHANCE: Final[float] = 0.7
GUARDED_PODS: Final[tuple] = (3, 7)
POOL_OFFER: Final[int] = 4
POOL_ODDS: Final[dict] = {
    'common': (('nothing', 80), ('pearl', 18), ('irradiant', 2)),
    'rare': (('nothing', 50), ('pearl', 45), ('irradiant', 5)),
}
CAVE_ROOMS: Final[dict] = {1: (3, 5), 2: (5, 8), 3: (7, 11), 4: (9, 14), 5: (11, 17), 6: (14, 20)}
CAVE_STEP: Final[int] = 3
CAVE_EXTRA_SCORE: Final[int] = 160
CAVE_ODDS: Final[tuple] = (('nothing', 40), ('coins', 35), ('fight', 15), ('pod', 10))
FAMILIES: Final[dict] = {
    'Lemurian': ('lemurian', 'elder'),
    'Beetle': ('beetle', 'guard', 'queen'),
    'Planula': ('child', 'parent', 'grandparent'),
    'Wisp': ('lesser', 'greater', 'grovetender'),
}

TITLE_ICONS: Final[dict] = {
    'Lunar Pod': economy.POD,
    'Guarded Pods': economy.POD,
    'Cave - Lunar Pod': economy.POD,
    'Lunar Shrine': economy.SHRINE,
    'Cleansing Pool': economy.POOL,
    'Blue Portal': economy.BAZAAR_PORTAL,
    'Bazaar Between Time': economy.BAZAAR_SHOPKEEPER + economy.BAZAAR_SHRINE,
}

CAVE_LINES: Final[dict] = {
    'Lemurian': "The ground's temperature begins to rise..",
    'Beetle': 'The ground begins to shift beneath you..',
    'Planula': 'The earth shifts and changes..',
    'Wisp': 'The air begins to burn..',
}

FIGHT_RULES: Final[str] = (
    '**Enemy Fights**\n'
    'You and the enemies move at the same time each round.\n\n'
    '**Fire** - Pick how many bombs to throw from the list. Each can miss.\n'
    f'**Orbit** - Gain {combat.ORBIT_GAIN} bombs, up to {combat.MAX_BOMBS}.\n'
    '**Guard** - Block incoming damage. Each bomb blocks up to 1 damage and is used up. You need a bomb to guard. With Tithe of Glass, Guard raises your forcefield instead and costs no bombs.\n'
    '**Equipment** - Some end your turn, others let you still pick a move.\n'
    '**Wait** - Do nothing.\n'
    '**Target** - With several enemies, choose one before you fire.\n'
    '**Staggered** - If you can do nothing at all, your turn is skipped.\n\n'
    'Your lunar items can change these rules. See `$logbook` for items and enemies.\n'
    f'Drop the enemies to 0 HP to win. Take longer than {PROMPT_TIME} seconds on a move and you lose.'
)


class Session:
    def __init__(self, user_id, test):
        self.user_id = user_id
        self.test = test
        self.rerolls = economy.get_items(user_id).get('purity', 0)

    def coins(self):
        return economy.get_coins(self.user_id)

    def add(self, amount):
        if self.test:
            return economy.earnings(self.user_id, amount)
        return economy.earn_coins(self.user_id, amount)

    def spend(self, amount):
        return self.test or economy.spend_coins(self.user_id, amount)

    def give(self, key):
        if self.test:
            return f'Test run: you would get {items.label(key)}.'
        return economy.give_lunar(self.user_id, key)


    def held_equipment(self):
        return economy.get_equipment(self.user_id)

    def would_replace(self, key):
        held = self.held_equipment()
        return held if key in items.EQUIPMENT and held and held != key else None

    def owned(self):
        keys = list(economy.get_items(self.user_id))
        equipment = economy.get_equipment(self.user_id)
        return keys + [equipment] if equipment else keys

    def sell(self, key):
        price = sell_price(key)
        if self.test:
            return f'Test run: you would sell {items.label(key)} for {price} {economy.COIN}.'
        if key not in self.owned():
            return "You don't have that anymore."
        if key in items.EQUIPMENT:
            economy.set_equipment(self.user_id, None)
        else:
            economy.change_item(self.user_id, key, -1)
        economy.add_coins(self.user_id, price)
        return f'You sold {items.label(key)} for {price} {economy.COIN}.'


def cave_rooms(tier, power=0):
    if tier <= 6:
        return CAVE_ROOMS[tier]
    extra = CAVE_STEP * (tier - 6 + max(0, power - empact.TIERS[max(empact.TIERS)]['score']) // CAVE_EXTRA_SCORE)
    low, high = CAVE_ROOMS[6]
    return low + extra, high + extra


def pick(table):
    return random.choices([name for name, _ in table], weights=[weight for _, weight in table])[0]


def found_text(fight):
    kinds = [enemy.kind for enemy in fight.enemies]
    parts = []
    for name in dict.fromkeys(kinds):
        count, stats = kinds.count(name), ENEMIES[name]
        label = f'{count} {stats["name"]}s' if count > 1 else stats['name']
        parts.append(f'{stats["emoji"]} ' * count + label)
    return ' and '.join(parts)


def penalty_of(fight, tier):
    return empact.scale(max(enemy.stats['loss'] for enemy in fight.enemies), empact.TIERS[tier]['penalty'])


def prize_of(fight, tier):
    return empact.scale(sum(enemy.stats['win'] for enemy in fight.enemies), empact.TIERS[tier]['reward'])


def record_win(session, fight, cave=False):
    if session.test:
        return ''
    bonus, streak = economy.get_record(session.user_id)
    points = sum(empact.RANK_POINTS.get(enemy.stats['rank'], 0)
                 for enemy in fight.enemies if enemy.kind in ENEMIES and enemy.hp <= 0)
    gain = empact.win_gain(points, fight.starting, fight.beaten_in or fight.rounds, streak, cave)
    economy.set_record(session.user_id, bonus + gain, streak + 1)
    return f'+{gain} empact (streak {streak + 1})'


def record_loss(session):
    if session.test:
        return ''
    bonus, streak = economy.get_record(session.user_id)
    lost = empact.loss_of(bonus)
    economy.set_record(session.user_id, bonus - lost, 0)
    if lost:
        return f'-{lost} empact, streak reset'
    return 'Streak reset' if streak else ''


def record_run(session):
    bonus, streak = economy.get_record(session.user_id)
    if session.test or not streak:
        return ''
    economy.set_record(session.user_id, bonus, 0)
    return 'Streak reset'


def roll_seers():
    first = pick(SEER_ODDS)
    return first, pick(tuple(entry for entry in SEER_ODDS if entry[0] != first))


def seer_name(kind):
    return SEER_NAMES[kind].split('> ')[-1]


def buy_price(key):
    return RARE_COST if items.ALL[key][2] else SHOP_COST


def sell_price(key):
    return RARE_SELL_PRICE if items.ALL[key][2] else SELL_PRICE


class SellView(discord.ui.View):
    def __init__(self, shop, keys):
        super().__init__(timeout=SHOP_TIME)
        select = discord.ui.Select(placeholder='Sell one of...', options=[
            discord.SelectOption(label=f'{items.ALL[key][0]} - {sell_price(key)} coins', value=key,
                                 emoji=discord.PartialEmoji.from_str(items.icon(key)))
            for key in keys])

        async def callback(interaction):
            if shop.is_finished():
                await interaction.response.edit_message(content='The portal has closed.', view=None)
                return
            shop.note = shop.session.sell(select.values[0])
            await interaction.response.edit_message(content=shop.note, view=None)
            await shop.message.edit(embed=shop.embed(), view=shop)

        select.callback = callback
        self.add_item(select)


def spawn_enemies(kind=None, tier=1, power=None, group=None):
    forced = {'elder': ('elder',), 'lemurians': ('lemurian', 'lemurian'), 'lemurian': ('lemurian',),
              'beetle': ('beetle',), 'guard': ('guard',), 'queen': ('queen',),
              'child': ('child',), 'parent': ('parent',), 'grandparent': ('grandparent',),
              'lesser': ('lesser',), 'greater': ('greater',), 'grovetender': ('grovetender',),
              **{kind: (kind,) for kind in empact.LUNAR}}
    group = group or forced.get(kind)
    if group is None:
        group = empact.encounter(tier)
    spawned = []
    for index, name in enumerate(group):
        title = ENEMIES[name]['name']
        if name in ('beetle', 'guard') or group.count(name) > 1:
            title += f' {group[:index].count(name) + 1}'
        spawned.append(Enemy(name, title, tier, power))
    return spawned


class OwnerView(discord.ui.View):
    def __init__(self, owner, timeout=PROMPT_TIME):
        super().__init__(timeout=timeout)
        self.owner = owner
        self.choice = None
        self.interaction = None

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner.id:
            await interaction.response.send_message("This isn't your look around.", ephemeral=True)
            return False
        return True

    def add_choice(self, label, choice, style, emoji=None):
        button = discord.ui.Button(label=label, style=style, emoji=emoji)

        async def callback(interaction):
            if self.is_finished():
                return
            self.choice = choice
            self.interaction = interaction
            self.stop()
            await interaction.response.defer()

        button.callback = callback
        self.add_item(button)


class FightView(OwnerView):
    def __init__(self, owner, fight, target, use_equipment):
        super().__init__(owner)
        self.fight = fight
        self.target = target
        self.amount = 0
        self.use_equipment = use_equipment
        player = fight.player
        alive = fight.alive()
        morph = isinstance(player, Enemy)
        if len(alive) > 1:
            select = discord.ui.Select(options=[
                discord.SelectOption(label=f'Target: {enemy.name} ({enemy.health_percent()})', value=str(index),
                                     default=enemy is target)
                for index, enemy in enumerate(alive)])

            async def pick(interaction):
                self.target = alive[int(select.values[0])]
                await interaction.response.defer()

            select.callback = pick
            self.add_item(select)
        if morph:
            for move in player.usable():
                if (move == player.secondary_action() and player.count('convergence') and player.charges() > 1
                        and not player.barrage):
                    self.add_times(move, player.charges())
                else:
                    self.add_choice(move if move.isupper() else move.title(), move, discord.ButtonStyle.primary)
        else:
            if player.can('fire'):
                self.add_fire(player.throw_limit())
            if player.can('orbit'):
                if player.count('convergence') and player.charges() > 1:
                    self.add_times('orbit', player.charges())
                else:
                    self.add_choice('Orbit', 'orbit', discord.ButtonStyle.primary)
            if player.can('guard'):
                self.add_choice('Guard', 'guard', discord.ButtonStyle.secondary)
        if player.can_summon():
            self.add_choice("Queen's Gland", 'summon', discord.ButtonStyle.success,
                            discord.PartialEmoji.from_str(items.icon('gland')))
        if player.equipment_ready() and not use_equipment:
            self.add_equipment()
        if not (morph and player.committed()):
            self.add_choice('Wait', 'wait', discord.ButtonStyle.secondary)
        self.add_help()

    def add_help(self):
        button = discord.ui.Button(label='How to play', style=discord.ButtonStyle.secondary)

        async def callback(interaction):
            await interaction.response.send_message(FIGHT_RULES, ephemeral=True)

        button.callback = callback
        self.add_item(button)

    def add_fire(self, bombs):
        select = fire_select(bombs)

        async def callback(interaction):
            if self.is_finished():
                return
            self.choice = 'fire'
            self.amount = int(select.values[0])
            self.stop()
            await interaction.response.defer()

        select.callback = callback
        self.add_item(select)

    def add_times(self, move, charges):
        select = times_select(move, charges)

        async def callback(interaction):
            if self.is_finished():
                return
            self.choice = move
            self.amount = int(select.values[0])
            self.stop()
            await interaction.response.defer()

        select.callback = callback
        self.add_item(select)

    def add_equipment(self):
        key = self.fight.player.equipment
        name, emoji_id, _ = items.ALL[key]
        button = discord.ui.Button(label=name, style=discord.ButtonStyle.success,
                                   emoji=discord.PartialEmoji(name=key, id=emoji_id))

        async def callback(interaction):
            if self.is_finished():
                return
            if key == 'hellfire':
                self.choice = 'hellfire'
                self.stop()
                await interaction.response.defer()
                return
            self.use_equipment = True
            button.disabled = True
            await interaction.response.edit_message(view=self)
            await interaction.followup.send(f'{name} will activate with your move. Now pick one.', ephemeral=True)

        button.callback = callback
        self.add_item(button)


def stat_lines(user_id):
    counts = economy.get_items(user_id)
    player = combat.Player('You', counts, economy.get_equipment(user_id))
    power = empact.score(user_id)
    bonus, streak = economy.get_record(user_id)
    kind = economy.get_morph(user_id)
    morph = battle.Morph(kind, 'You', counts, economy.get_equipment(user_id)) if kind in ENEMIES else None
    lines = [f'**Empact:** {power} (Tier {empact.TIERS[empact.tier(power)]["name"]}) - {power - bonus} from items, '
             f'{bonus} from wins',
             f'**Win streak:** {streak}']
    if morph:
        lines.append(f'**Playing as:** {morph.stats["emoji"]} {ENEMIES[kind]["name"]}')
    lines.append(f'**{"Shield" if player.blue else "Health"}:** {(morph or player).max_hp:g}')
    if player.shield_max:
        lines.append(f'**Forcefield (raised by Guard):** {(morph or player).shield_max:g} ({player.resist:.0%} resist when full)')
    lines += [f'**Base damage:** {(morph or player).damage:g}',
              f'**Hit chance:** {player.hit_chance:.0%}',
              f'**Bomb storage:** {player.max_bombs}',
              f'**Bombs per orbit:** {player.orbit_gain}',
              f'**Guard:** {"Forcefield" if player.tithe else "Bombs"}']
    stacks = player.count('convergence')
    if stacks:
        secondary = (ENEMIES[kind]['secondary'] if morph else 'orbit').title()
        extra = 'no added recharge' if morph and morph.kin else f'+{stacks} round recharge each'
        lines.append(f'**{secondary}:** {1 + stacks} uses, {extra}')
    glass = player.chance(player.stacked('glass', combat.GLASS_CHANCE, combat.GLASS_STEP))
    if glass:
        lines.append(f'**Extra hit chance:** {glass:.0%}')
    if counts.get('irradiant'):
        lines.append(f'**Irradiant:** +{player.boost - 1:.0%} health and damage, '
                     f'+{player.chance_boost - 1:.1%} chances')
    heal = player.chance(player.stacked('corpsebloom', 0.10, 0.02))
    if heal:
        lines.append(f'**Heal on hit chance:** {heal:.0%}')
    if player.stone:
        lines.append(f'**Stone Flux:** guarding is {player.stone:.0%} stronger')
    if player.equipment:
        lines.append(f'**Equipment uses per fight:** {player.uses}')
    if player.rerolls:
        lines.append(f'**Purity rerolls:** {player.rerolls}')
    if counts.get('armor'):
        rage = player.stacked('armor', combat.ARMOR_RAGE, combat.ARMOR_RAGE)
        lines.append(f'**Rage per hit taken:** +{rage:.0%} damage and hit chance')
    share = player.stacked('planula', combat.PLANULA_HEAL, combat.PLANULA_STEP)
    if share:
        lines.append(f'**Planula:** {player.chance(combat.PLANULA_CHANCE):.0%} chance to heal {share:.1%} of damage taken')
    if counts.get('disciple'):
        low, high = combat.DISCIPLE_WISPS[0], combat.DISCIPLE_WISPS[1] + counts['disciple'] - 1
        lines.append(f'**Minor wisps on Wait:** {low}-{high}')
    if counts.get('gland'):
        lines.append(f"**Queen's Gland uses per fight:** {counts['gland']}")
    if morph:
        bomb_lines = ('**Hit chance', '**Bomb', '**Guard:')
        lines = [line for line in lines if not line.startswith(bomb_lines)]
        lines.append(f'**Hit chance:** {morph.accuracy * morph.chance_boost:.0%} of normal')
    crowns = counts.get('crown', 0)
    if crowns:
        earn = economy.CROWN_EARN + economy.CROWN_EARN_STEP * (crowns - 1)
        lose = economy.CROWN_LOSS + economy.CROWN_LOSS_STEP * (crowns - 1)
        lines.append(f'**Coins:** earned x{earn:g}, lost x{lose:g}')
    return '\n'.join(lines)


class InventoryView(Window):
    def __init__(self, owner, make_embed, channel_id):
        super().__init__(owner, channel_id, 'inventory')
        self.make_embed = make_embed
        self.tab = 'items'
        self.build()

    def embed(self):
        user_id = self.owner.id
        if self.tab == 'stats':
            return self.make_embed(self.owner, 'Stats', stat_lines(user_id))
        owned = '\n'.join(f'{items.label(key)} x{amount}'
                          for key, amount in economy.get_items(user_id).items()) or 'None'
        equipment = economy.get_equipment(user_id)
        text = (f'**Lunar Coins:** {economy.get_coins(user_id)} {economy.COIN}\n'
                f'**Equipment:** {items.label(equipment) if equipment else "None"}\n\n'
                f'**Items**\n{owned}')
        return self.make_embed(self.owner, 'Inventory', text)

    def build(self):
        self.clear_items()
        for tab, label in (('items', 'Items'), ('stats', 'Stats')):
            style = discord.ButtonStyle.primary if tab == self.tab else discord.ButtonStyle.secondary
            button = discord.ui.Button(label=label, style=style)
            button.callback = self.make_tab(tab)
            self.add_item(button)
        close = discord.ui.Button(label='Close inventory', style=discord.ButtonStyle.danger)
        close.callback = self.close
        self.add_item(close)

    def make_tab(self, tab):
        async def callback(interaction):
            self.tab = tab
            self.build()
            await interaction.response.edit_message(embed=self.embed(), view=self)

        return callback


class ShopView(OwnerView):
    def __init__(self, owner, make_embed, session):
        super().__init__(owner, timeout=SHOP_TIME)
        self.session = session
        self.make_embed = make_embed
        self.stock = [items.random_lunar() for _ in range(SHOP_SLOTS)]
        self.sold = [False] * SHOP_SLOTS
        self.reroll_cost = REROLL_COST
        self.note = 'Welcome to the Bazaar Between Time.'
        self.pending = None
        self.tab = 'shop'
        self.seers = roll_seers()
        self.chosen = None
        self.build()

    def seer_locked(self):
        return self.chosen is not None or (not self.session.test and economy.get_seer(self.owner.id) is not None)

    def seer_embed(self):
        lines = []
        for index, kind in enumerate(self.seers):
            if kind == self.chosen:
                lines.append(f'{index + 1}. **{SEER_NAMES[kind]}** chosen')
            elif self.seer_locked():
                lines.append(f'{index + 1}. ~~{SEER_NAMES[kind]}~~')
            else:
                lines.append(f'{index + 1}. {SEER_NAMES[kind]} - {SEER_COST} {economy.COIN}')
        return self.make_embed(self.owner, 'Bazaar Between Time',
                               f'{self.note}\n\n' + '\n'.join(lines)
                               + f'\n\nYou have {self.session.coins()} {economy.COIN}')

    def embed(self):
        if self.tab == 'seers':
            return self.seer_embed()
        lines = [f'{index + 1}. ~~{items.label(key)}~~ sold' if self.sold[index]
                 else f'{index + 1}. {items.label(key)} - {buy_price(key)} {economy.COIN}'
                 for index, key in enumerate(self.stock)]
        coins = self.session.coins()
        return self.make_embed(self.owner, 'Bazaar Between Time',
                               f'{self.note}\n\n' + '\n'.join(lines) + f'\n\nYou have {coins} {economy.COIN}')

    def build(self):
        self.clear_items()
        if self.pending is not None and self.tab == 'seers':
            buy = discord.ui.Button(label='Buy', style=discord.ButtonStyle.success)
            buy.callback = self.confirm_seer
            self.add_item(buy)
            cancel = discord.ui.Button(label='Cancel', style=discord.ButtonStyle.secondary)
            cancel.callback = self.cancel
            self.add_item(cancel)
            return
        if self.pending is not None:
            replacing = self.session.would_replace(self.stock[self.pending])
            buy = discord.ui.Button(label='Replace' if replacing else 'Buy',
                                    style=discord.ButtonStyle.danger if replacing else discord.ButtonStyle.success)
            buy.callback = self.confirm
            self.add_item(buy)
            cancel = discord.ui.Button(label='Cancel', style=discord.ButtonStyle.secondary)
            cancel.callback = self.cancel
            self.add_item(cancel)
            return
        for tab, label, emoji in (('shop', 'Lunar Shop', economy.COIN), ('seers', 'Seers', economy.SEER)):
            style = discord.ButtonStyle.primary if tab == self.tab else discord.ButtonStyle.secondary
            button = discord.ui.Button(label=label, style=style, row=0,
                                       emoji=discord.PartialEmoji.from_str(emoji))
            button.callback = self.make_tab(tab)
            self.add_item(button)
        if self.tab == 'seers':
            for index, kind in enumerate(self.seers):
                button = discord.ui.Button(label=seer_name(kind), style=discord.ButtonStyle.success,
                                           disabled=self.seer_locked(), row=1)
                button.callback = self.make_seer(index)
                self.add_item(button)
            leave = discord.ui.Button(label='Leave', style=discord.ButtonStyle.secondary, row=2)
            leave.callback = self.leave
            self.add_item(leave)
            return
        for index in range(SHOP_SLOTS):
            button = discord.ui.Button(label=f'Buy {index + 1}', style=discord.ButtonStyle.success,
                                       disabled=self.sold[index], row=1)
            button.callback = self.make_buy(index)
            self.add_item(button)
        reroll = discord.ui.Button(label=f'Reroll ({self.reroll_cost} coins)', style=discord.ButtonStyle.primary,
                                   disabled=all(self.sold), row=2)
        reroll.callback = self.reroll
        self.add_item(reroll)
        sell = discord.ui.Button(label='Sell', style=discord.ButtonStyle.danger, row=2)
        sell.callback = self.sell
        self.add_item(sell)
        leave = discord.ui.Button(label='Leave', style=discord.ButtonStyle.secondary, row=2)
        leave.callback = self.leave
        self.add_item(leave)

    def make_tab(self, tab):
        async def callback(interaction):
            if tab != self.tab:
                self.tab = tab
                if tab == 'shop':
                    self.note = 'Welcome to the Bazaar Between Time.'
                elif self.chosen is None and self.seer_locked():
                    held = seer_name(economy.get_seer(self.owner.id))
                    self.note = f'You still have a vision of the {held} to use.'
                else:
                    self.note = 'The seers show two paths. Choose where your next look around leads.'
            await self.refresh(interaction)

        return callback

    def make_seer(self, index):
        async def callback(interaction):
            if not self.seer_locked():
                if not self.session.test and self.session.coins() < SEER_COST:
                    self.note = 'You cannot afford that.'
                else:
                    self.pending = index
                    self.note = (f'Guarantee your next look around leads to the {seer_name(self.seers[index])} '
                                 f'for {SEER_COST} {economy.COIN}?')
            await self.refresh(interaction)

        return callback

    async def confirm_seer(self, interaction):
        if self.pending is not None:
            index, self.pending = self.pending, None
            kind = self.seers[index]
            if self.seer_locked():
                self.note = 'You already have a vision to use.'
            elif not self.session.spend(SEER_COST):
                self.note = 'You cannot afford that.'
            else:
                self.chosen = kind
                if self.session.test:
                    self.note = f'Test run: your next look around would lead to the {seer_name(kind)}.'
                else:
                    economy.set_seer(self.owner.id, kind)
                    self.note = f'Your next look around will lead to the {seer_name(kind)}.'
        await self.refresh(interaction)

    async def refresh(self, interaction):
        self.build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    def purchase(self, index):
        key = self.stock[index]
        if economy.at_limit(self.owner.id, key):
            self.note = economy.limit_text(key)
        elif self.session.spend(buy_price(key)):
            self.sold[index] = True
            self.note = self.session.give(self.stock[index])
        else:
            self.note = 'You cannot afford that.'

    def make_buy(self, index):
        async def callback(interaction):
            if not self.sold[index]:
                key = self.stock[index]
                price = buy_price(key)
                held = self.session.would_replace(key)
                if key in items.EQUIPMENT and self.session.held_equipment() == key:
                    self.note = f'You already hold {items.label(key)}.'
                elif economy.at_limit(self.owner.id, key):
                    self.note = economy.limit_text(key)
                elif not self.session.test and self.session.coins() < price:
                    self.note = 'You cannot afford that.'
                else:
                    self.pending = index
                    question = (f'You already hold {items.label(held)}. Replace it for {price} {economy.COIN}?'
                                if held else f'Buy it for {price} {economy.COIN}?')
                    self.note = f'{describe(key)}\n\n{question}'
            await self.refresh(interaction)

        return callback

    async def confirm(self, interaction):
        if self.pending is not None:
            index, self.pending = self.pending, None
            self.purchase(index)
        await self.refresh(interaction)

    async def cancel(self, interaction):
        self.pending = None
        self.note = 'You step away from the seer.' if self.tab == 'seers' else 'You left it on the shelf.'
        await self.refresh(interaction)

    async def reroll(self, interaction):
        if self.session.spend(self.reroll_cost):
            self.reroll_cost *= 2
            self.stock = [name if self.sold[index] else items.random_lunar(exclude=name)
                          for index, name in enumerate(self.stock)]
            self.note = 'The pods shift.'
        else:
            self.note = 'You cannot afford a reroll.'
        await self.refresh(interaction)

    async def sell(self, interaction):
        keys = [key for key in self.session.owned() if key not in items.SPECIAL]
        if not keys:
            await interaction.response.send_message('You have nothing to sell.', ephemeral=True)
            return
        await interaction.response.send_message(view=SellView(self, keys), ephemeral=True)

    async def leave(self, interaction):
        self.choice = 'leave'
        self.stop()
        await interaction.response.defer()


class PoolView(OwnerView):
    def __init__(self, owner, make_embed, session):
        super().__init__(owner, timeout=SHOP_TIME)
        self.make_embed = make_embed
        self.session = session
        self.offering = []
        self.kind = None
        self.note = 'The water is still.'
        self.build()

    def spare(self, rare):
        counts = dict(economy.get_items(self.owner.id))
        equipment = economy.get_equipment(self.owner.id)
        if equipment:
            counts[equipment] = counts.get(equipment, 0) + 1
        for key in self.offering:
            counts[key] = counts.get(key, 0) - 1
        return {key: amount for key, amount in counts.items()
                if amount > 0 and key not in items.SPECIAL and items.ALL[key][2] == rare}

    def embed(self):
        offered = ', '.join(items.label(key) for key in self.offering) or 'nothing'
        text = (f'{self.note}\n\n**Offer {POOL_OFFER} items** - 18% Pearl, 2% Irradiant Pearl\n'
                f'**Offer 1 rare item** - 45% Pearl, 5% Irradiant Pearl\n\nIn the water: {offered}')
        return self.make_embed(self.owner, 'Cleansing Pool', text)

    def add_select(self, placeholder, counts, chosen):
        select = discord.ui.Select(placeholder=placeholder, options=[
            discord.SelectOption(label=f'{items.ALL[key][0]} (x{amount})', value=key,
                                 emoji=discord.PartialEmoji.from_str(items.icon(key)))
            for key, amount in counts.items()])

        async def callback(interaction):
            chosen(select.values[0])
            await self.refresh(interaction)

        select.callback = callback
        self.add_item(select)

    def add_button(self, label, style, callback):
        button = discord.ui.Button(label=label, style=style)
        button.callback = callback
        self.add_item(button)

    def build(self):
        self.clear_items()
        if self.kind:
            self.add_button('Cleanse', discord.ButtonStyle.danger, self.cleanse)
        else:
            common, rare = self.spare(False), self.spare(True)
            if common and len(self.offering) + sum(common.values()) >= POOL_OFFER:
                self.add_select(f'Add an item ({len(self.offering)}/{POOL_OFFER})', common, self.add_common)
            if rare and not self.offering:
                self.add_select('Offer a rare item', rare, self.add_rare)
        if self.offering:
            self.add_button('Take back', discord.ButtonStyle.secondary, self.take_back)
        self.add_button('Leave', discord.ButtonStyle.secondary, self.leave)

    def add_common(self, key):
        if self.kind or key not in self.spare(False):
            return
        self.offering.append(key)
        if len(self.offering) == POOL_OFFER:
            self.kind = 'common'

    def add_rare(self, key):
        if not self.offering and key in self.spare(True):
            self.offering, self.kind = [key], 'rare'

    async def refresh(self, interaction):
        self.build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    def give_up(self):
        owned = dict(economy.get_items(self.owner.id))
        equipment = economy.get_equipment(self.owner.id)
        if equipment:
            owned[equipment] = owned.get(equipment, 0) + 1
        if any(owned.get(key, 0) < self.offering.count(key) for key in self.offering):
            return False
        if not self.session.test:
            for key in self.offering:
                if key in items.EQUIPMENT:
                    economy.set_equipment(self.owner.id, None)
                else:
                    economy.change_item(self.owner.id, key, -1)
        return True

    async def cleanse(self, interaction):
        if not self.kind:
            return
        if self.give_up():
            result = 'nothing'
            for _ in range(1 + economy.get_items(self.owner.id).get('purity', 0)):
                result = pick(POOL_ODDS[self.kind])
                if result != 'nothing':
                    break
            self.note = 'The pool takes your offering and gives nothing back.' if result == 'nothing' \
                else f'The pool glows. {self.session.give(result)}'
        else:
            self.note = "You don't have all of that anymore."
        self.offering, self.kind = [], None
        await self.refresh(interaction)

    async def take_back(self, interaction):
        self.offering, self.kind = [], None
        await self.refresh(interaction)

    async def leave(self, interaction):
        self.choice = 'leave'
        self.stop()
        await interaction.response.defer()


def register_lookaround(bot, create_fancy_embed):
    test_code = os.getenv('TEST_CODE')

    def make_embed(author, title, content):
        if title in TITLE_ICONS:
            title = f'{TITLE_ICONS[title]} {title}'
        return create_fancy_embed(author, discord.Color.dark_red(), title, content)

    async def update(message, step, **kwargs):
        log_steps.info('%s: %s - sending', message.id, step)
        edited = await safety.edit(message, **kwargs)
        shown = edited.embeds[0].description if edited and edited.embeds else None
        log_steps.info('%s: %s - Discord now shows %r', message.id, step, str(shown)[:60])

    async def ask(ctx, message, title, text, buttons):
        view = OwnerView(ctx.author)
        for button in buttons:
            view.add_choice(*button)
        await update(message, f'{title} prompt', embed=make_embed(ctx.author, title, text), view=view)
        await view.wait()
        log_steps.info('%s: %s prompt - choice %s', message.id, title, view.choice)
        return view.choice

    async def finish(ctx, message, title, text):
        await update(message, f'{title} result', embed=make_embed(ctx.author, title, text), view=None)

    async def offer_item(ctx, message, session, title, intro, key):
        if economy.at_limit(session.user_id, key):
            return economy.limit_text(key)
        held = session.would_replace(key)
        question = f'You already hold {items.label(held)}. Replace it?' if held else 'Pick it up?'
        take = (('Replace', 'take', discord.ButtonStyle.danger) if held
                else ('Take', 'take', discord.ButtonStyle.success))
        answer = await ask(ctx, message, title, f'{intro}{describe(key)}\n\n{question}',
                           (take, ('Leave', 'leave', discord.ButtonStyle.secondary)))
        return session.give(key) if answer == 'take' else f'You left {items.label(key)} behind.'

    async def lunar_pod(ctx, message, session):
        choice = await ask(ctx, message, 'Lunar Pod', f'You found a lunar pod. Open it for {POD_COST} {economy.COIN}?',
                           (('Open', 'open', discord.ButtonStyle.success),
                            ('Leave it', 'leave', discord.ButtonStyle.secondary)))
        if choice != 'open':
            await finish(ctx, message, 'Lunar Pod', 'You left the pod alone.')
        elif not session.spend(POD_COST):
            await finish(ctx, message, 'Lunar Pod', f"You don't have {POD_COST} {economy.COIN}. The pod stays shut.")
        else:
            await finish(ctx, message, 'Lunar Pod', await open_pod(ctx, message, session, 'Lunar Pod'))

    async def blue_portal(ctx, message, session):
        choice = await ask(ctx, message, 'Blue Portal', 'A blue portal opens. Do you enter?',
                           (('Enter', 'enter', discord.ButtonStyle.primary),
                            ('Stay', 'stay', discord.ButtonStyle.secondary)))
        if choice != 'enter':
            await finish(ctx, message, 'Blue Portal', 'The portal fades away.')
            return
        view = ShopView(ctx.author, make_embed, session)
        view.message = message
        await update(message, 'Bazaar', embed=view.embed(), view=view)
        await view.wait()
        await finish(ctx, message, 'Bazaar Between Time', 'You return from the bazaar.')

    async def run_fight(ctx, message, session, fight):
        player = fight.player
        log, intro = combat.BattleLog(), 'Pick your move.\n\n'
        target = fight.enemies[0]
        automatic = 0
        while not fight.over():
            if target.hp <= 0 and fight.alive():
                target = fight.alive()[0]
            if player.hp <= 0 or player.staggered() or player.dazed:
                automatic += 1
                if automatic > AUTO_ROUNDS:
                    return False, f'{fight.report(log)}\n\nThe fight dragged on too long.'
                await update(message, 'Fight round', embed=make_embed(ctx.author, 'Fight', intro + fight.report(log)),
                             view=None)
                await asyncio.sleep(STAGGER_PAUSE)
                intro = ''
                log = fight.play_round('stagger', 0, target)
            else:
                view = FightView(ctx.author, fight, target, False)
                await update(message, 'Fight round', embed=make_embed(ctx.author, 'Fight', intro + fight.report(log)),
                             view=view)
                await view.wait()
                if view.choice is None:
                    return False, 'You took too long.'
                target = view.target
                intro = ''
                log = fight.play_round(view.choice, view.amount, target, view.use_equipment)
            if player.totem_active and not session.test and economy.get_equipment(session.user_id) == 'totem':
                economy.set_equipment(session.user_id, None)
        return bool(fight.holding()), fight.report(log)

    def pay_penalty(session, fight, tier):
        loss = penalty_of(fight, tier)
        return economy.lose_coins(session.user_id, loss) if loss and not session.test else 0

    async def boss_drops(ctx, message, session, fight, title, text):
        for enemy in fight.enemies:
            key = BOSS_DROPS.get(enemy.kind)
            if key and enemy.hp <= 0 and random.random() < BOSS_CHANCE:
                intro = f'{text}\n\nThe {ENEMIES[enemy.kind]["name"]} dropped a boss item:\n'
                text = f'{text}\n{await offer_item(ctx, message, session, title, intro, key)}'
        return text

    async def totem_reward(ctx, message, session, player, fight, title, text):
        if not (player.totem_active and combat.roll(player.chance(combat.TOTEM_CHANCE), player.rerolls)):
            return text
        key = items.random_lunar(passive_only=True)
        bosses = [BOSS_DROPS[enemy.kind] for enemy in fight.enemies if enemy.kind in BOSS_DROPS]
        if bosses and random.random() < TOTEM_BOSS_CHANCE:
            key = random.choice(bosses)
        outcome = await offer_item(ctx, message, session, title, f'{text}\n\nThe totem rewards you:\n', key)
        return f'{text}\n{outcome}'

    def load_fighter(user_id, owner):
        power = empact.score(user_id)
        player = battle.load_unit(user_id, 'You', owner)
        return player, power, empact.tier(power)

    async def combat_encounter(ctx, message, session, kind):
        player, power, tier = load_fighter(session.user_id, ctx.author.display_name)
        fight = Fight(spawn_enemies(kind, tier, power), player, power)
        choice = await ask(ctx, message, 'Enemy!', f'{found_text(fight)} appeared. Fight or run?',
                           (('Fight', 'fight', discord.ButtonStyle.danger),
                            ('Run', 'run', discord.ButtonStyle.secondary)))
        if choice != 'fight':
            await finish(ctx, message, 'Enemy!', f'You got away. {record_run(session)}'.strip())
            return
        won, report = await run_fight(ctx, message, session, fight)
        if not won:
            lost = pay_penalty(session, fight, tier)
            await finish(ctx, message, 'Defeat', f'{report}\n\nYou lost {lost} {economy.COIN}\n{record_loss(session)}')
            return
        prize = session.add(prize_of(fight, tier))
        result = f'{report}\n\nYou {"would win" if session.test else "won"} {prize} {economy.COIN}'
        result = f'{result}\n{record_win(session, fight)}'.strip()
        result = await boss_drops(ctx, message, session, fight, 'Victory', result)
        result = await totem_reward(ctx, message, session, player, fight, 'Victory', result)
        await finish(ctx, message, 'Victory', result)

    async def open_pod(ctx, message, session, title):
        key = items.random_lunar()
        if key in items.EQUIPMENT and session.held_equipment() == key:
            return f'You found {items.label(key)}, which you already hold.'
        return await offer_item(ctx, message, session, title, 'The pod holds:\n', key)

    async def guarded_pods(ctx, message, session):
        player, power, tier = load_fighter(session.user_id, ctx.author.display_name)
        pods = random.randint(*GUARDED_PODS)
        fight = Fight(spawn_enemies(None, tier, power, empact.defenders(tier)), player, power)
        choice = await ask(ctx, message, 'Guarded Pods',
                           f'You found {pods} lunar pods, guarded by {found_text(fight)}. Fight for them?',
                           (('Fight', 'fight', discord.ButtonStyle.danger),
                            ('Run', 'run', discord.ButtonStyle.secondary)))
        if choice != 'fight':
            await finish(ctx, message, 'Guarded Pods', f'You left the pods behind. {record_run(session)}'.strip())
            return
        won, report = await run_fight(ctx, message, session, fight)
        if not won:
            lost = pay_penalty(session, fight, tier)
            await finish(ctx, message, 'Defeat', f'{report}\n\nYou lost {lost} {economy.COIN}\n{record_loss(session)}')
            return
        prize = session.add(prize_of(fight, tier))
        note = f'{report}\n\nYou {"would win" if session.test else "won"} {prize} {economy.COIN}'
        note = f'{note}\n{record_win(session, fight)}'.strip()
        note = await boss_drops(ctx, message, session, fight, 'Guarded Pods', note)
        note = await totem_reward(ctx, message, session, player, fight, 'Guarded Pods', note)
        number = 1
        while number <= pods:
            choice = await ask(ctx, message, 'Guarded Pods',
                               f'{note}\n\nPod {number} of {pods}. Open it for {POD_COST} {economy.COIN}? '
                               f'You have {session.coins()}.',
                               (('Open', 'open', discord.ButtonStyle.success),
                                ('Skip', 'skip', discord.ButtonStyle.secondary),
                                ('Done', 'done', discord.ButtonStyle.secondary)))
            if choice not in ('open', 'skip'):
                break
            if choice == 'skip':
                note = 'You skipped a pod.'
            elif not session.spend(POD_COST):
                note = "You can't afford to open it."
                break
            else:
                note = await open_pod(ctx, message, session, 'Guarded Pods')
            number += 1
        await finish(ctx, message, 'Guarded Pods', f'{note}\n\nYou leave the pods.')

    async def shrine(ctx, message, session):
        cost, rewards = SHRINE_COST, 0
        note = 'A Lunar Shrine hums quietly.'
        while rewards < SHRINE_REWARDS:
            choice = await ask(ctx, message, 'Lunar Shrine',
                               f'{note}\n\nOffer {cost} {economy.COIN}? You have {session.coins()}. '
                               f'Rewards left: {SHRINE_REWARDS - rewards}',
                               (('Offer', 'pay', discord.ButtonStyle.success),
                                ('Leave', 'leave', discord.ButtonStyle.secondary)))
            if choice != 'pay':
                break
            if not session.spend(cost):
                note = "You can't afford that."
                break
            cost += (cost + 1) // 2
            if not combat.roll(SHRINE_CHANCE, economy.get_items(session.user_id).get('purity', 0)):
                note = 'The shrine gives nothing.'
                continue
            key = items.random_lunar(passive_only=True)
            while economy.at_limit(session.user_id, key):
                key = items.random_lunar(passive_only=True)
            note = await offer_item(ctx, message, session, 'Lunar Shrine', 'The shrine offers:\n', key)
            rewards += 1
        await finish(ctx, message, 'Lunar Shrine', f'{note}\n\nYou leave the shrine.')

    async def cleansing_pool(ctx, message, session):
        view = PoolView(ctx.author, make_embed, session)
        await update(message, 'Cleansing Pool', embed=view.embed(), view=view)
        await view.wait()
        await finish(ctx, message, 'Cleansing Pool', f'{view.note}\n\nYou step away from the pool.')

    async def cave(ctx, message, session):
        player, power, tier = load_fighter(session.user_id, ctx.author.display_name)
        family_name = random.choice(list(FAMILIES))
        rooms = random.randint(*cave_rooms(tier, empact.score(session.user_id)))
        choice = await ask(ctx, message, 'Cave',
                           f'You found a cave, {rooms} rooms deep.\n\n'
                           'Coins you find are only yours if you make it out. Enter?',
                           (('Enter', 'enter', discord.ButtonStyle.primary),
                            ('Walk away', 'leave', discord.ButtonStyle.secondary)))
        if choice != 'enter':
            await finish(ctx, message, 'Cave', 'You walked past the cave.')
            return
        pot, note = 0, f'You step inside. {CAVE_LINES[family_name]}'
        for number in range(1, rooms + 1):
            uses = f'  |  equipment uses: {player.uses}' if player.equipment else ''
            choice = await ask(ctx, message, f'Cave - Room {number} of {rooms}',
                               f'{note}\n\n**You:** {player.health_text()}{uses}\n**Cave loot:** {pot} {economy.COIN}'
                               '\n\nThe path splits.',
                               (('Left', 'left', discord.ButtonStyle.primary),
                                ('Right', 'right', discord.ButtonStyle.primary),
                                ('Leave cave', 'leave', discord.ButtonStyle.secondary)))
            if choice not in ('left', 'right'):
                break
            room = pick(CAVE_ODDS)
            if room == 'nothing':
                note = 'An empty room.'
            elif room == 'coins':
                found = random.randint(1, 3)
                pot += found
                note = f'You found {found} {economy.COIN}'
            elif room == 'pod':
                answer = await ask(ctx, message, 'Cave - Lunar Pod',
                                   f'A lunar pod. Open it for {POD_COST} {economy.COIN}? You have {session.coins()}.',
                                   (('Open', 'open', discord.ButtonStyle.success),
                                    ('Leave it', 'leave', discord.ButtonStyle.secondary)))
                if answer != 'open':
                    note = 'You left the pod alone.'
                elif not session.spend(POD_COST):
                    note = "You can't afford to open it."
                else:
                    note = await open_pod(ctx, message, session, 'Cave - Lunar Pod')
            else:
                player.rest()
                group = empact.encounter(tier, FAMILIES[family_name])
                fight = Fight(spawn_enemies(None, tier, empact.cave_power(power), group), player, power)
                await update(message, 'Cave fight', view=None, embed=make_embed(
                    ctx.author, 'Cave', f'{found_text(fight)} blocks the way!'))
                await asyncio.sleep(STAGGER_PAUSE)
                won, report = await run_fight(ctx, message, session, fight)
                if not won:
                    lost = pay_penalty(session, fight, tier)
                    await finish(ctx, message, 'Defeat', f'{report}\n\nYou lost the cave loot ({pot} '
                                                         f'{economy.COIN}) and {lost} {economy.COIN}\n'
                                                         f'{record_loss(session)}')
                    return
                prize = prize_of(fight, tier)
                pot += prize
                note = f'You won the fight. {prize} {economy.COIN} added to the loot.'
                note = f'{note}\n{record_win(session, fight, cave=True)}'.strip()
                note = await boss_drops(ctx, message, session, fight, 'Cave', note)
                note = await totem_reward(ctx, message, session, player, fight, 'Cave', note)
                if player.hp <= 0:
                    note += "\nYour allies won, but you're too hurt to go deeper."
                    break
        total = session.add(pot)
        verb = 'would leave' if session.test else 'leave'
        await finish(ctx, message, 'Cave', f'{note}\n\nYou {verb} the cave with {total} {economy.COIN}')

    @bot.command()
    async def lookaround(ctx, code: str = None, forced: str = None):
        test = code is not None
        if test and (not test_code or code != test_code):
            await reply(ctx, make_embed(ctx.author, 'Look Around', 'Wrong code.'), notice=True)
            return
        if forced is not None and forced.lower() not in RESULTS:
            await reply(ctx, make_embed(ctx.author, 'Look Around', 'Results: ' + ', '.join(RESULTS)), notice=True)
            return
        if ctx.author.id in busy_players:
            await reply(ctx, make_embed(ctx.author, 'Look Around', 'Finish your current game first.'), notice=True)
            return
        if not test and economy.look_limit_enabled:
            allowed, reset = economy.use_timer(ctx.author.id, 'lookaround', LOOK_LIMIT, LOOK_WINDOW)
            if not allowed:
                await reply(ctx, make_embed(ctx.author, 'Look Around', f'You can look again <t:{reset}:R>.'), notice=True)
                return

        busy_players.add(ctx.author.id)
        log_steps.info('look around started by %s (test=%s)', ctx.author, test)
        message = None
        try:
            session = Session(ctx.author.id, test)
            message = await reply(ctx, make_embed(ctx.author, 'Look Around', 'You look around...'))
            clearing.hold(message)
            await asyncio.sleep(LOOK_PAUSE)
            result = forced.lower() if forced else None
            if result is None and not test:
                result = economy.take_seer(ctx.author.id)
            if result is None:
                for _ in range(1 + session.rerolls):
                    result = pick(BASE_ODDS)
                    if result != 'nothing':
                        break

            if result == 'interact':
                result = pick(INTERACT_ODDS)

            log_steps.info('%s: rolled %s', message.id, result)
            if result == 'nothing':
                await finish(ctx, message, 'Look Around', 'You found nothing.')
            elif result == 'coins':
                found = random.randint(1, 3)
                found = session.add(found)
                verb = 'would find' if test else 'found'
                await finish(ctx, message, 'Look Around', f'You {verb} {found} {economy.COIN}')
            elif result == 'pod':
                await lunar_pod(ctx, message, session)
            elif result == 'shrine':
                await shrine(ctx, message, session)
            elif result == 'cave':
                await cave(ctx, message, session)
            elif result == 'guarded':
                await guarded_pods(ctx, message, session)
            elif result == 'pool':
                await cleansing_pool(ctx, message, session)
            elif result == 'portal':
                await blue_portal(ctx, message, session)
            else:
                await combat_encounter(ctx, message, session, result)
        except asyncio.CancelledError:
            log_steps.info('look around by %s was ended', ctx.author)
            raise
        except discord.NotFound:
            log_steps.info('look around by %s: the message is gone', ctx.author)
        except BaseException:
            log_steps.exception('look around by %s stopped', ctx.author)
            await safety.give_up(ctx, message)
            raise
        finally:
            clearing.release(message)
            busy_players.discard(ctx.author.id)
            log_steps.info('look around by %s ended', ctx.author)

    @bot.command()
    async def inventory(ctx):
        view = InventoryView(ctx.author, make_embed, ctx.channel.id)
        await open_window(ctx, view.embed(), view)
        if ctx.channel.id in clearing.communal_channels():
            await asyncio.sleep(clearing.COMMUNAL_WINDOW_TIME)
            if not view.is_finished():
                await view.shut()
