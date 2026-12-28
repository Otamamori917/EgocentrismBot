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
EFFIGY_CHANCE: Final[float] = 0.8
BURN_CHANCE: Final[float] = 0.4
BURN_DAMAGE: Final[int] = 2
TOTEM_CHANCE: Final[float] = 0.2
EQUIPMENT_GAP: Final[int] = 2
SHIELD_RESIST: Final[float] = 0.3
SHIELD_RESIST_STEP: Final[float] = 0.05
SHIELD_RESIST_CAP: Final[float] = 0.8


def roll(chance, rerolls=0):
    return any(random.random() < chance for _ in range(1 + rerolls))


class Unit:
    def __init__(self, name, hp):
        self.name = name
        self.hp = hp
        self.cooldowns = {}
        self.cripple = 0
        self.burn = 0
        self.burn_rerolls = 0

    def take(self, damage):
        self.hp = max(0, self.hp - damage)
        return f'{damage} health'

    def shield_percent(self):
        return 0

    def end_round(self, used, recharge, log):
        for move in list(self.cooldowns):
            self.cooldowns[move] = max(0, self.cooldowns[move] - 1)
        if used:
            self.cooldowns[used] = recharge + (1 if self.cripple else 0)
        self.cripple = max(0, self.cripple - 1)
        if self.burn:
            self.burn -= 1
            if self.hp > 0 and roll(BURN_CHANCE, self.burn_rerolls):
                log.append(f'{self.name} burns, losing {self.take(BURN_DAMAGE)}.')


class Player(Unit):
    def __init__(self, name, counts=None, equipment=None):
        self.counts = counts or {}
        self.equipment = equipment
        self.tithe = self.count('tithe') > 0
        self.max_hp = BASE_HP
        super().__init__(name, self.max_hp)
        self.shield_max = BASE_HP + 2 * self.count('stone_pauldron') if self.tithe else 0
        self.shield = self.shield_max
        self.resist = min(SHIELD_RESIST_CAP, self.stacked('tithe', SHIELD_RESIST, SHIELD_RESIST_STEP))
        self.bombs = START_BOMBS
        self.max_bombs = MAX_BOMBS + self.count('transcendence')
        self.orbit_gain = ORBIT_GAIN + self.count('convergence')
        self.damage = 1 + self.count('ego')
        self.hit_chance = max(MIN_HIT_CHANCE, HIT_CHANCE - 0.05 * self.count('ego'))
        self.rerolls = self.count('purity')
        self.uses = 1 + self.count('light_pauldron')
        self.round = 1
        self.last_use = None
        self.totem_active = False

    def count(self, key):
        return self.counts.get(key, 0)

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
            return not self.tithe
        return True

    def has_move(self):
        return any(self.can(action) for action in ('fire', 'orbit', 'guard'))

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
        log.append(f'{self.name} used {items.label(key)}.')
        if key == 'effigyofgrief':
            for target in opponents:
                if roll(EFFIGY_CHANCE, self.rerolls):
                    target.cripple = EFFECT_ROUNDS
                    log.append(f'{target.name} is crippled.')
                else:
                    log.append(f'{target.name} resisted.')
        elif key == 'hellfire':
            for target in opponents:
                target.burn = EFFECT_ROUNDS
                target.burn_rerolls = self.rerolls
        elif key == 'totem':
            self.totem_active = True
            self.equipment = None
        return key

    def shoot(self, amount, log, target_name):
        amount = max(0, min(amount, self.throw_limit()))
        self.bombs -= amount
        hits = sum(roll(self.hit_chance, self.rerolls) for _ in range(amount))
        log.append(f'{self.name} threw {amount} 💣 at {target_name}, {hits} on target.')
        heal_chance = self.stacked('corpsebloom', 0.10, 0.02)
        heal = sum(roll(heal_chance, self.rerolls) for _ in range(hits)) if heal_chance else 0
        if heal:
            log.append(f'{self.name} healed {heal}.')
        return hits * self.damage, heal

    def orbit(self, log):
        gained = max(0, min(self.orbit_gain, self.max_bombs - self.bombs))
        self.bombs += gained
        log.append(f'{self.name} orbited and gained {gained} 💣.')

    def block(self, incoming, log):
        keep_chance = 0 if self.tithe else self.stacked('stone_pauldron', 0.40, 0.05)
        blocked = 0
        while blocked < incoming and self.bombs > 0:
            blocked += 1
            if not (keep_chance and roll(keep_chance, self.rerolls)):
                self.bombs -= 1
        log.append(f'{self.name} guarded and blocked {blocked}.')
        return incoming - blocked

    def shield_percent(self):
        return math.ceil(100 * self.shield / self.shield_max) if self.shield_max else 0

    def take(self, damage):
        if self.shield <= 0:
            return super().take(damage)
        before = self.shield_percent()
        damage *= 1 - self.resist * self.shield / self.shield_max
        absorbed = min(self.shield, damage)
        self.shield = round(self.shield - absorbed, 4)
        text = f'{before - self.shield_percent()}% forcefield'
        health = int(damage - absorbed + 0.5)
        if health:
            text += f' and {super().take(health)}'
        return text

    def settle(self, damage, heal, log):
        self.hp += heal
        if damage:
            shielded = self.shield > 0
            lost = self.take(damage)
            if shielded:
                log.append(f'{self.name} lost {lost}.')
        self.hp = min(self.max_hp, self.hp)

    def health_text(self):
        text = f'❤️ {self.hp}'
        if self.shield_max:
            text += f' + 🛡️ {self.shield_percent()}% forcefield'
        return text

    def finish_round(self, action, log):
        recharge = 1 if action == 'orbit' and self.count('convergence') else 0
        self.end_round(action if action in ('fire', 'orbit', 'guard') else None, recharge, log)
        self.round += 1


def resolve_duel(players, choices):
    log = []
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
            dealt[player] = player.shoot(amount, log, enemy.name)
        elif action == 'orbit':
            player.orbit(log)
        elif action == 'wait':
            log.append(f'{player.name} waited.')

    incoming = {players[0]: dealt[players[1]][0], players[1]: dealt[players[0]][0]}
    for player in players:
        if choices[player][0] == 'guard':
            incoming[player] = player.block(incoming[player], log)
    for player in players:
        player.settle(incoming[player], dealt[player][1], log)
    for player in players:
        player.finish_round(choices[player][0], log)
    return '\n'.join(log)