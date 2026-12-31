import random
from typing import Final

COMMON_WEIGHT: Final[int] = 5
RARE_WEIGHT: Final[int] = 1

ITEMS: Final[dict] = {
    'purity': ('Purity', 1586969328463515769, True),
    'convergence': ('Convergence', 1586969585972674560, False),
    'ego': ('Egocentrism', 1586839321476989039, True),
    'tithe': ('Tithe of Glass', 1586969733452931205, False),
    'transcendence': ('Transcendence', 1586969395090169926, False),
    'light_pauldron': ('Light Flux Pauldron', 1586969860443742311, False),
    'stone_pauldron': ('Stone Flux Pauldron', 1586969949799457021, False),
    'corpsebloom': ('Corpsebloom', 1586970066929459201, False),
    'crown': ('Brittle Crown', 1587061684197925015, True),
    'glass': ('Shaped Glass', 1587229567351914616, False),
    'pearl': ('Pearl', 1587650753579720704, True),
    'irradiant': ('Irradiant Pearl', 1587650828485926922, True),
    'gland': ("Queen's Gland", 1587922728818577478, True),
    'armor': ("Berserker's Armor", 1587927644664758436, True),
    'planula': ('Planula', 1587922958482145351, True),
    'disciple': ('Little Disciple', 1587922813266952202, True),
}

SPECIAL: Final[tuple] = ('pearl', 'irradiant', 'gland', 'armor', 'planula', 'disciple')

EQUIPMENT: Final[dict] = {
    'effigyofgrief': ('Effigy of Grief', 1586970158646431847, False),
    'hellfire': ('Hellfire Tincture', 1586970236215885915, False),
    'totem': ('Totem of Sacrifice', 1586970354847580263, False),
}

ALIASES: Final[dict] = {
    'egocentrism': 'ego', 'effigy': 'effigyofgrief', 'bloom': 'corpsebloom',
    'berserker': 'armor', 'queens_gland': 'gland', 'little_disciple': 'disciple', 'light': 'light_pauldron', 'stone': 'stone_pauldron', 'shaped': 'glass', 'shaped_glass': 'glass', 'brittle': 'crown',
}

ALL: Final[dict] = {**ITEMS, **EQUIPMENT}

LIMITS: Final[dict] = {'glass': 19}


def icon(key):
    emoji = ALL[key][1]
    return emoji if isinstance(emoji, str) else f'<:{key}:{emoji}>'


def label(key):
    return f'{icon(key)} {ALL[key][0]}'


def random_lunar(exclude=None, passive_only=False):
    pool = [key for key in (ITEMS if passive_only else ALL) if key != exclude and key not in SPECIAL]
    weights = [RARE_WEIGHT if ALL[key][2] else COMMON_WEIGHT for key in pool]
    return random.choices(pool, weights=weights)[0]
