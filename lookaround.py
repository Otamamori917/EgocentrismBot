import asyncio
import logging
import os
import random
from typing import Final
import discord
import clearing
import combat
import economy
import empact
import items
from enemies import ENEMIES
from games import busy_players, bomb_text, fire_select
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
LOOK_WINDOW: Final[int] = 60 * 60
PROMPT_TIME: Final[int] = 60
SHOP_TIME: Final[int] = 120
POD_COST: Final[int] = 1
SHOP_COST: Final[int] = 2
RARE_COST: Final[int] = 4
SELL_PRICE: Final[int] = 1
RARE_SELL_PRICE: Final[int] = 3
SHOP_SLOTS: Final[int] = 5
REROLL_COST: Final[int] = 4
BASE_ODDS: Final[tuple] = (('nothing', 35), ('coins', 25), ('enemy', 20), ('interact', 15), ('portal', 5))
INTERACT_ODDS: Final[tuple] = (('pod', 70), ('shrine', 15), ('cave', 10), ('guarded', 4.5), ('pool', 0.5))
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
    '**Guard** - Block incoming damage. Each bomb blocks up to 1 damage and is used up. You need a bomb to guard.\n'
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


def rest(player):
    player.bombs = combat.START_BOMBS
    player.cooldowns = {}
    player.cripple = player.cripple_stacks = 0
    player.burn = player.burn_stacks = 0
    player.round = 1
    player.last_use = None
    player.totem_active = False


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


WISPS: Final[tuple] = ('lesser', 'greater')
MINION: Final[dict] = {'name': 'Flying Beetle', 'emoji': economy.BEETLE, 'rank': 1, 'hp': 1, 'win': 0, 'loss': 0,
                       'moves': {}}


class Enemy(combat.Unit):
    def __init__(self, kind, name, tier=1, power=None):
        self.kind = kind
        self.tier = tier
        self.power = empact.TIERS[tier]['score'] if power is None else power
        self.stats = MINION if kind == 'minion' else ENEMIES[kind]
        self.scale = 1 if kind == 'minion' else empact.stat_scale(self.stats['rank'], self.power)
        super().__init__(name, round(self.stats['hp'] * self.scale, 1))
        self.bonus = 0.0
        self.staggered = False
        self.shelled = False
        self.locked = False
        self.stunned = 0
        self.rage = 0.0
        self.rapid = 0
        self.rapid_bonus = 0.0
        self.life = 0
        self.boost = 0.0
        self.boost_time = 0
        self.charge = 0.0
        self.fight = None
        for move, spec in self.stats['moves'].items():
            if 'wait' in spec:
                self.cooldowns[move] = spec['wait']

    def pick_move(self, banned=()):
        ready = [move for move in self.stats['moves'] if not self.cooldowns.get(move) and move not in banned]
        moves = self.stats['moves']
        for move in list(ready):
            if 'sun' in moves[move]:
                if self.hp < self.base * moves[move]['below']:
                    return move
                ready.remove(move)
            elif 'warp' in moves[move] and self.locked:
                ready.remove(move)
        for move in list(ready):
            if 'prefer' in moves[move] and len(ready) > 1:
                if random.random() < moves[move]['prefer']:
                    return move
                ready.remove(move)
        if not ready:
            return None
        weights = [3 if {'damage', 'balls', 'orb', 'well'} & moves[move].keys() else 1 for move in ready]
        return random.choices(ready, weights=weights)[0]

    def take(self, damage):
        return super().take(0 if self.immune else damage)

    def mother(self):
        if not self.fight or self.kind not in WISPS:
            return None
        return next((enemy.stats for enemy in self.fight.alive() if enemy.kind == 'grovetender'), None)

    def flight(self):
        flight = self.stats.get('flight', 0)
        if self.boost_time:
            flight = max(flight, self.boost)
        mother = self.mother()
        if mother:
            flight += mother['mother_flight']
        return round(flight, 4)

    def power_up(self):
        mother = self.mother()
        return 1 + self.charge + (mother['mother_damage'] if mother else 0)


class Fight:
    def __init__(self, enemies, player):
        self.enemies = enemies
        self.player = player
        self.acid = 0
        self.orbs = []
        self.wells = []
        self.sun = None
        self.slows = {}
        self.swarms = []
        self.dazed = False
        for enemy in enemies:
            enemy.fight = self

    @property
    def slow(self):
        return sum(entry['stacks'] for entry in self.slows.values())

    @property
    def slow_bonus(self):
        return sum(entry['bonus'] for entry in self.slows.values())

    def add_slow(self, source, bonus, lasts):
        entry = self.slows.setdefault(source, {'stacks': 0, 'bonus': 0.0, 'time': lasts})
        entry['stacks'] += 1
        entry['bonus'] += bonus

    def alive(self):
        return [enemy for enemy in self.enemies if enemy.hp > 0]

    def standing(self):
        return [enemy for enemy in self.alive() if enemy.kind != 'minion']

    def count(self, *kinds):
        return sum(enemy.kind in kinds for enemy in self.alive())

    def add_enemy(self, kind):
        number = sum(enemy.kind == kind for enemy in self.enemies) + 1
        name = ENEMIES[kind]['name']
        if kind != 'queen' or number > 1:
            name += f' {number}'
        enemy = Enemy(kind, name, self.enemies[0].tier, self.enemies[0].power)
        enemy.fight = self
        self.enemies.append(enemy)

    def room_for(self, kind, waiting):
        if self.count(*ENEMIES) + len(waiting) >= empact.MAX_ENEMIES:
            return False
        if kind == 'queen':
            return self.count('queen') + waiting.count('queen') < empact.MAX_QUEENS
        return True

    def beetle_call(self, enemy, spec, waiting, log):
        number, found = random.random(), None
        for kind in ('queen', 'guard', 'beetle'):
            chance = spec['chance'] if kind == 'beetle' else empact.BEETLE_SUMMONS[kind][enemy.tier]
            if number < chance:
                found = kind
                break
            number -= chance
        if found == 'beetle' and self.count('beetle') + waiting.count('beetle') >= spec['max_beetles']:
            found = None
        if found and self.room_for(found, waiting):
            waiting.append(found)
            log.add(enemy, f'called for help, a {ENEMIES[found]["name"]} answered')
        else:
            log.add(enemy, 'called for help, nothing came')

    def queen_call(self, enemy, spec, waiting, log):
        came = []
        for kind, most in spec['summon'].items():
            for _ in range(random.randint(0, most)):
                if self.room_for(kind, waiting):
                    waiting.append(kind)
                    came.append(ENEMIES[kind]['name'])
        summary = ', '.join(f'{came.count(name)}x {name}' for name in dict.fromkeys(came)) or 'nothing'
        called = 'called her brood' if enemy.kind == 'queen' else 'called souls'
        log.add(enemy, f'{called}: {summary}')

    def choose_moves(self, fighting):
        moves = {}
        for enemy in sorted(fighting, key=lambda other: other.kind == 'queen'):
            if enemy.staggered or enemy.stunned or enemy.kind == 'minion':
                continue
            banned = ('hardened shell',) if 'defend' in moves.values() else ()
            moves[enemy] = enemy.pick_move(banned)
        return moves

    def tick_orbs(self, log):
        player, damage = self.player, 0
        for orb in list(self.orbs):
            if random.random() < orb['chance'] + self.slow_bonus:
                damage += orb['damage']
                log.add(player, f'hit by a slow orb for {combat.percent(orb["damage"], player.base)} damage')
                self.orbs.remove(orb)
                continue
            orb['left'] -= 1
            if not orb['left']:
                self.orbs.remove(orb)
        return damage

    def tick_slows(self):
        for source, entry in list(self.slows.items()):
            entry['time'] -= 1
            if not entry['time']:
                del self.slows[source]

    def tick_swarms(self, log):
        player, damage, hits = self.player, 0, 0
        for swarm in self.swarms:
            if random.random() < swarm['chance'] + self.slow_bonus:
                damage += swarm['damage']
                hits += 1
        self.swarms = []
        if hits:
            noun = 'wisp' if hits == 1 else 'wisps'
            log.add(player, f'{hits} minor {noun} hit again for {combat.percent(damage, player.base)} damage')
        return damage

    def tick_wells(self, log):
        for well in list(self.wells):
            well['left'] -= 1
            if random.random() < well['chance']:
                self.add_slow('gravity', well['bonus'], well['lasts'])
                log.add(self.player, 'slowed by gravity')
                well['left'] = 0
            if not well['left']:
                self.wells.remove(well)

    def tick_sun(self, log):
        player, sun = self.player, self.sun
        if not sun or player.hp <= 0:
            return
        if random.random() < sun['chance']:
            log.add(player, f'burned by the SUN, lost {player.take(sun["damage"])}')
        sun['left'] -= 1
        if not sun['left']:
            self.sun = None

    def report(self, log):
        player = self.player
        blocks = []
        for enemy in self.enemies:
            if enemy.hp <= 0 and enemy not in log.lines:
                continue
            tags = combat.status_tags(enemy) + (f' | raging +{enemy.rage:.0%}' if enemy.rage else '')
            tags += f' | flight {enemy.flight():.0%}' if enemy.flight() else ''
            tags += f' | charged +{enemy.charge:.0%}' if enemy.charge else ''
            header = f'{enemy.stats["emoji"]} **{enemy.name}** (❤️ {enemy.health_percent()}{tags}):'
            blocks.append(log.block(enemy, header))
        tags = combat.status_tags(player) + (f' | slow x{self.slow}' if self.slow else '')
        tags += (' | burning x1' if self.sun else '') + (f' | acid x{self.acid}' if self.acid else '')
        header = f'**You** ({player.health_text()} | {bomb_text(player.bombs)}{tags}):'
        blocks.append(log.block(player, header))
        return '\n\n'.join(blocks)

    def play_round(self, action, amount, target, use_equipment=False):
        log = combat.BattleLog()
        player = self.player
        self.dazed = False
        moves = self.choose_moves(self.alive())
        for enemy, move in moves.items():
            spec = enemy.stats['moves'].get(move, {})
            enemy.phased = 'teleport' in spec or 'warp' in spec
        if use_equipment or action == 'hellfire':
            player.activate(self.alive(), log)

        dealt, heal = 0, 0
        if action == 'fire':
            dealt, heal = player.shoot(amount, log, target.name, target.base, target.flight())
        elif action == 'orbit':
            player.orbit(log)
        elif action == 'wait':
            log.add(player, 'waited')
        elif action == 'stagger':
            log.add(player, 'staggered')

        incoming, balls = 0, 0
        stopped, negated = 0, False
        waiting, launched = [], 0
        orbs, wells, sun = [], [], None
        fighting = self.alive()
        boosts, slows, swarms = [], [], []
        receiver = target
        if dealt:
            receiver = next((enemy for enemy, move in moves.items()
                             if move == 'defend' and enemy is not target), target)
        if receiver is not target:
            log.add(receiver, f'defends {target.name}')

        for enemy in fighting:
            taken = dealt if enemy is receiver else 0
            if enemy.kind == 'minion':
                enemy.hp = max(0, enemy.hp - taken)
                enemy.life -= 1
                if enemy.hp and enemy.life <= 0:
                    enemy.hp = 0
                    log.add(enemy, 'flew off')
                enemy.end_round(None, 0, log)
                continue

            move = moves.get(enemy)
            if enemy.staggered or enemy.stunned:
                enemy.staggered = False
                enemy.stunned = max(0, enemy.stunned - 1)
                log.add(enemy, 'staggered')
            elif move is None:
                log.add(enemy, 'recharging')
            spec = enemy.stats['moves'].get(move, {})

            if taken and 'armor' in enemy.stats:
                absorbed = min(taken, enemy.stats['armor'] * enemy.scale)
                taken -= absorbed
                log.add(enemy, f'armor absorbed {combat.percent(absorbed, enemy.base)}')
            if taken and 'passive' in enemy.stats and enemy.kind == 'elder':
                hits = round(dealt / player.damage)
                enemy.rage += empact.RAGE_PER_HIT * enemy.scale * hits
                log.add(enemy, f'rages, +{enemy.rage:.0%} hit chance and damage')

            if 'shots' in spec:
                chance = (spec['chance'] + enemy.bonus) * (1 + enemy.rage) + self.slow_bonus
                if enemy.rapid:
                    chance += enemy.rapid_bonus
                    enemy.rapid -= 1
                if enemy.locked:
                    chance, enemy.locked = 1, False
                hits = sum(random.random() < chance for _ in range(spec['shots']))
                damage = hits * spec['damage'] * (1 + enemy.rage) * enemy.power_up()
                enemy.charge = 0.0
                incoming += damage
                enemy.bonus = 0.0
                outcome = f'for {combat.percent(damage, player.base)} damage' if hits else 'and missed'
                log.add(enemy, f'used {move} {outcome}')
                if hits and action == 'guard' and 'brute' in enemy.stats:
                    if random.random() < enemy.stats['brute'] * enemy.scale:
                        self.dazed = True
                        log.add(enemy, 'used brute force, you are staggered')
            elif move == 'approach':
                enemy.bonus += spec['bonus'] * enemy.scale
                log.add(enemy, f'approached, next attack +{enemy.bonus:.0%}')
            elif move == 'rapid approach':
                enemy.rapid, enemy.rapid_bonus = spec['attacks'], spec['rapid'] * enemy.scale
                log.add(enemy, f'closed in, next {enemy.rapid} attacks +{enemy.rapid_bonus:.0%}')
            elif 'block' in spec:
                block = (spec['cover'] if enemy is receiver and receiver is not target else spec['block']) * enemy.scale
                blocked = min(taken, block)
                if taken > block:
                    enemy.staggered = True
                taken -= blocked
                if enemy is receiver:
                    stopped = blocked
                log.add(enemy, f'guarded and blocked {combat.percent(blocked, enemy.base)}' if blocked else 'guarded')
            elif 'balls' in spec:
                chance = spec['chance'] + self.slow_bonus
                hits = sum(random.random() < chance for _ in range(random.randint(*spec['balls'])))
                balls += hits
                log.add(enemy, f'vomited acid, {hits} on target' if hits else 'vomited acid and missed')
            elif 'shell' in spec:
                enemy.shelled = enemy.immune = True
                if enemy is receiver:
                    stopped = dealt
                taken = 0
                log.add(enemy, 'used hardened shell')
            elif 'minion' in spec:
                if random.random() < spec['chance'] + self.slow_bonus:
                    launched += 1
                    log.add(enemy, 'sent a flying beetle, you are crippled')
                else:
                    log.add(enemy, 'sent a flying beetle and missed')
            elif 'chains' in spec:
                chance = spec['chance'] + enemy.bonus + self.slow_bonus
                hits = sum(random.random() < chance for _ in range(spec['chains']))
                damage = hits * spec['damage'] * enemy.power_up()
                enemy.charge = 0.0
                incoming += damage
                slows += [(spec['slow'] * enemy.scale, spec['lasts'])] * hits
                outcome = (f'{hits} hit for {combat.percent(damage, player.base)} damage' if hits
                           else 'all missed')
                log.add(enemy, f'sent scorched chains, {outcome}')
            elif 'swarm' in spec:
                chance = spec['chance'] + enemy.bonus + self.slow_bonus
                hits = sum(random.random() < chance for _ in range(spec['swarm']))
                each = spec['damage'] * enemy.power_up()
                enemy.charge = 0.0
                incoming += hits * each
                swarms += [{'chance': spec['linger'], 'damage': each}] * hits
                outcome = (f'{hits} hit for {combat.percent(hits * each, player.base)} damage' if hits
                           else 'all missed')
                log.add(enemy, f'sent a disciple swarm, {outcome}')
            elif 'boost' in spec:
                boosts.append((enemy, spec))
            elif 'charge' in spec:
                enemy.charge += spec['charge']
                log.add(enemy, f'charged up, next attack +{enemy.charge:.0%} damage')
                for mother in fighting:
                    if mother.kind == 'grovetender':
                        mother.charge += spec['charge']
            elif 'teleport' in spec or 'warp' in spec:
                enemy.locked = enemy.locked or 'warp' in spec
                safe = ', took no damage' if taken else ''
                log.add(enemy, f'{"warped behind you" if "warp" in spec else "teleported"}{safe}')
                if enemy is receiver:
                    negated = True
                taken = 0
            elif 'orb' in spec:
                orbs.append({'left': spec['turns'], 'chance': spec['chance'], 'damage': spec['damage']})
                log.add(enemy, 'emitted a slow orb')
            elif 'well' in spec:
                wells.append({'left': spec['turns'], 'chance': spec['chance'], 'lasts': spec['lasts'],
                              'bonus': spec['bonus'] * enemy.scale})
                log.add(enemy, 'threw a gravity ball')
            elif 'sun' in spec:
                sun = {'left': spec['rounds'], 'chance': spec['chance'], 'damage': spec['damage']}
                enemy.stunned = spec['stagger']
                log.add(enemy, 'unleashed the SUN, you are burning')
            elif 'summon' in spec:
                self.queen_call(enemy, spec, waiting, log)
            elif move == 'call':
                self.beetle_call(enemy, spec, waiting, log)

            recharge = spec.get('recharge', 0)
            if 'passive' in enemy.stats and enemy.kind == 'queen' and move != 'call':
                recharge = max(0, recharge - self.count('beetle', 'guard'))
            enemy.hp = max(0, enemy.hp - taken)
            enemy.end_round(move, recharge, log)
            enemy.immune = False
            if enemy.shelled:
                enemy.shelled = False
                enemy.staggered = True

        if action == 'fire':
            heal = player.mend(stopped, log, negated)

        for enemy in self.enemies:
            enemy.boost_time = max(0, enemy.boost_time - 1)
            enemy.phased = False
        for enemy, spec in boosts:
            enemy.boost, enemy.boost_time = spec['boost'], spec['lasts']
            log.add(enemy, f'used lesser, flight {enemy.flight():.0%} for {spec["lasts"]} rounds')
            for mother in self.alive():
                if mother.kind == 'grovetender':
                    mother.boost = max(enemy.flight(), mother.boost if mother.boost_time else 0)
                    mother.boost_time = spec['lasts']

        for kind in waiting:
            self.add_enemy(kind)

        incoming += self.tick_orbs(log) + self.tick_swarms(log)
        if action == 'guard':
            incoming = player.block(incoming, log)
            if balls:
                balls = player.block_balls(balls, log)
        player.settle(incoming, heal, log)
        self.acid += balls
        if self.acid and player.hp > 0:
            self.acid -= 1
            log.add(player, f'melted by acid, lost {player.take(1)}')
        self.tick_sun(log)
        self.tick_slows()
        self.tick_wells(log)
        for bonus, lasts in slows:
            self.add_slow('chains', bonus, lasts)
        if slows:
            log.add(player, f'slowed by {len(slows)} chain{"s" if len(slows) > 1 else ""}')
        self.swarms += swarms
        self.orbs += orbs
        self.wells += wells
        self.sun = sun or self.sun
        player.finish_round(action, log)

        for _ in range(launched):
            number = sum(enemy.kind == 'minion' for enemy in self.enemies) + 1
            minion = Enemy('minion', f'Flying Beetle {number}')
            minion.life = ENEMIES['queen']['moves']['minion']['life']
            self.enemies.append(minion)
        minions = [enemy for enemy in self.alive() if enemy.kind == 'minion']
        if minions or any(enemy.kind == 'minion' for enemy in self.enemies):
            player.cripple = max((enemy.life for enemy in minions), default=0)
            player.cripple_stacks = len(minions)
        return log


def spawn_enemies(kind=None, tier=1, power=None, group=None):
    forced = {'elder': ('elder',), 'lemurians': ('lemurian', 'lemurian'), 'lemurian': ('lemurian',),
              'beetle': ('beetle',), 'guard': ('guard',), 'queen': ('queen',),
              'child': ('child',), 'parent': ('parent',), 'grandparent': ('grandparent',),
              'lesser': ('lesser',), 'greater': ('greater',), 'grovetender': ('grovetender',)}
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
        if player.can('fire'):
            self.add_fire(player.throw_limit())
        if player.can('orbit'):
            self.add_choice('Orbit', 'orbit', discord.ButtonStyle.primary)
        if player.can('guard'):
            self.add_choice('Guard', 'guard', discord.ButtonStyle.secondary)
        if player.equipment_ready() and not use_equipment:
            self.add_equipment()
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
    limit = player.max_bombs // 2 if player.count('transcendence') else player.max_bombs
    power = empact.score(user_id)
    lines = [f'**Empact:** {power} (Tier {empact.TIERS[empact.tier(power)]["name"]})',
             f'**Health:** {player.max_hp:g}']
    if player.shield_max:
        lines.append(f'**Forcefield:** {player.shield_max:g} ({player.resist:.0%} resist when full)')
    lines += [f'**Damage per hit:** {player.damage:g}',
              f'**Hit chance:** {player.hit_chance:.0%}',
              f'**Bomb storage:** {player.max_bombs} (throw up to {limit})',
              f'**Bombs per orbit:** {player.orbit_gain}' + (', 1 round recharge' if player.count('convergence') else ''),
              f'**Can guard:** {"No" if player.tithe else "Yes"}']
    glass = player.chance(player.stacked('glass', combat.GLASS_CHANCE, combat.GLASS_STEP))
    if glass:
        lines.append(f'**Extra hit chance:** {glass:.0%}')
    if counts.get('irradiant'):
        lines.append(f'**Irradiant:** +{player.boost - 1:.0%} health and damage, '
                     f'+{player.chance_boost - 1:.1%} chances')
    heal = player.chance(player.stacked('corpsebloom', 0.10, 0.02))
    if heal:
        lines.append(f'**Heal on hit chance:** {heal:.0%}')
    keep = 0 if player.tithe else player.chance(player.stacked('stone_pauldron', 0.40, 0.05))
    if keep:
        lines.append(f'**Keep bomb on block:** {keep:.0%}')
    if player.equipment:
        lines.append(f'**Equipment uses per fight:** {player.uses}')
    if player.rerolls:
        lines.append(f'**Purity rerolls:** {player.rerolls}')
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
        self.build()

    def embed(self):
        lines = [f'{index + 1}. ~~{items.label(key)}~~ sold' if self.sold[index]
                 else f'{index + 1}. {items.label(key)} - {buy_price(key)} {economy.COIN}'
                 for index, key in enumerate(self.stock)]
        coins = self.session.coins()
        return self.make_embed(self.owner, 'Bazaar Between Time',
                               f'{self.note}\n\n' + '\n'.join(lines) + f'\n\nYou have {coins} {economy.COIN}')

    def build(self):
        self.clear_items()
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
        for index in range(SHOP_SLOTS):
            button = discord.ui.Button(label=f'Buy {index + 1}', style=discord.ButtonStyle.success,
                                       disabled=self.sold[index], row=0)
            button.callback = self.make_buy(index)
            self.add_item(button)
        reroll = discord.ui.Button(label=f'Reroll ({self.reroll_cost} coins)', style=discord.ButtonStyle.primary,
                                   disabled=all(self.sold), row=1)
        reroll.callback = self.reroll
        self.add_item(reroll)
        sell = discord.ui.Button(label='Sell', style=discord.ButtonStyle.danger, row=1)
        sell.callback = self.sell
        self.add_item(sell)
        leave = discord.ui.Button(label='Leave', style=discord.ButtonStyle.secondary, row=1)
        leave.callback = self.leave
        self.add_item(leave)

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
        self.note = 'You left it on the shelf.'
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
        edited = await message.edit(**kwargs)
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
        while player.hp > 0 and fight.standing():
            if target.hp <= 0:
                target = fight.alive()[0]
            if player.staggered() or fight.dazed:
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
        return player.hp > 0, fight.report(log)

    def pay_penalty(session, fight, tier):
        loss = penalty_of(fight, tier)
        return economy.lose_coins(session.user_id, loss) if loss and not session.test else 0

    async def totem_reward(ctx, message, session, player, title, text):
        if not (player.totem_active and combat.roll(player.chance(combat.TOTEM_CHANCE), player.rerolls)):
            return text
        key = items.random_lunar(passive_only=True)
        outcome = await offer_item(ctx, message, session, title, f'{text}\n\nThe totem rewards you:\n', key)
        return f'{text}\n{outcome}'

    def load_fighter(user_id):
        power = empact.score(user_id)
        player = combat.Player('You', economy.get_items(user_id), economy.get_equipment(user_id))
        return player, power, empact.tier(power)

    async def combat_encounter(ctx, message, session, kind):
        player, power, tier = load_fighter(session.user_id)
        fight = Fight(spawn_enemies(kind, tier, power), player)
        choice = await ask(ctx, message, 'Enemy!', f'{found_text(fight)} appeared. Fight or run?',
                           (('Fight', 'fight', discord.ButtonStyle.danger),
                            ('Run', 'run', discord.ButtonStyle.secondary)))
        if choice != 'fight':
            await finish(ctx, message, 'Enemy!', 'You got away.')
            return
        won, report = await run_fight(ctx, message, session, fight)
        if not won:
            lost = pay_penalty(session, fight, tier)
            await finish(ctx, message, 'Defeat', f'{report}\n\nYou lost {lost} {economy.COIN}')
            return
        prize = session.add(prize_of(fight, tier))
        result = f'{report}\n\nYou {"would win" if session.test else "won"} {prize} {economy.COIN}'
        result = await totem_reward(ctx, message, session, player, 'Victory', result)
        await finish(ctx, message, 'Victory', result)

    async def open_pod(ctx, message, session, title):
        key = items.random_lunar()
        if key in items.EQUIPMENT and session.held_equipment() == key:
            return f'You found {items.label(key)}, which you already hold.'
        return await offer_item(ctx, message, session, title, 'The pod holds:\n', key)

    async def guarded_pods(ctx, message, session):
        player, power, tier = load_fighter(session.user_id)
        pods = random.randint(*GUARDED_PODS)
        fight = Fight(spawn_enemies(None, tier, power, empact.defenders(tier)), player)
        choice = await ask(ctx, message, 'Guarded Pods',
                           f'You found {pods} lunar pods, guarded by {found_text(fight)}. Fight for them?',
                           (('Fight', 'fight', discord.ButtonStyle.danger),
                            ('Run', 'run', discord.ButtonStyle.secondary)))
        if choice != 'fight':
            await finish(ctx, message, 'Guarded Pods', 'You left the pods behind.')
            return
        won, report = await run_fight(ctx, message, session, fight)
        if not won:
            lost = pay_penalty(session, fight, tier)
            await finish(ctx, message, 'Defeat', f'{report}\n\nYou lost {lost} {economy.COIN}')
            return
        prize = session.add(prize_of(fight, tier))
        note = f'{report}\n\nYou {"would win" if session.test else "won"} {prize} {economy.COIN}'
        note = await totem_reward(ctx, message, session, player, 'Guarded Pods', note)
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
        player, power, tier = load_fighter(session.user_id)
        family_name = random.choice(list(FAMILIES))
        rooms = random.randint(*CAVE_ROOMS[tier])
        choice = await ask(ctx, message, 'Cave',
                           f'You found a cave, {rooms} rooms deep. {CAVE_LINES[family_name]}\n\n'
                           'Coins you find are only yours if you make it out. Enter?',
                           (('Enter', 'enter', discord.ButtonStyle.primary),
                            ('Walk away', 'leave', discord.ButtonStyle.secondary)))
        if choice != 'enter':
            await finish(ctx, message, 'Cave', 'You walked past the cave.')
            return
        pot, note = 0, 'You step inside.'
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
                rest(player)
                group = empact.encounter(tier, FAMILIES[family_name])
                fight = Fight(spawn_enemies(None, tier, empact.cave_power(power), group), player)
                await update(message, 'Cave fight', view=None, embed=make_embed(
                    ctx.author, 'Cave', f'{found_text(fight)} blocks the way!'))
                await asyncio.sleep(STAGGER_PAUSE)
                won, report = await run_fight(ctx, message, session, fight)
                if not won:
                    lost = pay_penalty(session, fight, tier)
                    await finish(ctx, message, 'Defeat', f'{report}\n\nYou lost the cave loot ({pot} '
                                                         f'{economy.COIN}) and {lost} {economy.COIN}')
                    return
                prize = prize_of(fight, tier)
                pot += prize
                note = f'You won the fight. {prize} {economy.COIN} added to the loot.'
                note = await totem_reward(ctx, message, session, player, 'Cave', note)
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
        except BaseException:
            log_steps.exception('look around by %s stopped', ctx.author)
            raise
        finally:
            clearing.release(message)
            busy_players.discard(ctx.author.id)
            log_steps.info('look around by %s ended', ctx.author)

    @bot.command()
    async def inventory(ctx):
        view = InventoryView(ctx.author, make_embed, ctx.channel.id)
        await open_window(ctx, view.embed(), view)