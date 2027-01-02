import itertools
import random
from typing import Final

import economy
import items
from enemies import ENEMIES

COMMON_POWER: Final[int] = 2
RARE_POWER: Final[int] = 8
EQUIPMENT_POWER: Final[int] = 4
ITEM_POWER: Final[dict] = {'glass': 1}

TIERS: Final[dict] = {
    1: {'name': 'I', 'score': 0, 'reward': 1.0, 'penalty': 1.0},
    2: {'name': 'II', 'score': 16, 'reward': 2, 'penalty': 3},
    3: {'name': 'III', 'score': 36, 'reward': 3, 'penalty': 5},
    4: {'name': 'IV', 'score': 64, 'reward': 4, 'penalty': 8},
    5: {'name': 'IV+', 'score': 128, 'reward': 4, 'penalty': 12},
    6: {'name': 'IV++', 'score': 256, 'reward': 4, 'penalty': 18},
    7: {'name': 'V', 'score': 320, 'reward': 14, 'penalty': 27},
    8: {'name': 'V+', 'score': 390, 'reward': 14, 'penalty': 51},
    9: {'name': 'V++', 'score': 470, 'reward': 14, 'penalty': 72},
    10: {'name': 'VI', 'score': 560, 'reward': 54, 'penalty': 108},
    11: {'name': 'VI+', 'score': 660, 'reward': 54, 'penalty': 162},
    12: {'name': 'VI++', 'score': 780, 'reward': 54, 'penalty': 243},
    13: {'name': 'Dude', 'score': 920, 'reward': 183, 'penalty': 365},
    14: {'name': 'Stop', 'score': 1100, 'reward': 274, 'penalty': 548},
}

CAVE_DROP: Final[int] = 16

RANK_POINTS: Final[dict] = {1: 1, 2: 2, 3: 4}
SPEEDS: Final[tuple] = ((2, 1.5), (4, 1.0))
SLOW_SPEED: Final[float] = 0.5
STREAK_STEP: Final[float] = 0.1
STREAK_CAP: Final[float] = 2.0
CAVE_SHARE: Final[float] = 0.5
LOSS_SHARE: Final[float] = 0.2
LOSS_MIN: Final[int] = 5

STAT_BONUS: Final[tuple] = (
    (-16, {1: -0.05, 2: -0.10, 3: -0.20}),
    (0, {1: 0.00, 2: -0.05, 3: -0.15}),
    (16, {1: 0.05, 2: 0.00, 3: -0.05}),
    (36, {1: 0.10, 2: 0.05, 3: 0.00}),
    (64, {1: 0.20, 2: 0.15, 3: 0.10}),
    (128, {1: 0.40, 2: 0.35, 3: 0.30}),
    (256, {1: 0.70, 2: 0.65, 3: 0.60}),
    (320, {1: 3.50, 2: 3.45, 3: 3.40}),
    (390, {1: 8.00, 2: 7.95, 3: 7.90}),
    (470, {1: 14.00, 2: 13.95, 3: 13.90}),
    (560, {1: 20.50, 2: 20.45, 3: 20.40}),
    (660, {1: 26.30, 2: 26.25, 3: 26.20}),
    (780, {1: 29.50, 2: 29.45, 3: 29.40}),
    (920, {1: 32.50, 2: 32.45, 3: 32.40}),
    (1100, {1: 35.00, 2: 34.95, 3: 34.90}),
)

RANK_ODDS: Final[dict] = {
    1: {1: 90, 2: 8, 3: 2},
    2: {1: 65, 2: 30, 3: 5},
    3: {1: 40, 2: 35, 3: 25},
    4: {1: 25, 2: 35, 3: 40},
    5: {1: 15, 2: 35, 3: 50},
    6: {1: 10, 2: 30, 3: 60},
}
PURE_TIER: Final[int] = 7
RANK_ODDS.update({number: {1: 0, 2: 5, 3: 95} for number in (7, 8, 9)})
RANK_ODDS.update({number: {1: 0, 2: 0, 3: 100} for number in TIERS if number >= 10})

PURE_SIZES: Final[tuple] = ((35, 1), (45, 2), (20, 3))
PURE_LIMITS: Final[dict] = {'queen': 2, 'grovetender': 2}

MAX_ENEMIES: Final[int] = 6
MAX_QUEENS: Final[int] = 1
HIGH_QUEENS: Final[int] = 2
EDGE_TIER_SCORE: Final[int] = 256
SUMMONERS: Final[tuple] = ('queen', 'grovetender')
LUNAR: Final[tuple] = ('chimera_ball', 'chimera_golem', 'chimera_wisp')
RAGE_PER_HIT: Final[float] = 0.03

BEETLE_SUMMONS: Final[dict] = {
    'guard': {1: 0.01, 2: 0.03, 3: 0.06, 4: 0.08, 5: 0.08, 6: 0.08},
    'queen': {1: 0.0025, 2: 0.0075, 3: 0.015, 4: 0.02, 5: 0.02, 6: 0.02},
}
for chances in BEETLE_SUMMONS.values():
    chances.update({number: chances[6] for number in TIERS if number > 6})

ENCOUNTERS: Final[dict] = {
    1: ((45, ('lemurian',)), (30, ('lemurian', 'lemurian')), (20, ('beetle',)),
        (10, ('child',)), (10, ('child', 'child')),
        (10, ('lesser',)), (8, ('lesser', 'lesser')), (5, ('lesser', 'lesser', 'lesser'))),
    2: ((30, ('lemurian',)), (45, ('lemurian', 'lemurian')), (15, ('beetle',)), (10, ('beetle', 'beetle')),
        (15, ('guard',)), (10, ('guard', 'beetle')),
        (10, ('child', 'child')), (15, ('parent',)), (15, ('parent', 'child')),
        (10, ('lesser', 'lesser')), (10, ('greater',)), (10, ('greater', 'lesser')), (12, ('chimera_ball',))),
    3: ((25, ('lemurian', 'lemurian')), (25, ('lemurian', 'lemurian', 'lemurian')), (20, ('beetle', 'beetle')),
        (15, ('elder',)), (10, ('elder', 'beetle')), (5, ('lemurian', 'lemurian', 'beetle')),
        (10, ('guard', 'beetle', 'beetle')), (10, ('guard', 'guard')), (15, ('queen',)),
        (10, ('child', 'child')), (15, ('parent', 'child')), (20, ('parent', 'parent')), (8, ('grandparent',)),
        (7, ('grandparent', 'child')),
        (10, ('lesser', 'lesser', 'lesser')), (15, ('greater', 'lesser', 'lesser')), (8, ('greater',)),
        (8, ('grovetender',)),
        (10, ('chimera_ball', 'chimera_ball')), (8, ('chimera_golem',)), (8, ('chimera_wisp',))),
    4: ((25, ('lemurian', 'lemurian', 'lemurian')), (20, ('beetle', 'beetle', 'beetle')), (10, ('elder',)),
        (15, ('elder', 'lemurian')), (15, ('elder', 'beetle', 'beetle')), (15, ('lemurian', 'lemurian', 'beetle')),
        (15, ('guard', 'guard', 'beetle')), (20, ('queen',)),
        (10, ('child', 'child', 'child')), (15, ('parent', 'parent')), (15, ('grandparent', 'parent')),
        (10, ('grandparent', 'child', 'child')),
        (8, ('lesser', 'lesser', 'lesser')), (12, ('greater', 'lesser', 'lesser')), (8, ('greater', 'greater')),
        (10, ('grovetender',)),
        (8, ('chimera_ball', 'chimera_ball')), (8, ('chimera_golem',)), (8, ('chimera_wisp',)),
        (6, ('chimera_golem', 'chimera_ball')), (6, ('chimera_wisp', 'chimera_ball'))),
}


def power_of(key):
    if key in ITEM_POWER:
        return ITEM_POWER[key]
    if key in items.EQUIPMENT:
        return EQUIPMENT_POWER
    return RARE_POWER if items.ITEMS[key][2] else COMMON_POWER


def score(user_id):
    total = sum(amount * power_of(key)
                for key, amount in economy.get_items(user_id).items() if key in items.ITEMS)
    equipment = economy.get_equipment(user_id)
    return total + (power_of(equipment) if equipment else 0) + economy.get_record(user_id)[0]


def win_gain(points, count, rounds, streak, cave=False):
    speed = next((bonus for per_enemy, bonus in SPEEDS if rounds <= per_enemy * count), SLOW_SPEED)
    gain = points * speed * min(STREAK_CAP, 1 + STREAK_STEP * streak) * (CAVE_SHARE if cave else 1)
    return max(1, scale(gain, 1))


def loss_of(bonus):
    return min(bonus, max(LOSS_MIN, scale(bonus, LOSS_SHARE)))


def tier(power):
    return max(number for number, data in TIERS.items() if power >= data['score'])


def stat_scale(rank, power):
    low_score, low = STAT_BONUS[0]
    for high_score, high in STAT_BONUS[1:]:
        if power < high_score:
            progress = max(0, power - low_score) / (high_score - low_score)
            return 1 + low.get(rank, 0) + (high.get(rank, 0) - low.get(rank, 0)) * progress
        low_score, low = high_score, high
    return 1 + low.get(rank, 0)


def damage_scale(rank, power):
    return 1 + max(0, stat_scale(rank, power) - 1) / 4


def edge_scale(rank, power):
    return min(stat_scale(rank, power), stat_scale(rank, EDGE_TIER_SCORE))


def queen_limit(current):
    return HIGH_QUEENS if current >= PURE_TIER else MAX_QUEENS


def pure_groups(pool):
    kinds = [kind for kind in pool if ENEMIES[kind]['rank'] == 3]
    odds = {}
    for share, size in PURE_SIZES:
        groups = [group for group in itertools.combinations_with_replacement(kinds, size)
                  if all(group.count(kind) <= PURE_LIMITS.get(kind, size) for kind in group)]
        for group in groups:
            odds[group] = share / len(groups)
    total = sum(odds.values())
    return {group: share / total for group, share in odds.items()}


def pure_group(pool):
    odds = pure_groups(pool)
    return random.choices(list(odds), weights=list(odds.values()))[0]


def cave_power(power):
    return power - max(CAVE_DROP, power / 2)


def rank_of(group):
    return max(ENEMIES[kind]['rank'] for kind in group)


def roll_rank(current):
    ranks = list(RANK_ODDS[current])
    return random.choices(ranks, weights=[RANK_ODDS[current][number] for number in ranks])[0]


def encounter(current, family=None):
    pool = family or tuple(ENEMIES)
    rank = roll_rank(current)
    rank = max(ENEMIES[kind]['rank'] for kind in pool if ENEMIES[kind]['rank'] <= rank)
    if current >= PURE_TIER and rank == 3:
        return pure_group(pool)
    table = [entry for entry in ENCOUNTERS[min(current, max(ENCOUNTERS))]
             if rank_of(entry[1]) == rank and set(entry[1]) <= set(pool)]
    if not table:
        return (random.choice([kind for kind in pool if ENEMIES[kind]['rank'] == rank]),)
    return random.choices([entry[1] for entry in table], weights=[entry[0] for entry in table])[0]


def defenders(current):
    rank = max(ENEMIES['chimera_ball']['rank'], roll_rank(current))
    if current >= PURE_TIER and rank == 3:
        return pure_group(LUNAR)
    kind = random.choice([name for name in LUNAR if ENEMIES[name]['rank'] == rank])
    usual = min(current, 3)
    if current <= 2 or rank > usual:
        return (kind,)
    others = [name for name in LUNAR if ENEMIES[name]['rank'] <= usual]
    weights = [RANK_ODDS[current][ENEMIES[name]['rank']] for name in others]
    return (kind, *random.choices(others, weights=weights, k=random.randint(0, 2)))


def scale(amount, multiplier):
    return int(amount * multiplier + 0.5)
