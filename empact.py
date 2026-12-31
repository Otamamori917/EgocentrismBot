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
    2: {'name': 'II', 'score': 16, 'reward': 1.25, 'penalty': 1.5},
    3: {'name': 'III', 'score': 36, 'reward': 1.5, 'penalty': 2},
    4: {'name': 'IV', 'score': 64, 'reward': 2.0, 'penalty': 3},
    5: {'name': 'IV+', 'score': 128, 'reward': 2.5, 'penalty': 5},
    6: {'name': 'IV++', 'score': 256, 'reward': 3.0, 'penalty': 8},
    7: {'name': 'IV+++', 'score': 512, 'reward': 3.5, 'penalty': 12},
    8: {'name': 'IV++++', 'score': 1024, 'reward': 4.0, 'penalty': 18},
    9: {'name': 'IV+++++', 'score': 2048, 'reward': 4.5, 'penalty': 27},
    10: {'name': 'Dude', 'score': 4096, 'reward': 5.0, 'penalty': 41},
    11: {'name': 'Stop', 'score': 8192, 'reward': 5.5, 'penalty': 62},
}

CAVE_DROP: Final[int] = 16

STAT_BONUS: Final[tuple] = (
    (-16, {1: -0.05, 2: -0.10, 3: -0.20}),
    (0, {1: 0.00, 2: -0.05, 3: -0.15}),
    (16, {1: 0.05, 2: 0.00, 3: -0.05}),
    (36, {1: 0.10, 2: 0.05, 3: 0.00}),
    (64, {1: 0.20, 2: 0.15, 3: 0.10}),
    (128, {1: 0.40, 2: 0.35, 3: 0.30}),
    (256, {1: 0.70, 2: 0.65, 3: 0.60}),
    (512, {1: 1.20, 2: 1.15, 3: 1.10}),
    (1024, {1: 2.00, 2: 1.95, 3: 1.90}),
    (2048, {1: 3.30, 2: 3.25, 3: 3.20}),
    (4096, {1: 5.40, 2: 5.35, 3: 5.30}),
    (8192, {1: 9.00, 2: 8.95, 3: 8.90}),
)

RANK_ODDS: Final[dict] = {
    1: {1: 90, 2: 8, 3: 2},
    2: {1: 65, 2: 30, 3: 5},
    3: {1: 40, 2: 35, 3: 25},
    4: {1: 25, 2: 35, 3: 40},
    5: {1: 15, 2: 35, 3: 50},
    6: {1: 10, 2: 30, 3: 60},
}
RANK_ODDS.update({number: RANK_ODDS[6] for number in TIERS if number > 6})

MAX_ENEMIES: Final[int] = 6
MAX_QUEENS: Final[int] = 1
SUMMONERS: Final[tuple] = ('queen', 'grovetender')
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
        (10, ('lesser', 'lesser')), (10, ('greater',)), (10, ('greater', 'lesser'))),
    3: ((25, ('lemurian', 'lemurian')), (25, ('lemurian', 'lemurian', 'lemurian')), (20, ('beetle', 'beetle')),
        (15, ('elder',)), (10, ('elder', 'beetle')), (5, ('lemurian', 'lemurian', 'beetle')),
        (10, ('guard', 'beetle', 'beetle')), (10, ('guard', 'guard')), (15, ('queen',)),
        (10, ('child', 'child')), (15, ('parent', 'child')), (20, ('parent', 'parent')), (8, ('grandparent',)),
        (7, ('grandparent', 'child')),
        (10, ('lesser', 'lesser', 'lesser')), (15, ('greater', 'lesser', 'lesser')), (8, ('greater',)),
        (8, ('grovetender',))),
    4: ((25, ('lemurian', 'lemurian', 'lemurian')), (20, ('beetle', 'beetle', 'beetle')), (10, ('elder',)),
        (15, ('elder', 'lemurian')), (15, ('elder', 'beetle', 'beetle')), (15, ('lemurian', 'lemurian', 'beetle')),
        (15, ('guard', 'guard', 'beetle')), (20, ('queen',)),
        (10, ('child', 'child', 'child')), (15, ('parent', 'parent')), (15, ('grandparent', 'parent')),
        (10, ('grandparent', 'child', 'child')),
        (8, ('lesser', 'lesser', 'lesser')), (12, ('greater', 'lesser', 'lesser')), (8, ('greater', 'greater')),
        (10, ('grovetender',))),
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
    return total + (power_of(equipment) if equipment else 0)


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
    table = [entry for entry in ENCOUNTERS[min(current, max(ENCOUNTERS))]
             if rank_of(entry[1]) == rank and set(entry[1]) <= set(pool)]
    if not table:
        return (random.choice([kind for kind in pool if ENEMIES[kind]['rank'] == rank]),)
    return random.choices([entry[1] for entry in table], weights=[entry[0] for entry in table])[0]


def defenders(current):
    rank = roll_rank(current)
    kind = random.choice([name for name, stats in ENEMIES.items() if stats['rank'] == rank])
    usual = min(current, 3)
    if kind in SUMMONERS or ENEMIES[kind]['rank'] > usual:
        return (kind,)
    others = [name for name, stats in ENEMIES.items() if stats['rank'] <= usual and name not in SUMMONERS]
    weights = [RANK_ODDS[current][ENEMIES[name]['rank']] for name in others]
    return (kind, *random.choices(others, weights=weights, k=random.randint(0, 2)))


def scale(amount, multiplier):
    return int(amount * multiplier + 0.5)