import math
import random
from typing import Final
import items

BASE_HP: Final[int] = 10
START_BOMBS: Final[int] = 1
MAX_BOMBS: Final[int] = 6
ORBIT_GAIN: Final[int] = 2
HIT_CHANCE: Final[float] = 0.7
MIN_HIT_CHANCE: Final[float] = 0.1
EFFECT_ROUNDS: Final[int] = 8
EFFIGY_CHANCE: Final[float] = 0.5
EFFIGY_REPEAT_CHANCE: Final[float] = 0.25
BURN_CHANCE: Final[float] = 0.4
BURN_DAMAGE: Final[int] = 2
TOTEM_CHANCE: Final[float] = 0.2
EQUIPMENT_GAP: Final[int] = 2
SHIELD_RESIST: Final[float] = 0.3
SHIELD_RESIST_STEP: Final[float] = 0.05
SHIELD_RESIST_CAP: Final[float] = 0.8
EGO_DAMAGE: Final[float] = 0.25
EGO_MISS: Final[float] = 0.10
EGO_MISS_STEP: Final[float] = 0.05
GLASS_CHANCE: Final[float] = 0.05
GLASS_HP: Final[float] = 0.5
GLASS_STEP: Final[float] = 0.05
PEARL_HP: Final[int] = 2
PEARL_HP_STEP: Final[int] = 1
IRRADIANT_BOOST: Final[float] = 0.10
IRRADIANT_STEP: Final[float] = 0.05
IRRADIANT_CHANCE_CAP: Final[float] = 0.25
IRRADIANT_CHANCE_FALLOFF: Final[float] = 0.8
BLOCKED_HEAL: Final[float] = 0.5


def percent(value, base=BASE_HP):
    return f'{round(100 * value / base, 1):g}%'


def round_up(value, base):
    return math.ceil(round(1000 * value / base, 4)) / 10


def roll(chance, rerolls=0):
    return any(random.random() < chance for _ in range(1 + rerolls))


def status_tags(unit):
    tags = f' | crippled x{unit.cripple_stacks}' if unit.cripple else ''
    if unit.burn:
        tags += f' | burning x{unit.burn_stacks}'
    return tags


class BattleLog:
    def __init__(self):
        self.lines = {}

    def add(self, unit, text):
        self.lines.setdefault(unit, []).append(text)

    def block(self, unit, header):
        return header + ''.join(f'\n- {line}' for line in self.lines.get(unit, ()))


class Unit:
    def __init__(self, name, hp):
        self.name = name
        self.hp = hp
        self.base = hp
        self.cooldowns = {}
        self.cripple = 0
        self.cripple_stacks = 0
        self.burn = 0
        self.burn_stacks = 0
        self.burn_rerolls = 0
        self.burn_chance = BURN_CHANCE
        self.immune = False
        self.phased = False

    def take(self, damage):
        self.hp = max(0, round(self.hp - damage, 4))
        return f'{percent(damage, self.base)} health'

    def health_percent(self):
        return f'{round_up(self.hp, self.base):g}%'

    def shield_percent(self):
        return 0

    def flight(self):
        return 0

    def lands(self, chance):
        flight = self.flight()
        return max(MIN_HIT_CHANCE, chance - flight) if flight else chance

    def end_round(self, used, recharge, log):
        for move in list(self.cooldowns):
            self.cooldowns[move] = max(0, self.cooldowns[move] - 1)
        if used:
            self.cooldowns[used] = recharge + (self.cripple_stacks if self.cripple else 0)
        self.cripple = max(0, self.cripple - 1)
        if not self.cripple:
            self.cripple_stacks = 0
        if self.burn:
            self.burn -= 1
            for _ in range(self.burn_stacks):
                if self.hp > 0 and not self.immune and roll(self.burn_chance, self.burn_rerolls):
                    log.add(self, f'burned, losing {self.take(BURN_DAMAGE)}')
            if not self.burn:
                self.burn_stacks = 0

    def add_cripple(self):
        self.cripple = self.cripple or EFFECT_ROUNDS
        self.cripple_stacks += 1

    def add_burn(self, rerolls, chance=BURN_CHANCE):
        self.burn_chance = chance
        self.burn = self.burn or EFFECT_ROUNDS
        self.burn_stacks += 1
        self.burn_rerolls = rerolls


class Player(Unit):
    def __init__(self, name, counts=None, equipment=None):
        self.counts = counts or {}
        self.equipment = equipment
        self.tithe = self.count('tithe') > 0
        irradiant = self.count('irradiant')
        self.boost = 1 + self.stacked('irradiant', IRRADIANT_BOOST, IRRADIANT_STEP)
        self.chance_boost = 1 + IRRADIANT_CHANCE_CAP * (1 - IRRADIANT_CHANCE_FALLOFF ** irradiant)
        health = BASE_HP - GLASS_HP * min(self.count('glass'), items.LIMITS['glass'])
        health += self.stacked('pearl', PEARL_HP, PEARL_HP_STEP)
        self.max_hp = round(health * self.boost, 2)
        super().__init__(name, self.max_hp)
        self.shield_max = self.max_hp if self.tithe else 0
        self.shield = self.shield_max
        self.resist = min(SHIELD_RESIST_CAP, self.stacked('tithe', SHIELD_RESIST, SHIELD_RESIST_STEP))
        self.bombs = START_BOMBS
        self.max_bombs = MAX_BOMBS + self.count('transcendence') + irradiant
        self.orbit_gain = ORBIT_GAIN + self.count('convergence') + irradiant
        self.damage = (1 + EGO_DAMAGE * self.count('ego')) * self.boost
        self.hit_chance = self.chance(max(MIN_HIT_CHANCE, HIT_CHANCE - self.stacked('ego', EGO_MISS, EGO_MISS_STEP)))
        self.rerolls = self.count('purity')
        self.uses = 1 + self.count('light_pauldron')
        self.round = 1
        self.last_use = None
        self.blooms = []
        self.totem_active = False

    def count(self, key):
        return self.counts.get(key, 0)

    def chance(self, base):
        return min(1.0, base * self.chance_boost)

    def throw_limit(self):
        limit = self.max_bombs // 2 if self.count('transcendence') else self.max_bombs
        return min(self.bombs, limit)

    def stacked(self, key, base, step):
        amount = self.count(key)
        return base + step * (amount - 1) if amount else 0

    def can(self, action):
        if self.cooldowns.get(action):
            return False
        if action == 'fire':
            return self.bombs > 0
        if action == 'guard':
            return not self.tithe and self.bombs > 0
        return True

    def has_move(self):
        return any(self.can(action) for action in ('fire', 'orbit', 'guard'))

    def staggered(self):
        return not self.has_move() and not self.equipment_ready()

    def equipment_ready(self):
        if not self.equipment or self.uses <= 0:
            return False
        return self.last_use is None or self.round - self.last_use > EQUIPMENT_GAP

    def activate(self, opponents, log):
        if not self.equipment_ready():
            return None
        key = self.equipment
        self.uses -= 1
        self.last_use = self.round
        log.add(self, f'used {items.label(key)}')
        reachable = [target for target in opponents if not target.phased]
        if key in ('effigyofgrief', 'hellfire'):
            for target in opponents:
                if target.phased:
                    log.add(target, 'out of reach')
        if key == 'effigyofgrief':
            for target in reachable:
                if roll(target.lands(self.chance(EFFIGY_REPEAT_CHANCE if target.cripple else EFFIGY_CHANCE)), self.rerolls):
                    target.add_cripple()
                    log.add(target, 'crippled')
                else:
                    log.add(target, 'resisted')
        elif key == 'hellfire':
            for target in reachable:
                if not target.flight() or roll(target.lands(1), self.rerolls):
                    target.add_burn(self.rerolls, self.chance(BURN_CHANCE))
                    log.add(target, 'set on fire')
                else:
                    log.add(target, 'resisted')
        elif key == 'totem':
            self.totem_active = True
            self.equipment = None
        return key

    def shoot(self, amount, log, target_name, target_base=BASE_HP, flight=0):
        amount = max(0, min(amount, self.throw_limit()))
        self.bombs -= amount
        chance = max(MIN_HIT_CHANCE, self.hit_chance - flight) if flight else self.hit_chance
        hits = sum(roll(chance, self.rerolls) for _ in range(amount))
        glass_chance = self.chance(self.stacked('glass', GLASS_CHANCE, GLASS_STEP))
        extra = sum(roll(glass_chance, self.rerolls) for _ in range(hits)) if glass_chance else 0
        shattered = f' (+{extra} from Shaped Glass)' if extra else ''
        hits += extra
        outcome = (f'{hits} on target{shattered} for {percent(hits * self.damage, target_base)} damage'
                   if hits else 'missed')
        log.add(self, f'threw {amount} 💣 at {target_name}, {outcome}')
        heal_chance = self.chance(self.stacked('corpsebloom', 0.10, 0.02))
        self.blooms = [roll(heal_chance, self.rerolls) for _ in range(hits)] if heal_chance else []
        return hits * self.damage, sum(self.blooms)

    def mend(self, blocked, log, negated=False):
        covered = blocked / self.damage
        heal = 0 if negated else sum(1 - (1 - BLOCKED_HEAL) * min(1, max(0, covered - index))
                                     for index, bloomed in enumerate(self.blooms) if bloomed)
        self.blooms = []
        if heal:
            log.add(self, f'healed {percent(heal, self.base)}')
        return heal

    def orbit(self, log):
        gained = max(0, min(self.orbit_gain, self.max_bombs - self.bombs))
        self.bombs += gained
        log.add(self, f'orbited and gained {gained} 💣')

    def block(self, incoming, log):
        keep_chance = 0 if self.tithe else self.chance(self.stacked('stone_pauldron', 0.40, 0.05))
        blocked = 0
        while blocked < incoming and self.bombs > 0:
            blocked += min(1, incoming - blocked)
            if not (keep_chance and roll(keep_chance, self.rerolls)):
                self.bombs -= 1
        log.add(self, f'guarded and blocked {percent(blocked, self.base)}' if blocked else 'guarded')
        return incoming - blocked

    def block_balls(self, balls, log):
        keep_chance = 0 if self.tithe else self.chance(self.stacked('stone_pauldron', 0.40, 0.05))
        stopped = 0
        while stopped < balls and self.bombs > 0:
            stopped += 1
            if not (keep_chance and roll(keep_chance, self.rerolls)):
                self.bombs -= 1
        if stopped:
            log.add(self, f'stopped {stopped} acid')
        return balls - stopped

    def shield_percent(self):
        return round_up(self.shield, self.shield_max) if self.shield_max else 0

    def take(self, damage):
        if self.shield <= 0:
            return super().take(damage)
        before = self.shield_percent()
        damage *= 1 - self.resist * self.shield / self.shield_max
        absorbed = min(self.shield, damage)
        self.shield = round(self.shield - absorbed, 4)
        text = f'{round(before - self.shield_percent(), 1):g}% forcefield'
        health = round(damage - absorbed, 4)
        if health:
            text += f' and {super().take(health)}'
        return text

    def settle(self, damage, heal, log):
        self.hp += heal
        if damage:
            shielded = self.shield > 0
            lost = self.take(damage)
            if shielded:
                log.add(self, f'lost {lost}')
        self.hp = min(self.max_hp, self.hp)

    def health_text(self):
        text = f'❤️ {self.health_percent()}'
        if self.shield_max:
            text += f' + 🛡️ {self.shield_percent():g}% forcefield'
        return text

    def finish_round(self, action, log):
        recharge = 1 if action == 'orbit' and self.count('convergence') else 0
        self.end_round(action if action in ('fire', 'orbit', 'guard') else None, recharge, log)
        self.round += 1


def resolve_duel(players, choices):
    log = BattleLog()
    pairs = (players, players[::-1])
    equipped = {}
    for player, enemy in pairs:
        action, _, use_equipment = choices[player]
        if use_equipment or action == 'hellfire':
            equipped[player] = player.activate([enemy], log)

    dealt = {player: (0, 0) for player in players}
    for player in players:
        action, amount, _ = choices[player]
        if action == 'fire':
            enemy = players[1] if player is players[0] else players[0]
            dealt[player] = player.shoot(amount, log, enemy.name, enemy.base)
        elif action == 'orbit':
            player.orbit(log)
        elif action == 'wait':
            log.add(player, 'waited')
        elif action == 'stagger':
            log.add(player, 'staggered')

    incoming = {players[0]: dealt[players[1]][0], players[1]: dealt[players[0]][0]}
    blocked = {player: 0 for player in players}
    for player in players:
        if choices[player][0] == 'guard':
            before = incoming[player]
            incoming[player] = player.block(before, log)
            blocked[player] = before - incoming[player]
    for player, enemy in pairs:
        if choices[player][0] == 'fire':
            dealt[player] = dealt[player][0], player.mend(blocked[enemy], log)
    for player in players:
        player.settle(incoming[player], dealt[player][1], log)
    for player in players:
        player.finish_round(choices[player][0], log)
    return log