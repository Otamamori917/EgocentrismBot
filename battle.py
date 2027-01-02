import math
import random
from typing import Final, NamedTuple
import combat
import economy
import empact
from enemies import ENEMIES, SPLASH

WISPS: Final[tuple] = ('lesser', 'greater')
DIVIDER: Final[str] = '━━━━━━━━━━━━━━━━━━━━'
SPLASH_DAMAGE: Final[float] = 0.5
SPLASH_MISS: Final[float] = 0.5
SHELL_FLOOR: Final[float] = 0.01
MINION: Final[dict] = {'name': 'Flying Beetle', 'emoji': economy.BEETLE, 'rank': 1, 'hp': 1, 'win': 0, 'loss': 0,
                       'moves': {}}
BOMB: Final[dict] = {'name': 'Tracking Bomb', 'emoji': economy.CHARGED_BALL, 'rank': 1, 'hp': 4, 'win': 0, 'loss': 0,
                     'moves': {}}
PROPS: Final[dict] = {'minion': MINION, 'bomb': BOMB}


class Act(NamedTuple):
    kind: str = None
    target: object = None
    amount: int = 0
    equip: bool = False


class Enemy(combat.Unit):
    def __init__(self, kind, name, tier=1, power=None):
        self.kind = kind
        self.tier = tier
        self.power = empact.TIERS[tier]['score'] if power is None else power
        self.stats = PROPS[kind] if kind in PROPS else ENEMIES[kind]
        self.scale = 1 if kind in PROPS else empact.stat_scale(self.stats['rank'], self.power)
        super().__init__(name, round(self.stats['hp'] * self.scale, 1))
        rank = self.stats['rank']
        self.edge = 1 if kind in PROPS else empact.edge_scale(rank, self.power)
        self.damage = 0 if kind in PROPS else self.stats['damage'] * empact.damage_scale(rank, self.power)
        self.temp = kind in PROPS
        self.banned = ()
        self.reset_moves()

    def reset_moves(self):
        self.bonus = 0.0
        self.staggered_next = False
        self.shelled = False
        self.locked = False
        self.stunned = 0
        self.rapid = 0
        self.rapid_bonus = 0.0
        self.life = getattr(self, 'life', 0)
        self.boost = 0.0
        self.boost_time = 0
        self.charge = 0.0
        self.war = self.stats['war']['bonus'] * self.edge if 'war' in self.stats else 0.0
        self.quiet = 0
        self.attacked = False
        self.hit = False
        self.shaken = False
        self.shell_left = 0
        self.cap_room = None
        self.capped = 0
        self.barrage = 0
        self.barrage_bonus = 0.0
        self.volleys = 1
        self.charging = False
        self.bomb_bonus = 0.0
        self.exploded = False
        for move, spec in self.stats['moves'].items():
            if 'wait' in spec:
                self.cooldowns[move] = spec['wait']

    def rest(self):
        super().rest()
        self.reset_moves()

    def secondary_action(self):
        return self.stats.get('secondary')

    def forcefield_ready(self):
        return False

    @property
    def kin(self):
        return self.stats.get('kin', False)

    def committed(self):
        for key, active in (('barrage', self.barrage), ('bomb', self.charging)):
            if active:
                return next(move for move, spec in self.stats['moves'].items() if key in spec)
        return None

    def can_summon(self):
        return not self.committed() and super().can_summon()

    def equipment_ready(self):
        if self.equipment == 'hellfire' and self.committed():
            return False
        return super().equipment_ready()

    def usable(self):
        moves = self.stats['moves']
        if self.committed():
            return [self.committed()]
        ready = []
        for move, spec in moves.items():
            charged = self.count('convergence') and move == self.secondary_action()
            if move in self.banned or (self.charges() <= 0 if charged else self.cooldowns.get(move)):
                continue
            if 'sun' in spec and self.hp >= self.base * spec['below']:
                continue
            if 'warp' in spec and self.locked:
                continue
            ready.append(move)
        return ready

    def pick_move(self, banned=()):
        moves = self.stats['moves']
        ready = [move for move in self.usable() if move not in banned]
        for move in ready:
            if 'sun' in moves[move]:
                return move
        for move in list(ready):
            if 'prefer' in moves[move] and len(ready) > 1:
                if random.random() < moves[move]['prefer']:
                    return move
                ready.remove(move)
        if not ready:
            return None
        weights = [3 if {'power', 'balls', 'orb', 'well'} & moves[move].keys() else 1 for move in ready]
        return random.choices(ready, weights=weights)[0]

    def staggered(self):
        if self.staggered_next or self.stunned:
            return True
        return not self.usable() and not self.equipment_ready() and not self.can_summon()

    def take(self, damage):
        damage = 0 if self.immune else damage
        if self.cap_room is not None:
            allowed = min(damage, self.cap_room)
            self.cap_room -= allowed
            self.capped += damage - allowed
            damage = allowed
        return super().take(damage)

    def mother(self):
        if not self.side or self.kind not in WISPS:
            return None
        return next((unit.stats for unit in self.side.alive()
                     if isinstance(unit, Enemy) and unit.kind == 'grovetender'), None)

    def flight(self):
        flight = self.stats.get('flight_hurt' if self.shaken else 'flight', 0)
        if self.boost_time:
            flight = max(flight, self.boost)
        mother = self.mother()
        if mother:
            flight += mother['mother_flight']
        return round(flight, 4)

    def power_up(self):
        mother = self.mother()
        return 1 + self.charge + (mother['mother_damage'] if mother else 0)


class Morph(Enemy):
    def __init__(self, kind, name, counts=None, equipment=None):
        gear = combat.Player(name, counts, equipment)
        super().__init__(kind, name, 1, 0)
        self.scale = self.edge = 1
        self.war = self.stats['war']['bonus'] if 'war' in self.stats else 0.0
        self.counts = gear.counts
        self.equipment = gear.equipment
        self.tithe = gear.tithe
        self.max_hp = self.base = self.hp = round(self.stats['hp'] * gear.max_hp / combat.BASE_HP, 2)
        self.shield_max = self.shield = self.max_hp if gear.tithe else 0
        self.resist = gear.resist
        self.rerolls = gear.rerolls
        self.chance_boost = gear.chance_boost
        self.damage = self.volley = self.stats['damage'] * gear.damage
        self.miss = gear.miss
        self.blue = gear.blue
        self.accuracy = gear.accuracy
        self.uses = gear.uses
        self.summons_left = gear.summons_left
        if gear.tithe:
            self.banned = tuple(move for move, spec in self.stats['moves'].items()
                                if 'block' in spec or 'shell' in spec or 'cap' in spec)


    def forcefield_ready(self):
        return self.tithe and self.shield > 0 and not self.cooldowns.get('forcefield')

    def usable(self):
        ready = super().usable()
        return [*ready, 'forcefield'] if self.forcefield_ready() and not self.committed() else ready


class Side:
    def __init__(self, units, power=0, tier=1):
        self.units = []
        self.power = power
        self.tier = tier
        self.other = None
        for unit in units:
            self.add(unit)

    def add(self, unit):
        unit.side = self
        self.units.append(unit)
        return unit

    def alive(self):
        return [unit for unit in self.units if unit.hp > 0]

    def standing(self):
        return [unit for unit in self.alive() if not unit.temp]

    def count(self, *kinds):
        return sum(isinstance(unit, Enemy) and unit.kind in kinds for unit in self.alive())

    def spawn(self, kind):
        number = sum(isinstance(unit, Enemy) and unit.kind == kind for unit in self.units) + 1
        name = ENEMIES[kind]['name']
        if kind != 'queen' or number > 1:
            name += f' {number}'
        return self.add(Enemy(kind, self.owned(name), self.tier, self.power))

    def owned(self, name):
        owner = self.units[0].owner if self.units else None
        return f"{owner}'s {name}" if owner else name

    def room_for(self, kind, waiting):
        if len(self.alive()) - self.count(*PROPS) + len(waiting) >= empact.MAX_ENEMIES:
            return False
        if kind == 'queen':
            return self.count('queen') + waiting.count('queen') < empact.queen_limit(self.tier)
        return True


def ally_side(leader, power, tier=None):
    return Side([leader], power, empact.tier(max(0, power)) if tier is None else tier)


class Battle:
    def __init__(self, first, second):
        self.sides = (first, second)
        first.other, second.other = second, first

    def units(self):
        return [unit for side in self.sides for unit in side.alive()]

    def over(self):
        down = [not side.standing() for side in self.sides]
        if all(down) or not any(down):
            return all(down)
        loser = self.sides[down.index(True)]
        return not loser.count('bomb') and not any(unit.blazes for unit in loser.other.standing())

    def focus(self, side):
        foes = side.other.alive()
        marks = [foe for foe in foes if foe.kind_name() not in PROPS] or foes
        if not marks:
            return None
        if getattr(side, 'mark', None) not in marks:
            side.mark = random.choice(marks)
        return side.mark

    def beetle_call(self, enemy, spec, waiting, log):
        found = None
        for _ in range(1 + enemy.rerolls):
            number = random.random()
            for kind in ('queen', 'guard', 'beetle'):
                chance = spec['chance'] if kind == 'beetle' else empact.BEETLE_SUMMONS[kind][enemy.side.tier]
                if number < chance:
                    found = kind
                    break
                number -= chance
            if found:
                break
        if found == 'beetle' and enemy.side.count('beetle') + waiting.count('beetle') >= spec['max_beetles']:
            found = None
        if found and enemy.side.room_for(found, waiting):
            waiting.append(found)
            log.add(enemy, f'called for help, a {ENEMIES[found]["name"]} answered')
        else:
            log.add(enemy, 'called for help, nothing came')

    def queen_call(self, enemy, spec, waiting, log):
        came = []
        for kind, most in spec['summon'].items():
            for _ in range(random.randint(0, most)):
                if enemy.side.room_for(kind, waiting):
                    waiting.append(kind)
                    came.append(ENEMIES[kind]['name'])
        summary = ', '.join(f'{came.count(name)}x {name}' for name in dict.fromkeys(came)) or 'nothing'
        called = 'called her brood' if enemy.kind == 'queen' else 'called souls'
        log.add(enemy, f'{called}: {summary}')

    def ai_orders(self, orders):
        for side in self.sides:
            guarding = False
            for unit in sorted(side.alive(), key=lambda other: getattr(other, 'kind', '') == 'queen'):
                if unit in orders:
                    guarding = guarding or orders[unit].kind == 'defend'
                    continue
                if not isinstance(unit, Enemy) or unit.kind in PROPS:
                    continue
                if unit.staggered_next or unit.stunned:
                    orders[unit] = Act('stagger')
                    continue
                move = unit.pick_move(('hardened shell',) if guarding else ())
                guarding = guarding or move == 'defend'
                if move == 'call' or not side.other.alive():
                    target = None
                else:
                    target = random.choice(side.other.alive())
                if target is None and side.other.alive():
                    target = side.other.alive()[0]
                if unit.kind in empact.LUNAR:
                    target = self.focus(side)
                orders[unit] = Act(move, target)

    def spec_of(self, unit, act):
        if isinstance(unit, Enemy) and act and act.kind:
            return unit.stats['moves'].get(act.kind, {})
        return {}

    def play(self, orders):
        log = combat.BattleLog()
        orders = {unit: act for unit, act in orders.items() if unit.hp > 0}
        for unit in self.units():
            unit.dazed = False
            unit.landed = 0
            unit.blooms = []
            unit.raised = False
            if isinstance(unit, Enemy):
                unit.attacked = unit.hit = False
                unit.capped = 0
        self.ai_orders(orders)
        for unit, act in list(orders.items()):
            if isinstance(unit, Enemy) and unit.committed() and act.kind != 'stagger':
                orders[unit] = act._replace(kind=unit.committed())
        before = {unit: unit.hp + unit.shield for unit in self.units()}
        specs = {unit: self.spec_of(unit, act) for unit, act in orders.items()}
        for unit, spec in specs.items():
            unit.phased = 'teleport' in spec or 'warp' in spec
        for unit, act in orders.items():
            guard = 'forcefield' if isinstance(unit, Enemy) else 'guard'
            if act.kind == guard and unit.shield > 0 and not (isinstance(unit, Enemy) and (unit.staggered_next or unit.stunned)):
                unit.raised = True
        for unit, spec in specs.items():
            if 'cap' in spec:
                unit.shell_left = spec['rounds']
        for unit in self.units():
            if isinstance(unit, Enemy) and unit.shell_left:
                share = unit.stats['moves']['lunar shell']['cap']
                unit.cap_room = unit.base * max(SHELL_FLOOR, share * (1 - unit.stone))
        for unit, act in orders.items():
            if act.equip or act.kind == 'hellfire':
                unit.activate(unit.side.other.alive(), log)

        packets = {}
        effects, boosts, launched = [], [], []
        waiting = {side: [] for side in self.sides}
        guards = []

        uses = {}

        def send(source, victim, damage, hits, style='hit', **extra):
            packets.setdefault(victim, []).append({'source': source, 'damage': damage, 'hits': hits, 'style': style,
                                                   **extra})

        fighting = self.units()
        for unit in fighting:
            if unit.kind_name() in PROPS:
                continue
            act = orders.get(unit)
            if act is None:
                continue
            target = act.target
            if target is None or target.hp <= 0 or target.side is unit.side:
                alive = unit.side.other.alive()
                target = alive[0] if alive else None
            if isinstance(unit, Enemy) and (unit.staggered_next or unit.stunned):
                unit.staggered_next = False
                unit.stunned = max(0, unit.stunned - 1)
                log.add(unit, 'staggered')
                specs[unit] = {}
                orders[unit] = Act('stagger')
                continue
            kind, spec = act.kind, specs.get(unit, {})
            if kind == 'wait':
                log.add(unit, 'waited')
                if target and unit.count('disciple'):
                    damage, hits, extra = unit.wisps(log, target.name, target.base, target.flight() - target.slow_bonus)
                    if hits:
                        send(unit, target, damage, hits + extra, 'wisp')
                        linger = {'chance': combat.DISCIPLE_LINGER_CHANCE, 'source': unit,
                                  'damage': combat.DISCIPLE_LINGER_DAMAGE * unit.attack}
                        effects.append((target, 'swarms', [linger] * hits))
            elif kind == 'stagger':
                log.add(unit, 'staggered')
            elif kind == 'summon' and unit.can_summon():
                unit.summons_left -= 1
                guards.append(unit)
                log.add(unit, "used Queen's Gland, a Beetle Guard answered")
            elif kind == 'hellfire':
                continue
            elif not isinstance(unit, Enemy):
                if kind == 'fire' and target:
                    damage, _ = unit.shoot(act.amount, log, target.name, target.base, target.flight() - target.slow_bonus)
                    send(unit, target, damage, unit.landed, 'fire')
                elif kind == 'orbit':
                    uses[unit] = unit.orbit(log, act.amount or 1)
            elif kind is None:
                log.add(unit, 'recharging')
            elif kind == 'forcefield':
                log.add(unit, 'raised the forcefield')
            else:
                times = 1
                charged = unit.count('convergence') and kind == unit.secondary_action()
                if charged and not unit.barrage:
                    times = max(1, min(act.amount or 1, unit.charges()))
                    uses[unit] = times
                if 'barrage' in spec:
                    if not unit.barrage:
                        unit.volleys = times
                    times = 1
                for _ in range(times):
                    self.use_move(unit, kind, spec, target, log, send, effects, boosts, launched, waiting[unit.side])

        self.release_threats(send, log)

        for side in self.sides:
            defender = next((unit for unit, act in orders.items() if unit.side is side and act.kind == 'defend'
                             and isinstance(unit, Enemy) and unit.hp > 0), None)
            if not defender:
                continue
            for victim in side.alive():
                aimed = [packet for packet in packets.get(victim, ()) if not packet.get('field')]
                if victim is not defender and any(packet['damage'] for packet in aimed):
                    packets.setdefault(defender, []).extend(aimed)
                    packets[victim] = [packet for packet in packets[victim] if packet.get('field')]
                    log.add(defender, f'defends {victim.name}')
                    defender.covering = True

        for bomb in fighting:
            if bomb.kind_name() == 'bomb' and sum(packet['damage'] for packet in packets.get(bomb, ())) >= bomb.hp:
                for victim in packets:
                    packets[victim] = [packet for packet in packets[victim] if packet.get('bomb') is not bomb]
        results, stopped, negated = {}, {}, set()
        for victim in fighting:
            results[victim] = self.defend(victim, packets.get(victim, []), orders, specs, log, stopped, negated)

        self.finish_bombs(packets, log)
        heals = {}
        for unit, act in orders.items():
            if unit.blooms:
                heals[unit] = unit.mend(stopped.get(unit, 0), log, unit in negated)

        for victim in fighting:
            damage, struck, balls = results[victim]
            if isinstance(victim, Enemy) and not victim.phased and any(packet['hits'] for packet in packets.get(victim, ())):
                victim.hit = True
            if victim.kind_name() in PROPS:
                victim.hp = max(0, victim.hp - damage)
                continue
            victim.settle(damage, heals.get(victim, 0), log)
            if damage:
                victim.hurt(struck)
            for packet in packets.get(victim, []):
                brute = packet['source']
                if (packet['hits'] and not victim.kin and isinstance(brute, Enemy) and 'brute' in brute.stats
                        and self.guarded(victim, orders, specs)
                        and combat.roll(brute.stats['brute'] * brute.edge, brute.rerolls)):
                    victim.dazed = True
                    if isinstance(victim, Enemy):
                        victim.staggered_next = True
                    log.add(brute, 'used brute force, you are staggered' if not isinstance(victim, Enemy)
                            else f'used brute force, {victim.name} is staggered')
            victim.acid.extend(balls)
            if victim.acid and victim.hp > 0:
                value, source = victim.acid.pop(0)
                log.add(victim, f'melted by acid, lost {victim.take(value)}')
                victim.hurt(1)
                source.leech(1, log)
            self.tick_sun(victim, log)
            self.tick_blazes(victim, log)
            self.tick_slows(victim)
        self.tick_wells(log)

        slowed = {}
        for victim, name, value in effects:
            if victim.phased:
                continue
            if name == 'slows':
                for bonus, lasts in value:
                    victim.add_slow('chains', bonus, lasts)
                slowed[victim] = slowed.get(victim, 0) + len(value)
            elif name == 'bolts':
                for bonus, lasts in value:
                    victim.add_slow('multishot', bonus, lasts)
                if value:
                    log.add(victim, f'slowed by {len(value)} energy ball{"s" if len(value) > 1 else ""}')
            elif name == 'sun':
                victim.sun = value
            else:
                getattr(victim, name).extend(value)
        for victim, amount in slowed.items():
            if amount:
                log.add(victim, f'slowed by {amount} chain{"s" if amount > 1 else ""}')

        for unit in fighting:
            self.finish(unit, orders.get(unit), specs.get(unit, {}), log, uses.get(unit, 1))
            unit.regenerate(before[unit], log)

        for side in self.sides:
            for unit in side.units:
                if isinstance(unit, Enemy) and 'flight_hurt' in unit.stats and unit in before:
                    unit.shaken = unit.hp + unit.shield < before[unit] - 1e-9
        self.explode(log)
        for side in self.sides:
            for unit in side.units:
                if isinstance(unit, Enemy):
                    unit.boost_time = max(0, unit.boost_time - 1)
                    if unit.capped > 1e-9:
                        log.add(unit, f'lunar shell stopped {combat.percent(unit.capped, unit.base)}')
                    unit.shell_left = max(0, unit.shell_left - 1)
                    unit.cap_room = None
                unit.phased = False
                unit.covering = False
        for unit, spec in boosts:
            unit.boost, unit.boost_time = spec['boost'], spec['lasts']
            log.add(unit, f'used lesser, flight {unit.flight():.0%} for {spec["lasts"]} rounds')
            for mother in unit.side.alive():
                if isinstance(mother, Enemy) and mother.kind == 'grovetender':
                    mother.boost = max(unit.flight(), mother.boost if mother.boost_time else 0)
                    mother.boost_time = spec['lasts']
        for side, kinds in waiting.items():
            for kind in kinds:
                side.spawn(kind)
        for unit in guards:
            guard = unit.side.spawn('guard')
            if not unit.side.units[0].owner:
                guard.name = f'Allied {guard.name}'
            unit.guards.append(guard)
        self.launch(launched)
        return log

    def splash(self, unit, spec, target, landed):
        if 'splash' not in spec:
            return {}
        caught = {}
        size = SPLASH[spec['splash']]
        for hit in landed:
            for victim in unit.side.other.alive():
                if victim is target and (hit or any(landed)):
                    continue
                chance = unit.aimed(size if hit else size * SPLASH_MISS)
                if combat.roll(*victim.lands(chance, unit.rerolls, victim.slow_bonus)):
                    caught[victim] = caught.get(victim, 0) + 1 + unit.shatter(1)
        return caught

    def splash_text(self, caught, each):
        parts = [f'{victim.name} for {combat.percent(count * each, victim.base)}' for victim, count in caught.items()]
        return f', splash hit {" and ".join(parts)}' if parts else ''

    def explode(self, log):
        for side in self.sides:
            for unit in side.units:
                if not isinstance(unit, Enemy) or unit.hp > 0 or unit.exploded or 'blaze' not in unit.stats:
                    continue
                unit.exploded = True
                blaze = unit.stats['blaze']
                caught = [victim for victim in side.other.alive()
                          if victim.kind_name() not in PROPS and not victim.phased
                          and combat.roll(*victim.lands(1, unit.rerolls))]
                for victim in caught:
                    victim.blazes.append({'left': blaze['rounds'], 'chance': unit.aimed(blaze['chance']),
                                          'damage': blaze['power'] * unit.attack, 'source': unit})
                    log.add(victim, 'set ablaze by a lunar blast')
                log.add(unit, 'exploded' if caught else 'exploded, but the blaze caught no one')

    def tick_blazes(self, victim, log):
        for blaze in list(victim.blazes):
            source = blaze['source']
            if victim.hp > 0 and combat.roll(min(1.0, blaze['chance'] + victim.slow_bonus), source.rerolls):
                count = 1 + source.shatter(1)
                for _ in range(count):
                    log.add(victim, f'burned by the lunar blaze, lost {victim.take(blaze["damage"])}')
                    victim.hurt(1)
                source.leech(count, log)
            blaze['left'] -= 1
            if not blaze['left']:
                victim.blazes.remove(blaze)

    def thorns(self, unit, move, spec, log, send):
        foes = unit.side.other.alive()
        if not unit.barrage:
            unit.barrage, unit.barrage_bonus, unit.war = spec['rounds'], unit.war, 0.0
        landed = {}
        for _ in range(spec['thorns'] * unit.volleys):
            victim = random.choice(foes)
            if combat.roll(*self.aim_at(unit, spec, victim, unit.bonus, unit.barrage_bonus)):
                landed[victim] = landed.get(victim, 0) + 1
        unit.barrage -= 1
        unit.attacked = True
        each = spec['power'] * unit.power_up() * unit.attack
        unit.charge = 0.0
        unit.volley = each
        total, outcomes, shattered = 0, [], 0
        for victim, hits in landed.items():
            extra = unit.shatter(hits)
            shattered += extra
            total += hits + extra
            send(unit, victim, (hits + extra) * each, hits + extra)
            on = f' on {victim.name}' if len(foes) > 1 else ''
            outcomes.append(f'{hits + extra} hit for {combat.percent((hits + extra) * each, victim.base)} damage{on}')
        unit.bloom(total)
        note = f' (+{shattered} from Shaped Glass)' if shattered else ''
        log.add(unit, f'fired lunar thorns, {", ".join(outcomes) if outcomes else "all missed"}{note}')

    def tracking_bomb(self, unit, spec, target, log, launched):
        unit.attacked = True
        if not unit.charging:
            unit.charging, unit.bomb_bonus, unit.war = True, unit.war, 0.0
            log.add(unit, 'staggers itself, charging a bomb')
            return
        unit.charging = False
        launched.append({'source': unit, 'victim': target, 'spec': spec, 'bonus': unit.bomb_bonus})
        log.add(unit, 'fired a tracking bomb')

    def release_bombs(self, send, log):
        for side in self.sides:
            for bomb in [unit for unit in side.alive() if unit.kind_name() == 'bomb']:
                foes = [foe for foe in side.other.alive() if foe.kind_name() not in PROPS]
                if not foes:
                    continue
                if bomb.victim not in foes:
                    bomb.victim = random.choice(foes)
                source, spec, victim = bomb.source, bomb.spec, bomb.victim
                chance = source.aimed(spec['chance']) + bomb.aim_bonus
                hit = combat.roll(*victim.lands(chance, source.rerolls, victim.slow_bonus))
                bomb.life -= 1
                if not hit and bomb.life > 0:
                    continue
                bomb.detonated = True
                total = spec['power'] * source.attack
                if hit:
                    count = 1 + source.shatter(1)
                    send(source, victim, count * total, count, field=True, bomb=bomb)
                    source.bloom(count)
                size = SPLASH[spec['splash']] * (1 if hit else SPLASH_MISS)
                for other in foes:
                    if hit and other is victim:
                        continue
                    if combat.roll(*other.lands(source.aimed(size), source.rerolls, other.slow_bonus)):
                        send(source, other, total * SPLASH_DAMAGE, 1, field=True, bomb=bomb)

    def finish_bombs(self, packets, log):
        for side in self.sides:
            for bomb in [unit for unit in side.alive() if unit.kind_name() == 'bomb' and unit.detonated]:
                struck = False
                for victim, group in packets.items():
                    total = sum(packet['damage'] for packet in group if packet.get('bomb') is bomb)
                    if total:
                        struck = True
                        log.add(victim, f'caught by the tracking bomb for {combat.percent(total, victim.base)} damage')
                log.add(bomb, 'detonated' if struck else 'detonated and hit no one')
                bomb.hp = 0

    def aim_at(self, unit, spec, victim, bonus=0, extra=0):
        chance = unit.raged(unit.aimed(spec['chance'] + bonus, spec['chance'])) + extra
        return victim.lands(chance, unit.rerolls, victim.slow_bonus)

    def shots(self, unit, move, spec, target, log, send, effects):
        foes = unit.side.other.alive()
        rapid = unit.war
        unit.war = 0.0
        unit.attacked = True
        if unit.rapid:
            rapid += unit.rapid_bonus
            unit.rapid -= 1
        landed, direct, slowed = [], {}, {}
        for _ in range(spec['shots']):
            victim = random.choice(foes) if spec.get('spread') else target
            chance = self.aim_at(unit, spec, victim, unit.bonus, rapid + sum(slowed.get(victim, ())))
            if unit.locked and victim is target:
                chance = victim.lands(1, unit.rerolls)
            hit = combat.roll(*chance)
            landed.append(hit)
            direct[victim] = direct.get(victim, 0) + hit
            if hit and 'slow' in spec:
                slowed.setdefault(victim, []).append(spec['slow'] * unit.edge)
        effects.extend((victim, 'bolts', [(bonus, spec['lasts']) for bonus in bonuses])
                       for victim, bonuses in slowed.items())
        unit.locked = False
        unit.bonus = 0.0
        each = spec['power'] * unit.power_up() * unit.attack
        unit.charge = 0.0
        unit.volley = each
        total, outcomes, shattered = 0, [], 0
        for victim, hits in direct.items():
            if not hits:
                continue
            extra = unit.shatter(hits)
            shattered += extra
            total += hits + extra
            send(unit, victim, (hits + extra) * each, hits + extra)
            outcomes.append((victim, (hits + extra) * each))
        caught = self.splash(unit, spec, target, landed)
        for victim, count in caught.items():
            send(unit, victim, count * each * SPLASH_DAMAGE, count)
            total += count
        unit.bloom(total)
        if not outcomes:
            outcome = 'and missed'
        elif spec.get('spread') and len(foes) > 1:
            outcome = 'for ' + ', '.join(f'{combat.percent(damage, victim.base)} on {victim.name}'
                                         for victim, damage in outcomes)
        else:
            outcome = f'for {combat.percent(outcomes[0][1], outcomes[0][0].base)} damage'
        if shattered:
            outcome += f' (+{shattered} from Shaped Glass)'
        log.add(unit, f'used {move} {outcome}{self.splash_text(caught, each * SPLASH_DAMAGE)}')

    def vomit(self, unit, spec, target, log, send):
        chance = self.aim_at(unit, spec, target)
        landed = [combat.roll(*chance) for _ in range(random.randint(*spec['balls']))]
        hits = sum(landed)
        extra = unit.shatter(hits)
        each = spec['power'] * unit.attack
        if hits:
            send(unit, target, 0, hits + extra, 'acid', drops=[(each, unit)] * (hits + extra))
        caught = self.splash(unit, spec, target, landed)
        for victim, count in caught.items():
            send(unit, victim, 0, count, 'acid', drops=[(each * SPLASH_DAMAGE, unit)] * count)
        outcome = f'vomited acid, {hits + extra} on target' if hits else 'vomited acid and missed'
        if caught:
            outcome += ', splash hit ' + ' and '.join(victim.name for victim in caught)
        log.add(unit, outcome)

    def volley_move(self, unit, move, spec, log, send, effects):
        foes = unit.side.other.alive()
        count = spec.get('chains', spec.get('swarm'))
        landed = {}
        for _ in range(count):
            victim = random.choice(foes)
            if combat.roll(*self.aim_at(unit, spec, victim, unit.bonus)):
                landed[victim] = landed.get(victim, 0) + 1
        each = spec['power'] * unit.power_up() * unit.attack
        unit.charge = 0.0
        unit.volley = each
        total, outcomes, shattered = 0, [], 0
        for victim, hits in landed.items():
            extra = unit.shatter(hits)
            shattered += extra
            total += hits + extra
            send(unit, victim, (hits + extra) * each, hits + extra)
            on = f' on {victim.name}' if len(foes) > 1 else ''
            outcomes.append(f'{hits + extra} hit for {combat.percent((hits + extra) * each, victim.base)} damage{on}')
            if 'chains' in spec:
                effects.append((victim, 'slows', [(spec['slow'] * unit.edge, spec['lasts'])] * hits))
            else:
                linger = {'chance': spec['linger'], 'damage': each, 'source': unit}
                effects.append((victim, 'swarms', [linger] * hits))
        unit.bloom(total)
        note = f' (+{shattered} from Shaped Glass)' if shattered else ''
        name = 'scorched chains' if 'chains' in spec else 'a disciple swarm'
        log.add(unit, f'sent {name}, {", ".join(outcomes) if outcomes else "all missed"}{note}')

    def use_move(self, unit, move, spec, target, log, send, effects, boosts, launched, waiting):
        if 'shots' in spec:
            if target:
                self.shots(unit, move, spec, target, log, send, effects)
        elif 'barrage' in spec:
            if target:
                self.thorns(unit, move, spec, log, send)
        elif 'bomb' in spec:
            if target or unit.charging:
                self.tracking_bomb(unit, spec, target, log, launched)
        elif 'cap' in spec:
            log.add(unit, 'glows with a lunar shell')
        elif move == 'approach':
            unit.bonus += spec['bonus'] * unit.edge
            log.add(unit, f'approached, next attack +{unit.bonus:.0%}')
        elif move == 'rapid approach':
            unit.rapid, unit.rapid_bonus = spec['attacks'], spec['rapid'] * unit.edge
            log.add(unit, f'closed in, next {unit.rapid} attacks +{unit.rapid_bonus:.0%}')
        elif 'block' in spec:
            return
        elif 'balls' in spec and target:
            self.vomit(unit, spec, target, log, send)
        elif 'shell' in spec:
            unit.shelled = unit.immune = True
            log.add(unit, 'used hardened shell')
        elif 'minion' in spec and target:
            if combat.roll(*self.aim_at(unit, spec, target)):
                launched.append((unit.side, target, spec['life']))
                log.add(unit, f'sent a flying beetle, {self.address(target)} crippled')
            else:
                log.add(unit, 'sent a flying beetle and missed')
        elif ('chains' in spec or 'swarm' in spec) and target:
            self.volley_move(unit, move, spec, log, send, effects)
        elif 'boost' in spec:
            boosts.append((unit, spec))
        elif 'charge' in spec:
            unit.charge += spec['charge']
            log.add(unit, f'charged up, next attack +{unit.charge:.0%} damage')
            for mother in unit.side.alive():
                if mother is not unit and isinstance(mother, Enemy) and mother.kind == 'grovetender':
                    mother.charge += spec['charge']
        elif 'teleport' in spec or 'warp' in spec:
            unit.locked = unit.locked or 'warp' in spec
        elif 'orb' in spec and target:
            orb = {'left': spec['turns'], 'chance': unit.aimed(spec['chance']), 'damage': spec['power'] * unit.attack,
                   'source': unit, 'splash': spec.get('splash')}
            effects.extend((foe, 'orbs', [orb]) for foe in unit.side.other.alive())
            log.add(unit, 'emitted a slow orb')
        elif 'well' in spec and target:
            well = {'left': spec['turns'], 'chance': unit.aimed(spec['chance']), 'lasts': spec['lasts'],
                    'bonus': spec['bonus'] * unit.edge, 'source': unit}
            effects.extend((foe, 'wells', [well]) for foe in unit.side.other.alive())
            log.add(unit, 'threw a gravity ball')
        elif 'sun' in spec and target:
            foes = unit.side.other.alive()
            effects.extend((foe, 'sun', {'left': spec['rounds'], 'chance': unit.aimed(spec['chance']),
                                         'damage': spec['power'] * unit.attack, 'stacks': 0, 'source': unit})
                           for foe in foes)
            unit.stunned = spec['stagger']
            many = 'all of them' if len(foes) > 1 else self.address(foes[0]).split(' is')[0].replace('you are', 'you')
            log.add(unit, f'unleashed the SUN on {many}')
        elif 'summon' in spec:
            self.queen_call(unit, spec, waiting, log)
        elif move == 'call':
            self.beetle_call(unit, spec, waiting, log)

    def address(self, target):
        return f'{target.name} is' if isinstance(target, Enemy) else 'you are'

    def guarded(self, victim, orders, specs):
        if victim.raised:
            return True
        if isinstance(victim, Enemy):
            return 'block' in specs.get(victim, {})
        act = orders.get(victim)
        return bool(act) and act.kind == 'guard'

    def defend(self, victim, packets, orders, specs, log, stopped, negated):
        spec = specs.get(victim, {})
        damage = sum(packet['damage'] for packet in packets)
        drops = [drop for packet in packets if packet['style'] == 'acid' for drop in packet['drops']]
        balls = len(drops)
        hits = sum(packet['hits'] for packet in packets if packet['style'] != 'acid')
        sources = [packet['source'] for packet in packets]
        if victim.phased:
            move = 'warped behind you' if 'warp' in spec else 'teleported'
            log.add(victim, f'{move}{", took no damage" if damage else ""}')
            negated.update(sources)
            return 0, 0, []
        if victim.kind_name() == 'minion':
            return damage, hits, []
        if isinstance(victim, Enemy) and victim.shelled:
            for packet in packets:
                stopped[packet['source']] = stopped.get(packet['source'], 0) + packet['damage']
            return 0, 0, []
        struck = hits
        if damage and isinstance(victim, Enemy):
            if 'armor' in victim.stats:
                absorbed = min(damage, victim.stats['armor'] * victim.scale)
                damage -= absorbed
                log.add(victim, f'armor absorbed {combat.percent(absorbed, victim.base)}')
            if victim.kind == 'elder' and 'passive' in victim.stats and damage:
                victim.rage += empact.RAGE_PER_HIT * victim.edge * hits
                log.add(victim, f'rages, +{victim.rage:.0%} hit chance and damage')
        before = damage
        if isinstance(victim, Enemy) and 'block' in spec:
            covering = getattr(victim, 'covering', False)
            block = (spec['cover'] if covering else spec['block']) * victim.scale * (1 + victim.stone)
            blocked = min(damage, block)
            if damage > block:
                victim.staggered_next = True
            damage -= blocked
            log.add(victim, f'guarded and blocked {combat.percent(blocked, victim.base)}' if blocked else 'guarded')
        elif not isinstance(victim, Enemy) and self.guarded(victim, orders, specs):
            damage = victim.block(damage, log)
            if balls:
                balls = victim.block_balls(balls, log)
        for packet in packets:
            covered = min(victim.shield if victim.raised else before - damage, packet['damage'])
            stopped[packet['source']] = stopped.get(packet['source'], 0) + covered
        if before:
            struck = math.ceil(struck * damage / before)
        return damage, struck, drops[len(drops) - balls:]

    def release_threats(self, send, log):
        self.release_bombs(send, log)
        for side in self.sides:
            team = side.alive()
            if not team:
                continue
            orbs = {id(orb): orb for unit in team for orb in unit.orbs}
            for orb in orbs.values():
                victim = random.choice(team)
                source = orb.get('source')
                rerolls = source.rerolls if source else 0
                if combat.roll(*victim.lands(orb['chance'], rerolls, victim.slow_bonus)):
                    self.orb_hit(team, victim, orb, send, log)
                    orb['left'] = 0
                else:
                    orb['left'] -= 1
                if not orb['left']:
                    for unit in team:
                        unit.orbs[:] = [other for other in unit.orbs if other is not orb]
            swarms = [swarm for unit in team for swarm in unit.swarms]
            for unit in team:
                unit.swarms = []
            struck = {}
            for swarm in swarms:
                victim = random.choice(team)
                source = swarm.get('source')
                if source:
                    real, extra = source.strike(1, swarm['chance'], victim.flight() - victim.slow_bonus)
                    count = real + extra
                else:
                    count = int(combat.roll(*victim.lands(swarm['chance'], 0, victim.slow_bonus)))
                if count:
                    send(source, victim, count * swarm['damage'], count, field=True)
                    hits, total = struck.get(victim, (0, 0))
                    struck[victim] = hits + count, total + count * swarm['damage']
            for victim, (hits, total) in struck.items():
                noun = 'wisp' if hits == 1 else 'wisps'
                log.add(victim, f'{hits} minor {noun} hit again for {combat.percent(total, victim.base)} damage')

    def orb_hit(self, team, victim, orb, send, log):
        source = orb.get('source')
        count = 1 + (source.shatter(1) if source else 0)
        total = count * orb['damage']
        send(source, victim, total, count, field=True)
        log.add(victim, f'hit by a slow orb for {combat.percent(total, victim.base)} damage')
        if source:
            source.bloom(count)
        if not source or not orb.get('splash') or victim.phased or (isinstance(victim, Enemy) and victim.shelled):
            return
        for other in team:
            chance = source.aimed(SPLASH[orb['splash']])
            if other is not victim and combat.roll(*other.lands(chance, source.rerolls, other.slow_bonus)):
                send(source, other, orb['damage'] * SPLASH_DAMAGE, 1, field=True)
                log.add(other, f'caught in the splash for {combat.percent(orb["damage"] * SPLASH_DAMAGE, other.base)} damage')

    def tick_slows(self, victim):
        for source, entry in list(victim.slows.items()):
            entry['time'] -= 1
            if not entry['time']:
                del victim.slows[source]

    def tick_wells(self, log):
        for side in self.sides:
            team = side.alive()
            wells = {id(well): well for unit in team for well in unit.wells}
            for well in wells.values():
                well['left'] -= 1
                source = well.get('source')
                caught = [unit for unit in team if any(other is well for other in unit.wells)
                          and combat.roll(*unit.lands(well['chance'], source.rerolls if source else 0))]
                for unit in caught:
                    unit.add_slow('gravity', well['bonus'], well['lasts'])
                    log.add(unit, 'slowed by gravity')
                if caught or not well['left']:
                    for unit in team:
                        unit.wells[:] = [other for other in unit.wells if other is not well]

    def tick_sun(self, victim, log):
        sun = victim.sun
        if not sun or victim.hp <= 0:
            return
        sun['stacks'] += 1
        source = sun.get('source')
        for _ in range(sun['stacks']):
            if victim.hp > 0 and combat.roll(sun['chance'], source.rerolls if source else 0):
                count = 1 + (source.shatter(1) if source else 0)
                for _ in range(count):
                    log.add(victim, f'burned by the SUN, lost {victim.take(sun["damage"])}')
                    victim.hurt(1)
                if source:
                    source.leech(count, log)
        sun['left'] -= 1
        if not sun['left']:
            victim.sun = None

    def finish(self, unit, act, spec, log, uses=1):
        if unit.kind_name() == 'bomb':
            return
        if unit.kind_name() == 'minion':
            unit.life -= 1
            if unit.hp and unit.life <= 0:
                unit.hp = 0
                log.add(unit, 'flew off')
            unit.end_round(None, 0, log)
            return
        move = act.kind if act else None
        if not isinstance(unit, Enemy):
            unit.finish_round(move, log, uses)
            return
        recharge = spec.get('recharge', 0)
        if 'passive' in unit.stats and unit.kind == 'queen' and move != 'call':
            recharge = max(0, recharge - unit.side.count('beetle', 'guard'))
        used = move if spec or move == 'forcefield' else None
        if move == 'summon':
            used, recharge = 'summon', combat.GLAND_RECHARGE
        if 'barrage' in spec:
            used, uses = (None, uses) if unit.barrage else (used, unit.volleys)
        if 'bomb' in spec and unit.charging:
            used = None
        if 'cap' in spec:
            recharge += spec['rounds'] - 1
        unit.end_round(used, recharge, log, uses)
        if 'war' in unit.stats:
            war = unit.stats['war']
            busy = unit.barrage or unit.charging or 'barrage' in spec or 'bomb' in spec
            unit.quiet = 0 if busy or unit.attacked or unit.hit else unit.quiet + 1
            if unit.quiet >= war['quiet']:
                bonus = war['bonus'] * unit.edge
                unit.war = unit.war + bonus if war['stacks'] else bonus
                unit.quiet = 0
        unit.round += 1
        unit.immune = False
        if unit.shelled:
            unit.shelled = False
            unit.staggered_next = True

    def launch_bomb(self, source, victim, spec, bonus):
        side = source.side
        number = sum(unit.kind_name() == 'bomb' for unit in side.units) + 1
        bomb = side.add(Enemy('bomb', side.owned(f'Tracking Bomb {number}')))
        scale = empact.damage_scale(source.stats['rank'], source.power)
        bomb.hp = bomb.base = bomb.max_hp = round(BOMB['hp'] * scale, 1)
        bomb.source, bomb.victim, bomb.spec, bomb.aim_bonus = source, victim, spec, bonus
        bomb.life, bomb.detonated = spec['turns'], False

    def launch(self, launched):
        for entry in [entry for entry in launched if isinstance(entry, dict)]:
            self.launch_bomb(**entry)
        for side, victim, life in [entry for entry in launched if not isinstance(entry, dict)]:
            number = sum(isinstance(unit, Enemy) and unit.kind == 'minion' for unit in side.units) + 1
            minion = side.add(Enemy('minion', side.owned(f'Flying Beetle {number}')))
            minion.life, minion.victim = life, victim
        for side in self.sides:
            minions = [unit for unit in side.units if unit.kind_name() == 'minion']
            for victim in {minion.victim for minion in minions}:
                alive = [minion for minion in minions if minion.victim is victim and minion.hp > 0]
                victim.cripple = max((minion.life for minion in alive), default=0)
                victim.cripple_stacks = len(alive)

    def field(self, unit):
        things = []
        for name, group in (('slow orb', unit.orbs), ('gravity ball', unit.wells)):
            if group:
                rounds = max(thing['left'] for thing in group)
                things.append(f'{name} x{len(group)} ({rounds} round{"s" if rounds > 1 else ""} left)')
        if unit.swarms:
            things.append(f'lingering minor wisp x{len(unit.swarms)}')
        beetles = sum(other.kind_name() == 'minion' and other.victim is unit for other in unit.side.other.alive())
        if beetles:
            things.append(f'flying beetle x{beetles}')
        return ', '.join(things)

    def tags(self, unit):
        tags = combat.status_tags(unit) + (f' | raging +{unit.rage:.0%}' if unit.rage else '')
        tags += f' | flight {unit.flight():.0%}' if unit.flight() else ''
        tags += f' | charged +{unit.charge:.0%}' if isinstance(unit, Enemy) and unit.charge else ''
        tags += f' | slow x{unit.slow}' if unit.slow else ''
        tags += f' | burning x{max(1, unit.sun["stacks"])}' if unit.sun else ''
        tags += f' | acid x{len(unit.acid)}' if unit.acid else ''
        tags += f' | ablaze x{len(unit.blazes)}' if unit.blazes else ''
        if isinstance(unit, Enemy):
            tags += f' | speed +{unit.war:.0%}' if unit.war else ''
            tags += f' | lunar shell {unit.shell_left}' if unit.shell_left else ''
            tags += f' | barrage {unit.barrage}' if unit.barrage else ''
            tags += ' | charging' if unit.charging else ''
            tags += f' | goes off in {unit.life}' if unit.kind == 'bomb' else ''
        return tags

    def block_of(self, unit, log, header):
        field = self.field(unit)
        if field:
            header += f'\n📍 On the field: {field}'
        return log.block(unit, header)

    def enemy_block(self, unit, log):
        header = f'{unit.stats["emoji"]} **{unit.name}** ({unit.heart} {unit.health_percent()}{unit.health_name}{self.tags(unit)}):'
        return self.block_of(unit, log, header)


def load_unit(user_id, name, owner=None):
    counts, equipment = economy.get_items(user_id), economy.get_equipment(user_id)
    kind = economy.get_morph(user_id)
    if kind in ENEMIES:
        unit = Morph(kind, name, counts, equipment)
    else:
        unit = combat.Player(name, counts, equipment)
    unit.owner = owner
    return unit


class Fight(Battle):
    def __init__(self, enemies, player, power=0, tier=None):
        super().__init__(ally_side(player, power, tier),
                         Side(enemies, enemies[0].power, enemies[0].tier))
        self.player = player
        self.starting = len(enemies)
        self.rounds = 0
        self.beaten_in = None

    @property
    def enemies(self):
        return self.sides[1].units

    @property
    def allies(self):
        return [unit for unit in self.sides[0].units if unit is not self.player]

    def alive(self):
        return self.sides[1].alive()

    def standing(self):
        return self.sides[1].standing()

    def holding(self):
        return self.sides[0].standing()

    def play_round(self, action, amount, target, use_equipment=False):
        log = self.play({self.player: Act(action, target, amount, use_equipment)})
        self.rounds += 1
        if self.beaten_in is None and not self.standing():
            self.beaten_in = self.rounds
        return log

    def report(self, log):
        blocks = []
        for unit in self.enemies:
            if unit.hp <= 0 and unit not in log.lines:
                continue
            blocks.append(self.enemy_block(unit, log))
        blocks.append(DIVIDER)
        for unit in self.allies:
            if unit.hp <= 0 and unit not in log.lines:
                continue
            blocks.append(self.enemy_block(unit, log))
        player = self.player
        ammo = '' if isinstance(player, Enemy) else f' | {bomb_text(player.bombs)}'
        name = f'**You** - {player.stats["emoji"]} {ENEMIES[player.kind]["name"]}' if isinstance(player, Enemy) else '**You**'
        blocks.append(self.block_of(player, log, f'{name} ({player.health_text()}{ammo}{self.tags(player)}):'))
        return '\n\n'.join(blocks)


def bomb_text(bombs):
    if not bombs:
        return 'no bombs'
    return '💣' * bombs if bombs <= 10 else f'💣 x{bombs}'


def resolve_duel(players, choices, battle=None):
    if battle is None:
        battle = Battle(ally_side(players[0], 0), ally_side(players[1], 0))
    orders = {}
    for player, choice in choices.items():
        action, amount, equip = choice[:3]
        target = choice[3] if len(choice) > 3 else None
        orders[player] = Act(action, target, amount, equip)
    return battle.play(orders)
