from typing import Final
import economy

ENEMIES: Final[dict] = {
    'lemurian': {
        'name': 'Lemurian', 'emoji': economy.LEMURIAN,
        'hp': 8, 'win': 2, 'loss': 1,
        'moves': {
            'bite': {'damage': 4, 'shots': 1, 'chance': 0.10, 'recharge': 0},
            'fireball': {'damage': 1, 'shots': 1, 'chance': 0.60, 'recharge': 1},
            'approach': {'bonus': 0.05},
            'guard': {'block': 3},
        },
    },
    'beetle': {
        'name': 'Beetle', 'emoji': economy.BEETLE,
        'hp': 14, 'win': 1, 'loss': 0,
        'moves': {
            'ram': {'damage': 3, 'shots': 1, 'chance': 0.50, 'recharge': 1},
            'call': {'chance': 0.15, 'max_beetles': 3},
            'guard': {'block': 5},
        },
    },
    'elder': {
        'name': 'Elder Lemurian', 'emoji': economy.ELDER_LEMURIAN,
        'hp': 30, 'win': 8, 'loss': 2,
        'moves': {
            'breath': {'damage': 8, 'shots': 1, 'chance': 0.20, 'recharge': 4},
            'fireballs': {'damage': 1, 'shots': 5, 'chance': 0.40, 'recharge': 2},
            'approach': {'bonus': 0.10},
        },
    },
}


def describe_move(name, move):
    title = f'**{name.title()}** - '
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
    return (f"❤️ {enemy['hp']}\n"
            f"Win: {enemy['win']} {economy.COIN} each  |  Lose: {enemy['loss']} {economy.COIN}\n\n{moves}")