import asyncio
import logging
import os
import random
from typing import Final
import discord
import combat
import economy
import items
from enemies import ENEMIES
from games import busy_players, bomb_text, fire_select
from logbook import describe

log_steps: Final[logging.Logger] = logging.getLogger('discord.lookaround')
RESULTS: Final[tuple] = ('nothing', 'coins', 'enemy', 'pod', 'portal', 'elder', 'lemurians', 'lemurian', 'beetle')
LOOK_LIMIT: Final[int] = 4
LOOK_PAUSE: Final[float] = 1.5
LOOK_WINDOW: Final[int] = 60 * 60
PROMPT_TIME: Final[int] = 60
SHOP_TIME: Final[int] = 120
POD_COST: Final[int] = 1
SHOP_COST: Final[int] = 2
RARE_COST: Final[int] = 4
SELL_PRICE: Final[int] = 1
RARE_SELL_PRICE: Final[int] = 3
SHOP_SLOTS: Final[int] = 5
REROLL_COST: Final[int] = 4

FIGHT_RULES: Final[str] = (
    '**Enemy Fights**\n'
    'You and the enemies move at the same time each round.\n\n'
    '**Fire** - Pick how many bombs to throw from the list. Each can miss.\n'
    f'**Orbit** - Gain {combat.ORBIT_GAIN} bombs, up to {combat.MAX_BOMBS}.\n'
    '**Guard** - Block incoming damage. Each point blocked uses up one bomb.\n'
    '**Equipment** - Some end your turn, others let you still pick a move.\n'
    '**Target** - With several enemies, choose one before you fire.\n\n'
    'Your lunar items can change these rules. See `$logbook` for items and enemies.\n'
    f'Drop the enemies to 0 HP to win. Take longer than {PROMPT_TIME} seconds on a move and you lose.'
)


class Session:
    def __init__(self, user_id, test):
        self.user_id = user_id
        self.test = test
        self.rerolls = economy.get_items(user_id).get('purity', 0)

    def coins(self):
        return economy.get_coins(self.user_id)

    def add(self, amount):
        if self.test:
            return economy.earnings(self.user_id, amount)
        return economy.earn_coins(self.user_id, amount)

    def spend(self, amount):
        return self.test or economy.spend_coins(self.user_id, amount)

    def give(self, key):
        if self.test:
            return f'Test run: you would get {items.label(key)}.'
        return economy.give_lunar(self.user_id, key)


    def held_equipment(self):
        return economy.get_equipment(self.user_id)

    def would_replace(self, key):
        held = self.held_equipment()
        return held if key in items.EQUIPMENT and held and held != key else None

    def owned(self):
        keys = list(economy.get_items(self.user_id))
        equipment = economy.get_equipment(self.user_id)
        return keys + [equipment] if equipment else keys

    def sell(self, key):
        price = sell_price(key)
        if self.test:
            return f'Test run: you would sell {items.label(key)} for {price} {economy.COIN}.'
        if key not in self.owned():
            return "You don't have that anymore."
        if key in items.EQUIPMENT:
            economy.set_equipment(self.user_id, None)
        else:
            economy.change_item(self.user_id, key, -1)
        economy.add_coins(self.user_id, price)
        return f'You sold {items.label(key)} for {price} {economy.COIN}.'


def buy_price(key):
    return RARE_COST if items.ALL[key][2] else SHOP_COST


def sell_price(key):
    return RARE_SELL_PRICE if items.ALL[key][2] else SELL_PRICE


class SellView(discord.ui.View):
    def __init__(self, shop, keys):
        super().__init__(timeout=SHOP_TIME)
        select = discord.ui.Select(placeholder='Sell one of...', options=[
            discord.SelectOption(label=f'{items.ALL[key][0]} - {sell_price(key)} coins', value=key,
                                 emoji=discord.PartialEmoji(name=key, id=items.ALL[key][1]))
            for key in keys])

        async def callback(interaction):
            if shop.is_finished():
                await interaction.response.edit_message(content='The portal has closed.', view=None)
                return
            shop.note = shop.session.sell(select.values[0])
            await interaction.response.edit_message(content=shop.note, view=None)
            await shop.message.edit(embed=shop.embed(), view=shop)

        select.callback = callback
        self.add_item(select)


class Enemy(combat.Unit):
    def __init__(self, kind, name):
        self.kind = kind
        self.stats = ENEMIES[kind]
        super().__init__(name, self.stats['hp'])
        self.bonus = 0.0
        self.staggered = False

    def pick_move(self):
        ready = [move for move in self.stats['moves'] if not self.cooldowns.get(move)]
        if not ready:
            return None
        weights = [3 if 'damage' in self.stats['moves'][move] else 1 for move in ready]
        return random.choices(ready, weights=weights)[0]


class Fight:
    def __init__(self, enemies, player):
        self.enemies = enemies
        self.player = player

    def alive(self):
        return [enemy for enemy in self.enemies if enemy.hp > 0]

    def play_round(self, action, amount, target, use_equipment=False):
        log = []
        player = self.player
        if use_equipment or action == 'hellfire':
            player.activate(self.alive(), log)

        dealt, heal = 0, 0
        if action == 'fire':
            dealt, heal = player.shoot(amount, log, target.name)
        elif action == 'orbit':
            player.orbit(log)
        elif action == 'wait':
            log.append('You waited.')

        incoming = 0
        called = 0
        fighting = self.alive()
        for enemy in fighting:
            taken = dealt if enemy is target else 0
            move = None
            if enemy.staggered:
                enemy.staggered = False
                log.append(f'{enemy.name} is staggered.')
            else:
                move = enemy.pick_move()
                if move is None:
                    log.append(f'{enemy.name} is recharging.')

            spec = enemy.stats['moves'].get(move, {})
            recharge = spec.get('recharge', 0)
            if 'damage' in spec:
                attack = spec
                chance = attack['chance'] + enemy.bonus
                damage = sum(random.random() < chance for _ in range(attack['shots'])) * attack['damage']
                incoming += damage
                enemy.bonus = 0.0
                log.append(f'{enemy.name} used {move} for {damage} damage.')
            elif move == 'approach':
                enemy.bonus += spec['bonus']
                log.append(f'{enemy.name} approaches. Its next attack is +{enemy.bonus:.0%}.')
            elif move == 'guard':
                blocked = min(taken, spec['block'])
                if taken > spec['block']:
                    enemy.staggered = True
                taken -= blocked
                log.append(f'{enemy.name} guarded and blocked {blocked}.')
            elif move == 'call':
                beetles = sum(other.kind == 'beetle' for other in self.alive())
                if beetles + called < spec['max_beetles'] and random.random() < spec['chance']:
                    called += 1
                    log.append(f'{enemy.name} called for help, and it worked!')
                else:
                    log.append(f'{enemy.name} called for help. Nothing came.')

            enemy.hp = max(0, enemy.hp - taken)
            enemy.end_round(move, recharge, log)

        for _ in range(called):
            self.enemies.append(Enemy('beetle', f'Beetle {len(self.enemies) + 1}'))

        if action == 'guard':
            incoming = player.block(incoming, log)
        player.settle(incoming, heal, log)
        player.finish_round(action, log)
        return '\n'.join(log)


def spawn_enemies(kind=None):
    if kind not in ('elder', 'lemurians', 'lemurian', 'beetle'):
        number = random.random()
        kind = ('elder' if number < 0.05 else 'lemurians' if number < 0.35
        else 'lemurian' if number < 0.80 else 'beetle')
    if kind == 'elder':
        return [Enemy('elder', 'Elder Lemurian')]
    if kind == 'lemurians':
        return [Enemy('lemurian', 'Lemurian 1'), Enemy('lemurian', 'Lemurian 2')]
    if kind == 'lemurian':
        return [Enemy('lemurian', 'Lemurian')]
    return [Enemy('beetle', 'Beetle 1')]


class OwnerView(discord.ui.View):
    def __init__(self, owner, timeout=PROMPT_TIME):
        super().__init__(timeout=timeout)
        self.owner = owner
        self.choice = None
        self.interaction = None

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner.id:
            await interaction.response.send_message("This isn't your look around.", ephemeral=True)
            return False
        return True

    def add_choice(self, label, choice, style, emoji=None):
        button = discord.ui.Button(label=label, style=style, emoji=emoji)

        async def callback(interaction):
            if self.is_finished():
                return
            self.choice = choice
            self.interaction = interaction
            self.stop()
            await interaction.response.defer()

        button.callback = callback
        self.add_item(button)


class FightView(OwnerView):
    def __init__(self, owner, fight, target, use_equipment):
        super().__init__(owner)
        self.fight = fight
        self.target = target
        self.amount = 0
        self.use_equipment = use_equipment
        player = fight.player
        alive = fight.alive()
        if len(alive) > 1:
            select = discord.ui.Select(options=[
                discord.SelectOption(label=f'Target: {enemy.name} ({enemy.hp} HP)', value=str(index),
                                     default=enemy is target)
                for index, enemy in enumerate(alive)])

            async def pick(interaction):
                self.target = alive[int(select.values[0])]
                await interaction.response.defer()

            select.callback = pick
            self.add_item(select)
        if player.can('fire'):
            self.add_fire(player.throw_limit())
        if player.can('orbit'):
            self.add_choice('Orbit', 'orbit', discord.ButtonStyle.primary)
        if player.can('guard'):
            self.add_choice('Guard', 'guard', discord.ButtonStyle.secondary)
        if player.equipment_ready() and not use_equipment:
            self.add_equipment()
        if not player.has_move():
            self.add_choice('Wait', 'wait', discord.ButtonStyle.secondary)
        self.add_help()

    def add_help(self):
        button = discord.ui.Button(label='How to play', style=discord.ButtonStyle.secondary)

        async def callback(interaction):
            await interaction.response.send_message(FIGHT_RULES, ephemeral=True)

        button.callback = callback
        self.add_item(button)

    def add_fire(self, bombs):
        select = fire_select(bombs)

        async def callback(interaction):
            if self.is_finished():
                return
            self.choice = 'fire'
            self.amount = int(select.values[0])
            self.stop()
            await interaction.response.defer()

        select.callback = callback
        self.add_item(select)

    def add_equipment(self):
        key = self.fight.player.equipment
        name, emoji_id, _ = items.ALL[key]
        button = discord.ui.Button(label=name, style=discord.ButtonStyle.success,
                                   emoji=discord.PartialEmoji(name=key, id=emoji_id))

        async def callback(interaction):
            if self.is_finished():
                return
            if key == 'hellfire':
                self.choice = 'hellfire'
                self.stop()
                await interaction.response.defer()
                return
            self.use_equipment = True
            button.disabled = True
            await interaction.response.edit_message(view=self)
            await interaction.followup.send(f'{name} will activate with your move. Now pick one.', ephemeral=True)

        button.callback = callback
        self.add_item(button)


class ShopView(OwnerView):
    def __init__(self, owner, make_embed, session):
        super().__init__(owner, timeout=SHOP_TIME)
        self.session = session
        self.make_embed = make_embed
        self.stock = [items.random_lunar() for _ in range(SHOP_SLOTS)]
        self.sold = [False] * SHOP_SLOTS
        self.reroll_cost = REROLL_COST
        self.note = 'Welcome to the Bazaar Between Time.'
        self.pending = None
        self.build()

    def embed(self):
        lines = [f'{index + 1}. ~~{items.label(key)}~~ sold' if self.sold[index]
                 else f'{index + 1}. {items.label(key)} - {buy_price(key)} {economy.COIN}'
                 for index, key in enumerate(self.stock)]
        coins = self.session.coins()
        return self.make_embed(self.owner, 'Bazaar Between Time',
                               f'{self.note}\n\n' + '\n'.join(lines) + f'\n\nYou have {coins} {economy.COIN}')

    def build(self):
        self.clear_items()
        if self.pending is not None:
            replacing = self.session.would_replace(self.stock[self.pending])
            buy = discord.ui.Button(label='Replace' if replacing else 'Buy',
                                    style=discord.ButtonStyle.danger if replacing else discord.ButtonStyle.success)
            buy.callback = self.confirm
            self.add_item(buy)
            cancel = discord.ui.Button(label='Cancel', style=discord.ButtonStyle.secondary)
            cancel.callback = self.cancel
            self.add_item(cancel)
            return
        for index in range(SHOP_SLOTS):
            button = discord.ui.Button(label=f'Buy {index + 1}', style=discord.ButtonStyle.success,
                                       disabled=self.sold[index], row=0)
            button.callback = self.make_buy(index)
            self.add_item(button)
        reroll = discord.ui.Button(label=f'Reroll ({self.reroll_cost} coins)', style=discord.ButtonStyle.primary,
                                   disabled=all(self.sold), row=1)
        reroll.callback = self.reroll
        self.add_item(reroll)
        sell = discord.ui.Button(label='Sell', style=discord.ButtonStyle.danger, row=1)
        sell.callback = self.sell
        self.add_item(sell)
        leave = discord.ui.Button(label='Leave', style=discord.ButtonStyle.secondary, row=1)
        leave.callback = self.leave
        self.add_item(leave)

    async def refresh(self, interaction):
        self.build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    def purchase(self, index):
        if self.session.spend(buy_price(self.stock[index])):
            self.sold[index] = True
            self.note = self.session.give(self.stock[index])
        else:
            self.note = 'You cannot afford that.'

    def make_buy(self, index):
        async def callback(interaction):
            if not self.sold[index]:
                key = self.stock[index]
                price = buy_price(key)
                held = self.session.would_replace(key)
                if key in items.EQUIPMENT and self.session.held_equipment() == key:
                    self.note = f'You already hold {items.label(key)}.'
                elif not self.session.test and self.session.coins() < price:
                    self.note = 'You cannot afford that.'
                else:
                    self.pending = index
                    question = (f'You already hold {items.label(held)}. Replace it for {price} {economy.COIN}?'
                                if held else f'Buy it for {price} {economy.COIN}?')
                    self.note = f'{describe(key)}\n\n{question}'
            await self.refresh(interaction)

        return callback

    async def confirm(self, interaction):
        if self.pending is not None:
            index, self.pending = self.pending, None
            self.purchase(index)
        await self.refresh(interaction)

    async def cancel(self, interaction):
        self.pending = None
        self.note = 'You left it on the shelf.'
        await self.refresh(interaction)

    async def reroll(self, interaction):
        if self.session.spend(self.reroll_cost):
            self.reroll_cost *= 2
            self.stock = [name if self.sold[index] else items.random_lunar(exclude=name)
                          for index, name in enumerate(self.stock)]
            self.note = 'The pods shift.'
        else:
            self.note = 'You cannot afford a reroll.'
        await self.refresh(interaction)

    async def sell(self, interaction):
        keys = self.session.owned()
        if not keys:
            await interaction.response.send_message('You have nothing to sell.', ephemeral=True)
            return
        await interaction.response.send_message(view=SellView(self, keys), ephemeral=True)

    async def leave(self, interaction):
        self.choice = 'leave'
        self.stop()
        await interaction.response.defer()


def register_lookaround(bot, create_fancy_embed):
    test_code = os.getenv('TEST_CODE')

    def make_embed(author, title, content):
        return create_fancy_embed(author, discord.Color.dark_red(), title, content)

    async def update(message, step, **kwargs):
        log_steps.info('%s: %s - sending', message.id, step)
        edited = await message.edit(**kwargs)
        shown = edited.embeds[0].description if edited and edited.embeds else None
        log_steps.info('%s: %s - Discord now shows %r', message.id, step, str(shown)[:60])

    async def ask(ctx, message, title, text, buttons):
        view = OwnerView(ctx.author)
        for button in buttons:
            view.add_choice(*button)
        await update(message, f'{title} prompt', embed=make_embed(ctx.author, title, text), view=view)
        await view.wait()
        log_steps.info('%s: %s prompt - choice %s', message.id, title, view.choice)
        return view.choice

    async def finish(ctx, message, title, text):
        await update(message, f'{title} result', embed=make_embed(ctx.author, title, text), view=None)

    async def offer_item(ctx, message, session, title, intro, key):
        held = session.would_replace(key)
        question = f'You already hold {items.label(held)}. Replace it?' if held else 'Pick it up?'
        take = (('Replace', 'take', discord.ButtonStyle.danger) if held
                else ('Take', 'take', discord.ButtonStyle.success))
        answer = await ask(ctx, message, title, f'{intro}{describe(key)}\n\n{question}',
                           (take, ('Leave', 'leave', discord.ButtonStyle.secondary)))
        return session.give(key) if answer == 'take' else f'You left {items.label(key)} behind.'

    async def lunar_pod(ctx, message, session):
        choice = await ask(ctx, message, 'Lunar Pod', f'You found a lunar pod. Open it for {POD_COST} {economy.COIN}?',
                           (('Open', 'open', discord.ButtonStyle.success),
                            ('Leave it', 'leave', discord.ButtonStyle.secondary)))
        if choice != 'open':
            await finish(ctx, message, 'Lunar Pod', 'You left the pod alone.')
        elif not session.spend(POD_COST):
            await finish(ctx, message, 'Lunar Pod', f"You don't have {POD_COST} {economy.COIN}. The pod stays shut.")
        else:
            key = items.random_lunar()
            if key in items.EQUIPMENT and session.held_equipment() == key:
                await finish(ctx, message, 'Lunar Pod', f'You found {items.label(key)}, which you already hold.')
                return
            outcome = await offer_item(ctx, message, session, 'Lunar Pod', 'The pod holds:\n', key)
            await finish(ctx, message, 'Lunar Pod', outcome)

    async def blue_portal(ctx, message, session):
        choice = await ask(ctx, message, 'Blue Portal', 'A blue portal opens. Do you enter?',
                           (('Enter', 'enter', discord.ButtonStyle.primary),
                            ('Stay', 'stay', discord.ButtonStyle.secondary)))
        if choice != 'enter':
            await finish(ctx, message, 'Blue Portal', 'The portal fades away.')
            return
        view = ShopView(ctx.author, make_embed, session)
        view.message = message
        await update(message, 'Bazaar', embed=view.embed(), view=view)
        await view.wait()
        await finish(ctx, message, 'Bazaar Between Time', 'You return from the bazaar.')

    async def combat_encounter(ctx, message, session, kind):
        user_id = ctx.author.id
        player = combat.Player('You', economy.get_items(user_id), economy.get_equipment(user_id))
        fight = Fight(spawn_enemies(kind), player)
        first = fight.enemies[0]
        count = len(fight.enemies)
        found = f'{first.stats["emoji"]} ' * count + (f'{count} {first.stats["name"]}s' if count > 1
                                                      else first.stats['name'])
        choice = await ask(ctx, message, 'Enemy!', f'{found} appeared. Fight or run?',
                           (('Fight', 'fight', discord.ButtonStyle.danger),
                            ('Run', 'run', discord.ButtonStyle.secondary)))
        if choice != 'fight':
            await finish(ctx, message, 'Enemy!', 'You got away.')
            return

        log = 'Pick your move.'
        target = first
        forfeit = False
        while player.hp > 0 and fight.alive():
            if target.hp <= 0:
                target = fight.alive()[0]
            status = '\n'.join(f'{enemy.stats["emoji"]} **{enemy.name}**: ❤️ {enemy.hp}'
                               + (' | crippled' if enemy.cripple else '') + (' | burning' if enemy.burn else '')
                               for enemy in fight.alive())
            you = f'**You**: {player.health_text()}  |  {bomb_text(player.bombs)}'
            view = FightView(ctx.author, fight, target, False)
            await update(message, 'Fight round', embed=make_embed(ctx.author, 'Fight', f'{log}\n\n{status}\n\n{you}'),
                         view=view)
            await view.wait()
            if view.choice is None:
                forfeit = True
                break
            target = view.target
            log = fight.play_round(view.choice, view.amount, target, view.use_equipment)
            if player.totem_active and not session.test and economy.get_equipment(user_id) == 'totem':
                economy.set_equipment(user_id, None)

        if forfeit or player.hp <= 0:
            loss = fight.enemies[0].stats['loss']
            lost = economy.lose_coins(user_id, loss) if loss and not session.test else 0
            reason = 'You took too long.' if forfeit else log
            await finish(ctx, message, 'Defeat', f'{reason}\n\nYou lost {lost} {economy.COIN}')
            return

        prize = sum(enemy.stats['win'] for enemy in fight.enemies)
        prize = session.add(prize)
        result = f'{log}\n\nYou {"would win" if session.test else "won"} {prize} {economy.COIN}'
        if player.totem_active and combat.roll(combat.TOTEM_CHANCE, player.rerolls):
            key = items.random_lunar(passive_only=True)
            outcome = await offer_item(ctx, message, session, 'Victory', f'{result}\n\nThe totem rewards you:\n', key)
            result += f'\n{outcome}'
        await finish(ctx, message, 'Victory', result)

    @bot.command()
    async def lookaround(ctx, code: str = None, forced: str = None):
        test = code is not None
        if test and (not test_code or code != test_code):
            await ctx.send(embed=make_embed(ctx.author, 'Look Around', 'Wrong code.'))
            return
        if forced is not None and forced.lower() not in RESULTS:
            await ctx.send(embed=make_embed(ctx.author, 'Look Around', 'Results: ' + ', '.join(RESULTS)))
            return
        if ctx.author.id in busy_players:
            await ctx.send(embed=make_embed(ctx.author, 'Look Around', 'Finish your current game first.'))
            return
        if not test and economy.look_limit_enabled:
            allowed, reset = economy.use_timer(ctx.author.id, 'lookaround', LOOK_LIMIT, LOOK_WINDOW)
            if not allowed:
                await ctx.send(embed=make_embed(ctx.author, 'Look Around', f'You can look again <t:{reset}:R>.'))
                return

        busy_players.add(ctx.author.id)
        log_steps.info('look around started by %s (test=%s)', ctx.author, test)
        try:
            session = Session(ctx.author.id, test)
            message = await ctx.send(embed=make_embed(ctx.author, 'Look Around', 'You look around...'))
            await asyncio.sleep(LOOK_PAUSE)
            result = forced.lower() if forced else None
            if result is None:
                for _ in range(1 + session.rerolls):
                    number = random.random()
                    result = ('nothing' if number < 0.50 else 'coins' if number < 0.70 else 'enemy' if number < 0.85
                    else 'pod' if number < 0.95 else 'portal')
                    if result != 'nothing':
                        break

            log_steps.info('%s: rolled %s', message.id, result)
            if result == 'nothing':
                await finish(ctx, message, 'Look Around', 'You found nothing.')
            elif result == 'coins':
                found = random.randint(1, 3)
                found = session.add(found)
                verb = 'would find' if test else 'found'
                await finish(ctx, message, 'Look Around', f'You {verb} {found} {economy.COIN}')
            elif result == 'pod':
                await lunar_pod(ctx, message, session)
            elif result == 'portal':
                await blue_portal(ctx, message, session)
            else:
                await combat_encounter(ctx, message, session, result)
        except BaseException:
            log_steps.exception('look around by %s stopped', ctx.author)
            raise
        finally:
            busy_players.discard(ctx.author.id)
            log_steps.info('look around by %s ended', ctx.author)

    @bot.command()
    async def inventory(ctx):
        owned = '\n'.join(f'{items.label(key)} x{amount}'
                          for key, amount in economy.get_items(ctx.author.id).items()) or 'None'
        equipment = economy.get_equipment(ctx.author.id)
        text = (f'**Lunar Coins:** {economy.get_coins(ctx.author.id)} {economy.COIN}\n'
                f'**Equipment:** {items.label(equipment) if equipment else "None"}\n\n'
                f'**Items**\n{owned}')
        await ctx.send(embed=make_embed(ctx.author, 'Inventory', text))