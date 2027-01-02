from typing import Final
import economy

ENEMIES: Final[dict] = {
    'lemurian': {
        'name': 'Lemurian', 'secondary': 'fireball', 'damage': 1, 'emoji': economy.LEMURIAN,
        'rank': 1, 'hp': 8, 'win': 2, 'loss': 1,
        'moves': {
            'bite': {'power': 4.0, 'shots': 1, 'chance': 0.10, 'recharge': 0},
            'fireball': {'power': 1.0, 'shots': 1, 'chance': 0.60, 'recharge': 1},
            'approach': {'bonus': 0.10},
            'guard': {'block': 3},
        },
    },
    'elder': {
        'name': 'Elder Lemurian', 'secondary': 'fireballs', 'damage': 1, 'emoji': economy.ELDER_LEMURIAN,
        'rank': 3, 'hp': 30, 'win': 8, 'loss': 2,
        'passive': 'Rage - each bomb that hits raises its hit chance and damage by 3% of their value '
                   'until the battle ends (grows with your empact tier)',
        'moves': {
            'breath': {'power': 8.0, 'shots': 1, 'chance': 0.15, 'recharge': 3},
            'fireballs': {'spread': True, 'power': 1.0, 'shots': 5, 'chance': 0.35, 'recharge': 2},
            'approach': {'bonus': 0.15},
        },
    },
    'beetle': {
        'name': 'Beetle', 'secondary': 'call', 'damage': 2.5, 'emoji': economy.BEETLE,
        'rank': 1, 'hp': 8, 'win': 1, 'loss': 0,
        'moves': {
            'ram': {'power': 1.0, 'shots': 1, 'chance': 0.25, 'recharge': 1},
            'call': {'chance': 0.18, 'max_beetles': 3,
                     'text': '18% chance to bring another Beetle type ally (up to 3 at once),'
                             'scales by empact tier'},
            'guard': {'block': 6},
        },
    },
    'guard': {
        'name': 'Beetle Guard', 'secondary': 'strike', 'damage': 4, 'emoji': economy.BEETLE_GUARD,
        'rank': 2, 'hp': 18, 'win': 4, 'loss': 1, 'armor': 0.5,
        'passive': 'Armored - takes 0.5 less damage from each volley',
        'moves': {
            'rapid approach': {'rapid': 0.30, 'attacks': 2, 'recharge': 2,
                               'text': 'its next 2 attacks get +30% to hit (does not stack), recharges for 2 rounds'},
            'slam': {'splash': 'large', 'power': 1.0, 'shots': 1, 'chance': 0.20, 'recharge': 2},
            'strike': {'spread': True, 'power': 0.2, 'shots': 6, 'chance': 0.15, 'recharge': 1},
            'defend': {'block': 2, 'cover': 8, 'recharge': 5,
                       'text': 'blocks 2 damage, or takes a hit aimed at an ally and blocks 8, '
                               'recharges for 5 rounds'},
        },
    },
    'queen': {
        'name': 'Beetle Queen', 'secondary': 'vomit', 'damage': 1, 'emoji': economy.BEETLE_QUEEN,
        'rank': 3, 'hp': 20, 'win': 10, 'loss': 2,
        'passive': 'Monarch - each living Beetle or Guard cuts 1 round off every skill except "Call"',
        'moves': {
            'call': {'summon': {'guard': 2, 'beetle': 2}, 'wait': 6, 'recharge': 18,
                     'text': 'summons 0-2 Guards and 0-2 Beetles, recharges for 18 rounds, '
                             'not usable for her first 6 rounds'},
            'vomit': {'splash': 'medium', 'balls': (1, 6), 'power': 1.0, 'chance': 0.30, 'recharge': 8,
                      'text': '1-6 acid balls, 30% to hit each. Each hit deals 100% damage over its own round. '
                              'can be blocked Recharges for 8 rounds'},
            'hardened shell': {'shell': True, 'recharge': 6,
                               'text': 'blocks everything that round, then she is staggered.'
                                       'Recharges for 6 rounds'},
            'minion': {'chance': 0.40, 'life': 3, 'recharge': 9, 'minion': True,
                       'text': '40% chance to cripple you with a flying beetle for 3 rounds. Kill it (1 HP) to '
                               'end it early. Recharges for 9 rounds'},
        },
    },
    'child': {
        'name': 'Child', 'secondary': 'emit', 'damage': 3, 'emoji': economy.CHILD,
        'rank': 1, 'hp': 4, 'win': 1, 'loss': 0,
        'passive': 'Brat - is a brat. That is all.',
        'moves': {
            'teleport': {'teleport': True, 'prefer': 0.5,
                         'text': 'teleports away and takes no damage that round.'},
            'emit': {'orb': True, 'splash': 'small', 'turns': 3, 'chance': 0.20, 'power': 1.0, 'recharge': 4,
                     'text': 'fires a slow orb. For the next 3 rounds it has a 20% chance to hit for 100% damage, '
                             'can be blocked it. Recharges for 4 rounds'},
        },
    },
    'parent': {
        'name': 'Parent', 'secondary': 'slam', 'damage': 4.5, 'emoji': economy.PARENT,
        'rank': 2, 'hp': 10, 'win': 4, 'loss': 1, 'brute': 0.20,
        'passive': 'Brute Force - if you guard and its hit lands, 20% chance it staggers you (grows with your '
                   'empact)',
        'moves': {
            'warp': {'warp': True, 'recharge': 3,
                     'text': 'teleports behind you, taking no damage that round. Its next hit has 100% chance to hit. '
                             'Recharges for 3 rounds'},
            'slam': {'splash': 'large', 'power': 1.0, 'shots': 1, 'chance': 0.15, 'recharge': 0},
        },
    },
    'grandparent': {
        'name': 'Grandparent', 'secondary': 'toss', 'damage': 4, 'emoji': economy.GRANDPARENT,
        'rank': 3, 'hp': 24, 'win': 10, 'loss': 2,
        'moves': {
            'emit': {'well': True, 'turns': 3, 'chance': 0.30, 'bonus': 0.10, 'lasts': 4, 'recharge': 5,
                     'text': 'throws a gravity ball. For the next 3 rounds it has a 30% chance to slow you once. '
                             'Each slow gives every enemy +10% to hit you, and all slows drop 4 rounds after the '
                             'first. Recharges for 5 rounds'},
            'toss': {'splash': 'medium', 'power': 1.0, 'shots': 1, 'chance': 0.20, 'recharge': 1},
            'SUN': {'sun': True, 'below': 0.30, 'rounds': 8, 'chance': 0.10, 'power': 1.0, 'stagger': 6,
                    'recharge': 16,
                    'text': 'only below 30% health. For 8 rounds you gain a burn stack each round, and each stack has a '
                            '10% chance of 100% damage. Grandparent is staggered for 6 rounds. Recharges for 16 rounds'},
        },
    },
    'lesser': {
        'name': 'Lesser Wisp', 'secondary': 'blast', 'damage': 2, 'emoji': economy.LESSER,
        'rank': 1, 'hp': 2, 'win': 1, 'loss': 0, 'flight': 0.20,
        'passive': 'Flight - your hits and equipment effects are 20% less likely to land on it',
        'moves': {
            'blast': {'power': 1.0, 'shots': 3, 'chance': 0.40, 'recharge': 2},
            'lesser': {'boost': 0.50, 'lasts': 2, 'recharge': 4,
                       'text': 'raises Flight to 50% for the next 2 rounds (does not stack). Recharges for 4 rounds'},
        },
    },
    'greater': {
        'name': 'Greater Wisp', 'secondary': 'greater', 'damage': 4, 'emoji': economy.GREATER,
        'rank': 2, 'hp': 8, 'win': 4, 'loss': 1, 'flight': 0.25,
        'passive': 'Flight - your hits and equipment effects are 25% less likely to land on it',
        'moves': {
            'blast': {'splash': 'large', 'power': 1.0, 'shots': 2, 'chance': 0.40, 'recharge': 5},
            'greater': {'charge': 0.04,
                        'text': 'charges its next attack to deal 4% more damage (stacks until it attacks)'},
        },
    },
    'grovetender': {
        'name': 'Grovetender', 'secondary': 'disciple swarm', 'damage': 1, 'emoji': economy.GROVETENDER,
        'rank': 3, 'hp': 12, 'win': 10, 'loss': 2, 'mother_damage': 0.10, 'mother_flight': 0.10,
        'passive': 'Soul Mother - Wisps deal 10% more damage and get +10% Flight\n'
                   'Beloved - when a Wisp uses Lesser or Greater, it gains the same boost',
        'moves': {
            'call of souls': {'summon': {'greater': 1, 'lesser': 5}, 'wait': 3, 'recharge': 16,
                              'text': 'summons 0-1 Greater and 0-5 Lesser Wisps, recharges for 16 rounds, '
                                      'not usable for its first 3 rounds'},
            'scorched chains': {'spread': True, 'chains': 14, 'chance': 0.06, 'power': 1.0, 'slow': 0.05, 'lasts': 3,
                                'recharge': 6,
                                'text': '14 chains, 6% to hit each. Each deals 100% damage and slows you, giving '
                                        'enemies +5% to hit. Chain slows drop 3 rounds after the first. Guarding '
                                        'blocks the damage, not the slow. Recharges for 6 rounds'},
            'disciple swarm': {'spread': True, 'swarm': 8, 'chance': 0.40, 'power': 1.0, 'linger': 0.10, 'recharge': 8,
                               'text': '8 minor wisps, 40% to hit for 100% damage each. Each that hits lingers a '
                                       'round with a 10% chance to hit again. Guarding can block them. Recharges '
                                       'for 8 rounds'},
        },
    },
    'chimera_ball': {
        'name': 'Chimera Ball', 'secondary': 'multishot', 'damage': 2, 'emoji': economy.CHIMERA_BALL,
        'rank': 2, 'hp': 12, 'win': 4, 'loss': 1,
        'blaze': {'rounds': 4, 'chance': 0.20, 'power': 2.5},
        'passive': 'Design - Lunar allies focus the same target\n'
                   'Lunar Blaze - when it dies every enemy is set ablaze for 4 rounds. Each '
                   'round the blaze has a 20% chance to deal 250% damage, and slows raise that chance',
        'moves': {
            'multishot': {'shots': 3, 'power': 1.0, 'chance': 0.30, 'slow': 0.06, 'lasts': 6, 'recharge': 0,
                          'text': '3 energy balls in a row, 30% to hit for 100% damage each. Each hit slows you, '
                                  'giving enemies +6% to hit, even through a guard. Slows drop 6 rounds after the '
                                  'first. No recharge'},
        },
    },
    'chimera_golem': {
        'name': 'Chimera Golem', 'secondary': 'twin cannon', 'damage': 3, 'emoji': economy.CHIMERA_GOLEM,
        'rank': 3, 'hp': 24, 'win': 10, 'loss': 2, 'kin': True,
        'war': {'bonus': 0.40, 'quiet': 2, 'stacks': False},
        'passive': 'Design - Lunar allies focus the same target\n'
                   'Stone Kin - cannot be staggered or have its recharges increased\n'
                   'Speed is War - starts with +40% to hit on its next attack, and gains it again after 2 rounds '
                   'without attacking or being hit (does not stack)',
        'moves': {
            'twin cannon': {'shots': 4, 'power': 1.0, 'chance': 0.40, 'recharge': 2, 'splash': 'medium'},
            'lunar shell': {'cap': 0.10, 'rounds': 3, 'recharge': 5,
                            'text': 'for 3 rounds damage cannot exceed 10% of its max health each round. Recharges for '
                                    '5 rounds after it ends'},
        },
    },
    'chimera_wisp': {
        'name': 'Chimera Wisp', 'secondary': 'rapid fire', 'damage': 1, 'emoji': economy.CHIMERA_WISP,
        'rank': 3, 'hp': 14, 'win': 10, 'loss': 2, 'flight': 0.60, 'flight_hurt': 0.30,
        'war': {'bonus': 0.10, 'quiet': 1, 'stacks': True},
        'passive': 'Design - Lunar allies focus the same target\n'
                   'Flight - your hits and equipment effects are 60% less likely to land on it. Drops to 30% after '
                   'it takes damage and returns after a round without taking damage\n'
                   'Speed is War - starts with +10% to hit on its next attack, and gains 10% more after each round '
                   'without attacking or being hit (stacks)',
        'moves': {
            'rapid fire': {'barrage': True, 'thorns': 8, 'rounds': 3, 'chance': 0.10, 'power': 1.0, 'recharge': 8,
                           'spread': True,
                           'text': '8 lunar thorns a round for 3 rounds, 10% to hit for 100% damage each. No other '
                                   'skill can be used meanwhile. Recharges for 8 rounds'},
            'tracking bomb': {'bomb': True, 'turns': 4, 'chance': 0.50, 'power': 10.0, 'recharge': 8,
                              'splash': 'large',
                              'text': 'charges for a round, then fires a bomb with 4 health. for 4 rounds It has a 50% chance to'
                                      'hit each round, for 1000% damage. '
                                      'Kill it to stop it. Recharges for '
                                      '8 rounds'},
        },
    },
}


SPLASH: Final[dict] = {'small': 0.2, 'medium': 0.4, 'large': 0.6}


def describe_move(name, move):
    note = f" *({move['splash']} splash)*" if 'splash' in move else ''
    note += ' *(spreads across enemies)*' if move.get('spread') else ''
    return move_text(name, move) + note


def move_text(name, move):
    title = f'**{name if name.isupper() else name.title()}** - '
    if 'text' in move:
        return title + move['text']
    if 'power' in move:
        shots = f"{move['shots']} shots of " if move['shots'] > 1 else ''
        each = ' each' if move['shots'] > 1 else ''
        recharge = move.get('recharge', 0)
        wait = f", recharges for {recharge} round{'s' if recharge > 1 else ''}" if recharge else ''
        return f"{title}{shots}{move['power']:.0%} damage, {move['chance']:.0%} to hit{each}{wait}"
    if 'bonus' in move:
        return f"{title}its next attack gets +{move['bonus']:.0%} to hit (stacks)"
    if 'block' in move:
        return f"{title}blocks up to {move['block']} damage. If you deal more, it is staggered for 1 round"
    return f"{title}{move['chance']:.0%} chance to bring another one (up to {move['max_beetles']} at once)"


def describe(key):
    enemy = ENEMIES[key]
    moves = '\n'.join(describe_move(name, move) + (' *(secondary)*' if name == enemy['secondary'] else '')
                      for name, move in enemy['moves'].items())
    passive = f"*{enemy['passive']}*\n" if 'passive' in enemy else ''
    return (f"Rank {enemy['rank']} - (stats and rewards/penalties scale with empact).\n"
            f"❤️ {enemy['hp']}  |  ⚔️ {enemy['damage']:g} base damage\n"
            f"Win: {enemy['win']} {economy.COIN} each  |  Lose: {enemy['loss']} {economy.COIN}\n\n{passive}{moves}")