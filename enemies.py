from typing import Final
import economy

ENEMIES: Final[dict] = {
    'lemurian': {
        'name': 'Lemurian', 'emoji': economy.LEMURIAN,
        'rank': 1, 'hp': 8, 'win': 2, 'loss': 1,
        'moves': {
            'bite': {'damage': 4, 'shots': 1, 'chance': 0.10, 'recharge': 0},
            'fireball': {'damage': 1, 'shots': 1, 'chance': 0.60, 'recharge': 1},
            'approach': {'bonus': 0.10},
            'guard': {'block': 3},
        },
    },
    'elder': {
        'name': 'Elder Lemurian', 'emoji': economy.ELDER_LEMURIAN,
        'rank': 3, 'hp': 30, 'win': 8, 'loss': 2,
        'passive': 'Rage - each bomb that hits raises its hit chance and damage by 3% of their value '
                   'until the battle ends (grows with your empact tier)',
        'moves': {
            'breath': {'damage': 8, 'shots': 1, 'chance': 0.15, 'recharge': 3},
            'fireballs': {'damage': 1, 'shots': 5, 'chance': 0.35, 'recharge': 2},
            'approach': {'bonus': 0.15},
        },
    },
    'beetle': {
        'name': 'Beetle', 'emoji': economy.BEETLE,
        'rank': 1, 'hp': 8, 'win': 1, 'loss': 0,
        'moves': {
            'ram': {'damage': 2.2, 'shots': 1, 'chance': 0.25, 'recharge': 1},
            'call': {'chance': 0.18, 'max_beetles': 3,
                     'text': '18% chance to bring another Beetle type ally (up to 3 at once),'
                             'scales by empact tier'},
            'guard': {'block': 6},
        },
    },
    'guard': {
        'name': 'Beetle Guard', 'emoji': economy.BEETLE_GUARD,
        'rank': 2, 'hp': 18, 'win': 4, 'loss': 1, 'armor': 0.5,
        'passive': 'Armored - takes 0.5 less damage from each volley',
        'moves': {
            'rapid approach': {'rapid': 0.30, 'attacks': 2, 'recharge': 2,
                               'text': 'its next 2 attacks get +30% to hit (does not stack), recharges for 2 rounds'},
            'slam': {'damage': 4, 'shots': 1, 'chance': 0.20, 'recharge': 2},
            'strike': {'damage': 0.8, 'shots': 6, 'chance': 0.15, 'recharge': 1},
            'defend': {'block': 2, 'cover': 8, 'recharge': 5,
                       'text': 'blocks 2 damage, or takes a hit aimed at an ally and blocks 8, '
                               'recharges for 5 rounds'},
        },
    },
    'queen': {
        'name': 'Beetle Queen', 'emoji': economy.BEETLE_QUEEN,
        'rank': 3, 'hp': 20, 'win': 10, 'loss': 2,
        'passive': 'Monarch - each living Beetle or Guard cuts 1 round off every skill except "Call"',
        'moves': {
            'call': {'summon': {'guard': 2, 'beetle': 2}, 'wait': 6, 'recharge': 18,
                     'text': 'summons 0-2 Guards and 0-2 Beetles, recharges for 18 rounds, '
                             'not usable for her first 6 rounds'},
            'vomit': {'balls': (1, 6), 'chance': 0.30, 'recharge': 8,
                      'text': '1-6 acid balls, 30% to hit each. Each hit deals 1 damage over its own round. '
                              'Guarding stops them, one bomb each. Recharges for 8 rounds'},
            'hardened shell': {'shell': True, 'recharge': 6,
                               'text': 'blocks everything that round, then she is staggered. Not usable while a '
                                       'Guard defends. Recharges for 6 rounds'},
            'minion': {'chance': 0.40, 'life': 3, 'recharge': 9, 'minion': True,
                       'text': '40% chance to cripple you with a flying beetle for 3 rounds. Kill it (1 HP) to '
                               'end it early. Recharges for 9 rounds'},
        },
    },
    'child': {
        'name': 'Child', 'emoji': economy.CHILD,
        'rank': 1, 'hp': 4, 'win': 1, 'loss': 0,
        'passive': 'Brat - is a brat. That is all.',
        'moves': {
            'teleport': {'teleport': True, 'prefer': 0.5,
                         'text': 'teleports away and takes no damage that round. Picked half the time when Emit '
                                 'is ready'},
            'emit': {'orb': True, 'turns': 3, 'chance': 0.20, 'damage': 3, 'recharge': 4,
                     'text': 'fires a slow orb. For the next 3 rounds it has a 20% chance to hit for 3 damage, '
                             'and is gone once it hits. Guarding can block it. Recharges for 4 rounds'},
        },
    },
    'parent': {
        'name': 'Parent', 'emoji': economy.PARENT,
        'rank': 2, 'hp': 10, 'win': 4, 'loss': 1, 'brute': 0.20,
        'passive': 'Brute Force - if you guard and its hit lands, 20% chance it staggers you (grows with your '
                   'empact)',
        'moves': {
            'warp': {'warp': True, 'recharge': 3,
                     'text': 'teleports behind you, taking no damage that round. Its next hit cannot miss. '
                             'Recharges for 3 rounds'},
            'slam': {'damage': 4.5, 'shots': 1, 'chance': 0.15, 'recharge': 0},
        },
    },
    'grandparent': {
        'name': 'Grandparent', 'emoji': economy.GRANDPARENT,
        'rank': 3, 'hp': 24, 'win': 10, 'loss': 2,
        'moves': {
            'emit': {'well': True, 'turns': 3, 'chance': 0.30, 'bonus': 0.10, 'lasts': 4, 'recharge': 5,
                     'text': 'throws a gravity ball. For the next 3 rounds it has a 30% chance to slow you once. '
                             'Each slow gives every enemy +10% to hit you, and all slows drop 4 rounds after the '
                             'first. Recharges for 5 rounds'},
            'toss': {'damage': 4, 'shots': 1, 'chance': 0.20, 'recharge': 1},
            'SUN': {'sun': True, 'below': 0.30, 'rounds': 8, 'chance': 0.10, 'damage': 4, 'stagger': 6,
                    'recharge': 16,
                    'text': 'only below 30% health. You burn for 8 rounds (10% chance of 4 damage each round) and '
                            'it is staggered for 6 rounds. Recharges for 16 rounds'},
        },
    },
    'lesser': {
        'name': 'Lesser Wisp', 'emoji': economy.LESSER,
        'rank': 1, 'hp': 2, 'win': 1, 'loss': 0, 'flight': 0.20,
        'passive': 'Flight - your hits and equipment effects are 20% less likely to land on it',
        'moves': {
            'blast': {'damage': 2, 'shots': 3, 'chance': 0.40, 'recharge': 2},
            'lesser': {'boost': 0.50, 'lasts': 2, 'recharge': 4,
                       'text': 'raises Flight to 50% for the next 2 rounds (does not stack). Recharges for 4 rounds'},
        },
    },
    'greater': {
        'name': 'Greater Wisp', 'emoji': economy.GREATER,
        'rank': 2, 'hp': 8, 'win': 4, 'loss': 1, 'flight': 0.25,
        'passive': 'Flight - your hits and equipment effects are 25% less likely to land on it',
        'moves': {
            'blast': {'damage': 4, 'shots': 2, 'chance': 0.40, 'recharge': 5},
            'greater': {'charge': 0.04,
                        'text': 'charges its next attack to deal 4% more damage (stacks until it attacks)'},
        },
    },
    'grovetender': {
        'name': 'Grovetender', 'emoji': economy.GROVETENDER,
        'rank': 3, 'hp': 12, 'win': 10, 'loss': 2, 'mother_damage': 0.10, 'mother_flight': 0.10,
        'passive': 'Soul Mother - Wisps deal 10% more damage and get +10% Flight\n'
                   'Beloved - when a Wisp uses Lesser or Greater, it gains the same boost',
        'moves': {
            'call of souls': {'summon': {'greater': 1, 'lesser': 5}, 'wait': 3, 'recharge': 16,
                              'text': 'summons 0-1 Greater and 0-5 Lesser Wisps, recharges for 16 rounds, '
                                      'not usable for its first 3 rounds'},
            'scorched chains': {'chains': 14, 'chance': 0.06, 'damage': 1, 'slow': 0.05, 'lasts': 3,
                                'recharge': 6,
                                'text': '14 chains, 6% to hit each. Each deals 1 damage and slows you, giving '
                                        'enemies +5% to hit. Chain slows drop 3 rounds after the first. Guarding '
                                        'blocks the damage, not the slow. Recharges for 6 rounds'},
            'disciple swarm': {'swarm': 8, 'chance': 0.40, 'damage': 1, 'linger': 0.10, 'recharge': 8,
                               'text': '8 minor wisps, 40% to hit for 1 damage each. Each that hits lingers a '
                                       'round with a 10% chance to hit again. Guarding can block them. Recharges '
                                       'for 8 rounds'},
        },
    },
}


def describe_move(name, move):
    title = f'**{name if name.isupper() else name.title()}** - '
    if 'text' in move:
        return title + move['text']
    if 'damage' in move:
        shots = f"{move['shots']} shots of " if move['shots'] > 1 else ''
        each = ' each' if move['shots'] > 1 else ''
        recharge = move.get('recharge', 0)
        wait = f", recharges for {recharge} round{'s' if recharge > 1 else ''}" if recharge else ''
        return f"{title}{shots}{move['damage']} damage, {move['chance']:.0%} to hit{each}{wait}"
    if 'bonus' in move:
        return f"{title}its next attack gets +{move['bonus']:.0%} to hit (stacks)"
    if 'block' in move:
        return f"{title}blocks up to {move['block']} damage. If you deal more, it is staggered for 1 round"
    return f"{title}{move['chance']:.0%} chance to bring another one (up to {move['max_beetles']} at once)"


def describe(key):
    enemy = ENEMIES[key]
    moves = '\n'.join(describe_move(name, move) for name, move in enemy['moves'].items())
    passive = f"*{enemy['passive']}*\n" if 'passive' in enemy else ''
    return (f"Rank {enemy['rank']} - (stats and rewards/penalties scale with empact).\n"
            f"❤️ {enemy['hp']}\n"
            f"Win: {enemy['win']} {economy.COIN} each  |  Lose: {enemy['loss']} {economy.COIN}\n\n{passive}{moves}")