import math
import random
from typing import Final, NamedTuple
import combat
import economy
import empact
from enemies import ENEMIES

WISPS: Final[tuple] = ('lesser', 'greater')
MINION: Final[dict] = {'name': 'Flying Beetle', 'emoji': economy.BEETLE, 'rank': 1, 'hp': 1, 'win': 0, 'loss': 0,
                       'moves': {}}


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
        self.stats = MINION if kind == 'minion' else ENEMIES[kind]
        self.scale = 1 if kind == 'minion' else empact.stat_scale(self.stats['rank'], self.power)
        super().__init__(name, round(self.stats['hp'] * self.scale, 1))
        self.temp = kind == 'minion'
        self.hit_bonus = 0.0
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
        for move, spec in self.stats['moves'].items():
            if 'wait' in spec:
                self.cooldowns[move] = spec['wait']

    def rest(self):
        super().rest()
        self.reset_moves()

    def usable(self):
        moves = self.stats['moves']
        ready = []
        for move, spec in moves.items():
            if self.cooldowns.get(move) or move in self.banned:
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
        weights = [3 if {'damage', 'balls', 'orb', 'well'} & moves[move].keys() else 1 for move in ready]
        return random.choices(ready, weights=weights)[0]

    def staggered(self):
        if self.staggered_next or self.stunned:
            return True
        return not self.usable() and not self.equipment_ready() and not self.can_summon()

    def take(self, damage):
        return super().take(0 if self.immune else damage)

    def mother(self):
        if not self.side or self.kind not in WISPS:
            return None
        return next((unit.stats for unit in self.side.alive()
                     if isinstance(unit, Enemy) and unit.kind == 'grovetender'), None)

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


class Morph(Enemy):
    def __init__(self, kind, name, counts=None, equipment=None):
        gear = combat.Player(name, counts, equipment)
        super().__init__(kind, name, 1, 0)
        self.scale = 1
        self.counts = gear.counts
        self.equipment = gear.equipment
        self.tithe = gear.tithe
        self.max_hp = self.base = self.hp = round(self.stats['hp'] * gear.max_hp / combat.BASE_HP, 2)
        self.shield_max = self.shield = self.max_hp if gear.tithe else 0
        self.resist = gear.resist
        self.rerolls = gear.rerolls
        self.chance_boost = gear.chance_boost
        self.damage = self.volley = gear.damage
        self.hit_bonus = gear.hit_chance - combat.HIT_CHANCE
        self.uses = gear.uses
        self.summons_left = gear.summons_left
        if gear.tithe:
            self.banned = tuple(move for move, spec in self.stats['moves'].items()
                                if 'block' in spec or 'shell' in spec)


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
        return self.add(Enemy(kind, name, self.tier, self.power))

    def room_for(self, kind, waiting):
        if len(self.alive()) - self.count('minion') + len(waiting) >= empact.MAX_ENEMIES:
            return False
        if kind == 'queen':
            return self.count('queen') + waiting.count('queen') < empact.MAX_QUEENS
        return True


def ally_side(leader, power, tier=None):
    return Side([leader], power, empact.tier(max(0, power)) if tier is None else tier)


class Battle:
    def __init__(self, first, second):
        self.sides = (first, second)
        first.other, second.other = second, first

    def units(self):
        return [unit for side in self.sides for unit in side.alive()]

    def beetle_call(self, enemy, spec, waiting, log):
        number, found = random.random(), None
        for kind in ('queen', 'guard', 'beetle'):
            chance = spec['chance'] if kind == 'beetle' else empact.BEETLE_SUMMONS[kind][enemy.side.tier]
            if number < chance:
                found = kind
                break
            number -= chance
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
                if not isinstance(unit, Enemy) or unit.kind == 'minion':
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
        self.ai_orders(orders)
        specs = {unit: self.spec_of(unit, act) for unit, act in orders.items()}
        for unit, spec in specs.items():
            unit.phased = 'teleport' in spec or 'warp' in spec
        for unit, act in orders.items():
            if act.equip or act.kind == 'hellfire':
                unit.activate(unit.side.other.alive(), log)

        packets = {}
        effects, boosts, launched = [], [], []
        waiting = {side: [] for side in self.sides}
        guards = []

        def send(source, victim, damage, hits, style='hit'):
            packets.setdefault(victim, []).append({'source': source, 'damage': damage, 'hits': hits, 'style': style})

        fighting = self.units()
        for unit in fighting:
            if unit.kind_name() == 'minion':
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
                    damage, hits = unit.wisps(log, target.name, target.base, target.flight())
                    if hits:
                        send(unit, target, damage, hits, 'wisp')
                        linger = {'chance': unit.chance(combat.DISCIPLE_LINGER_CHANCE),
                                  'damage': combat.DISCIPLE_LINGER_DAMAGE, 'rerolls': unit.rerolls}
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
                    damage, _ = unit.shoot(act.amount, log, target.name, target.base, target.flight())
                    send(unit, target, damage, unit.landed, 'fire')
                elif kind == 'orbit':
                    unit.orbit(log)
            elif kind is None:
                log.add(unit, 'recharging')
            else:
                self.use_move(unit, kind, spec, target, log, send, effects, boosts, launched, waiting[unit.side])

        for side in self.sides:
            defender = next((unit for unit, act in orders.items() if unit.side is side and act.kind == 'defend'
                             and isinstance(unit, Enemy) and unit.hp > 0), None)
            if not defender:
                continue
            for victim in side.alive():
                if victim is not defender and any(packet['damage'] for packet in packets.get(victim, ())):
                    packets.setdefault(defender, []).extend(packets.pop(victim))
                    log.add(defender, f'defends {victim.name}')
                    defender.covering = True

        results, stopped, negated = {}, {}, set()
        for victim in fighting:
            results[victim] = self.defend(victim, packets.get(victim, []), orders, specs, log, stopped, negated)

        heals = {}
        for unit, act in orders.items():
            if unit.blooms:
                heals[unit] = unit.mend(stopped.get(unit, 0), log, unit in negated)

        for victim in fighting:
            damage, struck, balls = results[victim]
            if victim.kind_name() == 'minion':
                victim.hp = max(0, victim.hp - damage)
                continue
            victim.settle(damage, heals.get(victim, 0), log)
            if damage:
                victim.hurt(struck)
            for packet in packets.get(victim, []):
                brute = packet['source']
                if (packet['hits'] and isinstance(brute, Enemy) and 'brute' in brute.stats
                        and self.guarded(victim, orders, specs)
                        and random.random() < brute.stats['brute'] * brute.scale):
                    victim.dazed = True
                    if isinstance(victim, Enemy):
                        victim.staggered_next = True
                    log.add(brute, 'used brute force, you are staggered' if not isinstance(victim, Enemy)
                            else f'used brute force, {victim.name} is staggered')
            victim.acid += balls
            if victim.acid and victim.hp > 0:
                victim.acid -= 1
                log.add(victim, f'melted by acid, lost {victim.take(1)}')
                victim.hurt(1)
            self.tick_sun(victim, log)
            self.tick_slows(victim)
            self.tick_wells(victim, log)

        slowed = {}
        for victim, name, value in effects:
            if name == 'slows':
                for bonus, lasts in value:
                    victim.add_slow('chains', bonus, lasts)
                slowed[victim] = slowed.get(victim, 0) + len(value)
            elif name == 'sun':
                victim.sun = value
            else:
                getattr(victim, name).extend(value)
        for victim, amount in slowed.items():
            if amount:
                log.add(victim, f'slowed by {amount} chain{"s" if amount > 1 else ""}')

        for unit in fighting:
            self.finish(unit, orders.get(unit), specs.get(unit, {}), log)

        for side in self.sides:
            for unit in side.units:
                if isinstance(unit, Enemy):
                    unit.boost_time = max(0, unit.boost_time - 1)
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
            guard.name = f'Allied {guard.name}'
            unit.guards.append(guard)
        self.launch(launched)
        return log

    def use_move(self, unit, move, spec, target, log, send, effects, boosts, launched, waiting):
        gear = unit.hit_bonus
        if 'shots' in spec:
            if not target:
                return
            chance = (spec['chance'] + unit.bonus + gear) * (1 + unit.rage) + target.slow_bonus
            if unit.rapid:
                chance += unit.rapid_bonus
                unit.rapid -= 1
            chance = target.lands(chance)
            if unit.locked:
                chance, unit.locked = 1, False
            hits = sum(combat.roll(chance, unit.rerolls) for _ in range(spec['shots']))
            damage = hits * spec['damage'] * (1 + unit.rage) * unit.power_up() * unit.damage
            unit.charge = 0.0
            unit.bonus = 0.0
            unit.volley = damage / hits if hits else unit.damage
            unit.bloom(hits)
            send(unit, target, damage, hits)
            outcome = f'for {combat.percent(damage, target.base)} damage' if hits else 'and missed'
            log.add(unit, f'used {move} {outcome}')
        elif move == 'approach':
            unit.bonus += spec['bonus'] * unit.scale
            log.add(unit, f'approached, next attack +{unit.bonus:.0%}')
        elif move == 'rapid approach':
            unit.rapid, unit.rapid_bonus = spec['attacks'], spec['rapid'] * unit.scale
            log.add(unit, f'closed in, next {unit.rapid} attacks +{unit.rapid_bonus:.0%}')
        elif 'block' in spec:
            return
        elif 'balls' in spec and target:
            chance = target.lands(spec['chance'] + gear + target.slow_bonus)
            hits = sum(combat.roll(chance, unit.rerolls) for _ in range(random.randint(*spec['balls'])))
            send(unit, target, 0, hits, 'acid')
            log.add(unit, f'vomited acid, {hits} on target' if hits else 'vomited acid and missed')
        elif 'shell' in spec:
            unit.shelled = unit.immune = True
            log.add(unit, 'used hardened shell')
        elif 'minion' in spec and target:
            if combat.roll(target.lands(spec['chance'] + gear + target.slow_bonus), unit.rerolls):
                launched.append((unit.side, target, spec['life']))
                log.add(unit, f'sent a flying beetle, {self.address(target)} crippled')
            else:
                log.add(unit, 'sent a flying beetle and missed')
        elif ('chains' in spec or 'swarm' in spec) and target:
            count = spec.get('chains', spec.get('swarm'))
            chance = target.lands(spec['chance'] + unit.bonus + gear + target.slow_bonus)
            hits = sum(combat.roll(chance, unit.rerolls) for _ in range(count))
            each = spec['damage'] * unit.power_up() * unit.damage
            unit.charge = 0.0
            unit.volley = each
            unit.bloom(hits)
            send(unit, target, hits * each, hits)
            outcome = f'{hits} hit for {combat.percent(hits * each, target.base)} damage' if hits else 'all missed'
            if 'chains' in spec:
                effects.append((target, 'slows', [(spec['slow'] * unit.scale, spec['lasts'])] * hits))
                log.add(unit, f'sent scorched chains, {outcome}')
            else:
                effects.append((target, 'swarms', [{'chance': spec['linger'], 'damage': each}] * hits))
                log.add(unit, f'sent a disciple swarm, {outcome}')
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
            effects.append((target, 'orbs', [{'left': spec['turns'], 'chance': spec['chance'],
                                              'damage': spec['damage'] * unit.damage}]))
            log.add(unit, 'emitted a slow orb')
        elif 'well' in spec and target:
            effects.append((target, 'wells', [{'left': spec['turns'], 'chance': spec['chance'],
                                               'lasts': spec['lasts'], 'bonus': spec['bonus'] * unit.scale}]))
            log.add(unit, 'threw a gravity ball')
        elif 'sun' in spec and target:
            effects.append((target, 'sun', {'left': spec['rounds'], 'chance': spec['chance'],
                                            'damage': spec['damage'] * unit.damage, 'stacks': 0}))
            unit.stunned = spec['stagger']
            log.add(unit, f'unleashed the SUN, {self.address(target)} burning')
        elif 'summon' in spec:
            self.queen_call(unit, spec, waiting, log)
        elif move == 'call':
            self.beetle_call(unit, spec, waiting, log)

    def address(self, target):
        return f'{target.name} is' if isinstance(target, Enemy) else 'you are'

    def guarded(self, victim, orders, specs):
        if isinstance(victim, Enemy):
            return 'block' in specs.get(victim, {})
        act = orders.get(victim)
        return bool(act) and act.kind == 'guard'

    def defend(self, victim, packets, orders, specs, log, stopped, negated):
        spec = specs.get(victim, {})
        ticked, struck = self.tick_threats(victim, log)
        damage = sum(packet['damage'] for packet in packets)
        balls = sum(packet['hits'] for packet in packets if packet['style'] == 'acid')
        hits = sum(packet['hits'] for packet in packets if packet['style'] != 'acid')
        sources = [packet['source'] for packet in packets]
        if victim.phased:
            move = 'warped behind you' if 'warp' in spec else 'teleported'
            log.add(victim, f'{move}{", took no damage" if damage + ticked else ""}')
            negated.update(sources)
            return 0, 0, 0
        if victim.kind_name() == 'minion':
            return damage, hits, 0
        if isinstance(victim, Enemy) and victim.shelled:
            for packet in packets:
                stopped[packet['source']] = stopped.get(packet['source'], 0) + packet['damage']
            return 0, 0, 0
        damage += ticked
        struck += hits
        if damage and isinstance(victim, Enemy):
            if 'armor' in victim.stats:
                absorbed = min(damage, victim.stats['armor'] * victim.scale)
                damage -= absorbed
                log.add(victim, f'armor absorbed {combat.percent(absorbed, victim.base)}')
            if victim.kind == 'elder' and 'passive' in victim.stats and damage:
                victim.rage += empact.RAGE_PER_HIT * victim.scale * hits
                log.add(victim, f'rages, +{victim.rage:.0%} hit chance and damage')
        before = damage
        if isinstance(victim, Enemy) and 'block' in spec:
            covering = getattr(victim, 'covering', False)
            block = (spec['cover'] if covering else spec['block']) * victim.scale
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
            covered = min(before - damage, packet['damage'])
            stopped[packet['source']] = stopped.get(packet['source'], 0) + covered
        if before:
            struck = math.ceil(struck * damage / before)
        return damage, struck, balls

    def tick_threats(self, victim, log):
        damage, struck = 0, 0
        for orb in list(victim.orbs):
            if random.random() < orb['chance'] + victim.slow_bonus:
                damage += orb['damage']
                struck += 1
                log.add(victim, f'hit by a slow orb for {combat.percent(orb["damage"], victim.base)} damage')
                victim.orbs.remove(orb)
                continue
            orb['left'] -= 1
            if not orb['left']:
                victim.orbs.remove(orb)
        hits, total = 0, 0
        for swarm in victim.swarms:
            if combat.roll(victim.lands(swarm['chance'] + victim.slow_bonus), swarm.get('rerolls', 0)):
                total += swarm['damage']
                hits += 1
        victim.swarms = []
        if hits:
            noun = 'wisp' if hits == 1 else 'wisps'
            log.add(victim, f'{hits} minor {noun} hit again for {combat.percent(total, victim.base)} damage')
        return damage + total, struck + hits

    def tick_slows(self, victim):
        for source, entry in list(victim.slows.items()):
            entry['time'] -= 1
            if not entry['time']:
                del victim.slows[source]

    def tick_wells(self, victim, log):
        for well in list(victim.wells):
            well['left'] -= 1
            if random.random() < well['chance']:
                victim.add_slow('gravity', well['bonus'], well['lasts'])
                log.add(victim, 'slowed by gravity')
                well['left'] = 0
            if not well['left']:
                victim.wells.remove(well)

    def tick_sun(self, victim, log):
        sun = victim.sun
        if not sun or victim.hp <= 0:
            return
        sun['stacks'] += 1
        for _ in range(sun['stacks']):
            if victim.hp > 0 and random.random() < sun['chance']:
                log.add(victim, f'burned by the SUN, lost {victim.take(sun["damage"])}')
                victim.hurt(1)
        sun['left'] -= 1
        if not sun['left']:
            victim.sun = None

    def finish(self, unit, act, spec, log):
        if unit.kind_name() == 'minion':
            unit.life -= 1
            if unit.hp and unit.life <= 0:
                unit.hp = 0
                log.add(unit, 'flew off')
            unit.end_round(None, 0, log)
            return
        move = act.kind if act else None
        if not isinstance(unit, Enemy):
            unit.finish_round(move, log)
            return
        recharge = spec.get('recharge', 0)
        if 'passive' in unit.stats and unit.kind == 'queen' and move != 'call':
            recharge = max(0, recharge - unit.side.count('beetle', 'guard'))
        used = move if spec else None
        if move == 'summon':
            used, recharge = 'summon', combat.GLAND_RECHARGE
        unit.end_round(used, recharge, log)
        unit.round += 1
        unit.immune = False
        if unit.shelled:
            unit.shelled = False
            unit.staggered_next = True

    def launch(self, launched):
        for side, victim, life in launched:
            number = sum(isinstance(unit, Enemy) and unit.kind == 'minion' for unit in side.units) + 1
            minion = side.add(Enemy('minion', f'Flying Beetle {number}'))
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
        tags += f' | acid x{unit.acid}' if unit.acid else ''
        return tags

    def block_of(self, unit, log, header):
        field = self.field(unit)
        if field:
            header += f'\n📍 On the field: {field}'
        return log.block(unit, header)

    def enemy_block(self, unit, log):
        header = f'{unit.stats["emoji"]} **{unit.name}** (❤️ {unit.health_percent()}{self.tags(unit)}):'
        return self.block_of(unit, log, header)


def load_unit(user_id, name):
    counts, equipment = economy.get_items(user_id), economy.get_equipment(user_id)
    kind = economy.get_morph(user_id)
    if kind in ENEMIES:
        unit = Morph(kind, name, counts, equipment)
    else:
        unit = combat.Player(name, counts, equipment)
    return unit


class Fight(Battle):
    def __init__(self, enemies, player, power=0, tier=None):
        super().__init__(ally_side(player, power, tier),
                         Side(enemies, enemies[0].power, enemies[0].tier))
        self.player = player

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
        return self.play({self.player: Act(action, target, amount, use_equipment)})

    def report(self, log):
        blocks = []
        for unit in self.enemies:
            if unit.hp <= 0 and unit not in log.lines:
                continue
            blocks.append(self.enemy_block(unit, log))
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
