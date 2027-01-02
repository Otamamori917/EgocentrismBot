import asyncio
import random
from typing import Final, Optional, Union
import discord
import battle
import clearing
import combat
import economy
import empact
import items
import safety
from battle import Enemy, bomb_text
from logbook import describe
from replies import attach, close_windows, reply

CHALLENGE_TIME: Final[int] = 60
TURN_TIME: Final[int] = 60
EGO_REACTION: Final[tuple] = (0.6, 1.4)
AUTO_PAUSE: Final[float] = 3
AUTO_ROUNDS: Final[int] = 60

DUEL_RULES: Final[str] = (
    f'**Orbit Duel**\n'
    f'Each player starts with {combat.BASE_HP} HP and {combat.START_BOMBS} bomb. Both pick a move in secret each turn.\n\n'
    f'**Fire** - Throw any number of your bombs. Each has a {combat.HIT_CHANCE:.0%} chance to hit for 1 damage.\n'
    f'**Orbit** - Gain {combat.ORBIT_GAIN} bombs, up to {combat.MAX_BOMBS}.\n'
    f'**Guard** - Block incoming damage. Each bomb blocks up to 1 damage and is used up. You need a bomb to guard. With Tithe of Glass, Guard raises your forcefield instead and costs no bombs.\n'
    f'**Equipment** - Use your lunar equipment.\n'
    f'**Wait** - Do nothing.\n'
    f'**Staggered** - If you can do nothing at all, your turn is skipped.\n\n'
    f'Your lunar items can change these numbers.\n'
    f'Get your opponent to 0 HP to win. You have {TURN_TIME} seconds to move or you forfeit.'
)
QUICKDRAW_RULES: Final[str] = (
    '**Quick Draw**\n'
    'Wait for the button to turn into 💣, then click it first.\n'
    'Click before then and you lose.'
)
HELP_ID: Final[str] = 'how_to_play'
WIN_COINS: Final[int] = 3
LOSS_COINS: Final[int] = 1
EGO_REWARD_LIMIT: Final[int] = 3

busy_players: set = set()


def load_player(member):
    return battle.load_unit(member.id, f'**{member.display_name}**', member.display_name)


class TotemView(discord.ui.View):
    def __init__(self, owner):
        super().__init__(timeout=TURN_TIME)
        self.owner = owner
        self.taken = False

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner.id:
            await interaction.response.send_message("This isn't your reward.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label='Take', style=discord.ButtonStyle.success)
    async def take(self, interaction, button):
        await interaction.response.defer()
        if not self.is_finished():
            self.taken = True
            self.stop()

    @discord.ui.button(label='Leave', style=discord.ButtonStyle.secondary)
    async def leave(self, interaction, button):
        await interaction.response.defer()
        self.stop()


def duel_report(fighters, log, fight, bombs=True):
    blocks = []
    for index, fighter in enumerate(fighters):
        player = fighter.player
        if index:
            blocks.append(battle.DIVIDER)
        for ally in player.side.units:
            if ally is not player and (ally.hp > 0 or ally in log.lines):
                blocks.append(fight.enemy_block(ally, log))
        name, ammo = player.name, f' | {bomb_text(player.bombs)}' if bombs else ''
        if isinstance(player, Enemy):
            name, ammo = f'{player.stats["emoji"]} {name}', ''
        blocks.append(fight.block_of(player, log, f'{name} ({player.health_text()}{ammo}{fight.tags(player)}):'))
    return '\n\n'.join(blocks)


class Fighter:
    def __init__(self, member, player):
        self.member = member
        self.player = player


def fire_select(bombs):
    amounts = list(range(1, bombs + 1)) if bombs <= 25 else list(range(1, 25)) + [bombs]
    return discord.ui.Select(placeholder='Fire how many bombs?',
                             options=[discord.SelectOption(label=f'Fire {n}', value=str(n), emoji='💣')
                                      for n in amounts])


def ego_choice(ego, enemy):
    can_finish = ego.bombs * ego.damage >= enemy.hp + enemy.shield
    weights = {
        'fire': ego.bombs * (4 if can_finish else 1),
        'orbit': ego.max_bombs - ego.bombs,
        'guard': min(ego.bombs, enemy.bombs),
    }
    options = [action for action in weights if ego.can(action) and weights[action] > 0]
    if not options:
        options = [action for action in weights if ego.can(action)]
        if not options:
            return 'wait', 0, False
        action = random.choice(options)
    else:
        action = random.choices(options, weights=[weights[name] for name in options])[0]
    if action != 'fire':
        return action, 0, False
    amount = ego.bombs if can_finish else random.randint((ego.bombs + 1) // 2, ego.bombs)
    return action, amount, False


def times_select(move, charges):
    name = move if move.isupper() else move.title()
    return discord.ui.Select(placeholder=f'{name} how many times?', options=[
        discord.SelectOption(label=f'{name} x{n}', value=str(n))
        for n in (range(1, charges + 1) if charges <= 25 else [*range(1, 25), charges])])


class ChallengeView(discord.ui.View):
    def __init__(self, challenger, opponent, rules):
        super().__init__(timeout=CHALLENGE_TIME)
        self.rules = rules
        self.challenger = challenger
        self.opponent = opponent
        self.accepted = None

    async def interaction_check(self, interaction):
        if interaction.data.get('custom_id') == HELP_ID:
            return True
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label='Accept', style=discord.ButtonStyle.success)
    async def accept(self, interaction, button):
        self.accepted = True
        await interaction.response.defer()
        self.stop()
        await close_windows(interaction.user.id, interaction.channel_id)

    @discord.ui.button(label='Decline', style=discord.ButtonStyle.danger)
    async def decline(self, interaction, button):
        self.accepted = False
        await interaction.response.defer()
        self.stop()

    @discord.ui.button(label='How to play', style=discord.ButtonStyle.secondary, custom_id=HELP_ID)
    async def how_to_play(self, interaction, button):
        await interaction.response.send_message(self.rules, ephemeral=True)


class AmountView(discord.ui.View):
    def __init__(self, round_view, fighter):
        super().__init__(timeout=TURN_TIME)
        select = fire_select(fighter.player.throw_limit())

        async def callback(interaction):
            round_view.choose(fighter.member.id, 'fire', int(select.values[0]))
            await interaction.response.defer()
            await interaction.delete_original_response()
            if not round_view.is_finished():
                await round_view.show_locked()

        select.callback = callback
        self.add_item(select)


class RoundView(discord.ui.View):
    def __init__(self, fighters):
        super().__init__(timeout=TURN_TIME)
        self.fighters = {fighter.member.id: fighter for fighter in fighters}
        self.choices = {}
        self.pending = set()
        self.targets = {}
        for fighter in fighters:
            player = fighter.player
            if player.hp <= 0 or player.staggered() or player.dazed:
                self.choices[fighter.member.id] = ('stagger', 0, False, None)
        players = [fighter.player for fighter in fighters]
        morphs = [player for player in players if isinstance(player, Enemy)]
        if len(morphs) == len(players):
            for button in (self.fire, self.orbit, self.guard):
                self.remove_item(button)
        if morphs:
            self.add_button('Moves', discord.ButtonStyle.primary, self.moves)
        if any(player.count('gland') for player in players):
            self.add_button("Queen's Gland", discord.ButtonStyle.success, self.gland)
        if any(player.side and len(player.side.alive()) > 1 for player in players):
            self.add_button('Target', discord.ButtonStyle.secondary, self.aim)

    def add_button(self, label, style, callback):
        button = discord.ui.Button(label=label, style=style)
        button.callback = callback
        self.add_item(button)

    async def moves(self, interaction):
        player = self.fighters[interaction.user.id].player
        if not isinstance(player, Enemy):
            await interaction.response.send_message('Use Fire, Orbit or Guard.', ephemeral=True)
            return
        ready = player.usable()
        if not ready:
            await interaction.response.send_message('Nothing is ready, press Wait.', ephemeral=True)
            return
        options = []
        for move in ready:
            name = move if move.isupper() else move.title()
            charged = player.count('convergence') and move == player.secondary_action() and not player.barrage
            most = player.charges() if charged else 1
            room = 26 - len(ready)
            for times in (range(1, most + 1) if most <= room else [*range(1, room), most]):
                label = f'{name} x{times}' if charged else name
                options.append(discord.SelectOption(label=label, value=f'{times}:{move}'))
        select = discord.ui.Select(placeholder='Use which move?', options=options)

        async def callback(chosen):
            times, move = select.values[0].split(':', 1)
            self.choose(chosen.user.id, move, int(times))
            await chosen.response.defer()
            await chosen.delete_original_response()
            if not self.is_finished():
                await self.show_locked()

        select.callback = callback
        view = discord.ui.View(timeout=TURN_TIME)
        view.add_item(select)
        await interaction.response.send_message(view=view, ephemeral=True)

    async def gland(self, interaction):
        player = self.fighters[interaction.user.id].player
        if not player.can_summon():
            await interaction.response.send_message("You can't summon right now.", ephemeral=True)
            return
        await self.lock(interaction, 'summon')

    async def aim(self, interaction):
        player = self.fighters[interaction.user.id].player
        foes = player.side.other.alive()
        if len(foes) < 2:
            await interaction.response.send_message('There is only one target.', ephemeral=True)
            return
        select = discord.ui.Select(placeholder='Attack who?', options=[
            discord.SelectOption(label=f'{foe.name.strip("*")} ({foe.health_percent()})', value=str(index))
            for index, foe in enumerate(foes)])

        async def callback(chosen):
            self.targets[chosen.user.id] = foes[int(select.values[0])]
            await chosen.response.defer()
            await chosen.delete_original_response()

        select.callback = callback
        view = discord.ui.View(timeout=TURN_TIME)
        view.add_item(select)
        await interaction.response.send_message(view=view, ephemeral=True)

    async def interaction_check(self, interaction):
        if interaction.data.get('custom_id') == HELP_ID:
            return True
        if interaction.user.id not in self.fighters:
            await interaction.response.send_message("You're not in this duel.", ephemeral=True)
            return False
        if interaction.user.id in self.choices:
            await interaction.response.defer()
            return False
        return True

    def choose(self, user_id, action, amount=0):
        if self.is_finished() or user_id in self.choices:
            return 'Too late, that choice is locked.'
        self.choices[user_id] = (action, amount, user_id in self.pending, self.targets.get(user_id))
        if len(self.choices) == len(self.fighters):
            self.stop()
        return 'Locked in.'

    async def lock(self, interaction, action):
        self.choose(interaction.user.id, action)
        if self.is_finished():
            await interaction.response.defer()
            return
        await interaction.response.edit_message(embed=self.locked_embed())

    def locked_embed(self):
        embed = self.embed.copy()
        names = ', '.join(self.fighters[user_id].member.display_name for user_id in self.choices)
        embed.set_footer(text=f'✅ Locked in: {names}')
        return embed

    async def show_locked(self):
        await self.message.edit(embed=self.locked_embed())

    async def pick(self, interaction, action):
        player = self.fighters[interaction.user.id].player
        if isinstance(player, Enemy):
            await interaction.response.send_message("You're playing a monster, use Moves.", ephemeral=True)
            return
        if not player.can(action):
            await interaction.response.send_message("You can't do that right now.", ephemeral=True)
            return
        await self.lock(interaction, action)

    @discord.ui.button(label='Fire', style=discord.ButtonStyle.danger)
    async def fire(self, interaction, button):
        fighter = self.fighters[interaction.user.id]
        if isinstance(fighter.player, Enemy):
            await interaction.response.send_message("You're playing a monster, use Moves.", ephemeral=True)
            return
        if not fighter.player.can('fire'):
            await interaction.response.send_message("You can't fire right now.", ephemeral=True)
            return
        await interaction.response.send_message('How many?', view=AmountView(self, fighter), ephemeral=True)

    @discord.ui.button(label='Orbit', style=discord.ButtonStyle.primary)
    async def orbit(self, interaction, button):
        player = self.fighters[interaction.user.id].player
        if (isinstance(player, Enemy) or not player.count('convergence') or player.charges() < 2
                or not player.can('orbit')):
            await self.pick(interaction, 'orbit')
            return
        select = times_select('orbit', player.charges())

        async def callback(chosen):
            self.choose(chosen.user.id, 'orbit', int(select.values[0]))
            await chosen.response.defer()
            await chosen.delete_original_response()
            if not self.is_finished():
                await self.show_locked()

        select.callback = callback
        view = discord.ui.View(timeout=TURN_TIME)
        view.add_item(select)
        await interaction.response.send_message(view=view, ephemeral=True)

    @discord.ui.button(label='Guard', style=discord.ButtonStyle.secondary)
    async def guard(self, interaction, button):
        await self.pick(interaction, 'guard')

    @discord.ui.button(label='Equipment', style=discord.ButtonStyle.success)
    async def equipment(self, interaction, button):
        user_id = interaction.user.id
        player = self.fighters[user_id].player
        if not player.equipment_ready():
            await interaction.response.send_message('You have no equipment ready.', ephemeral=True)
        elif player.equipment == 'hellfire':
            await self.lock(interaction, 'hellfire')
        else:
            self.pending.add(user_id)
            text = f'{items.label(player.equipment)} will activate with your move. Now pick one.'
            await interaction.response.send_message(text, ephemeral=True)

    @discord.ui.button(label='Wait', style=discord.ButtonStyle.secondary)
    async def wait_turn(self, interaction, button):
        player = self.fighters[interaction.user.id].player
        if isinstance(player, Enemy) and player.committed():
            await interaction.response.send_message("You're mid-attack, use Moves.", ephemeral=True)
            return
        await self.lock(interaction, 'wait')

    @discord.ui.button(label='How to play', style=discord.ButtonStyle.secondary, custom_id=HELP_ID)
    async def how_to_play(self, interaction, button):
        await interaction.response.send_message(DUEL_RULES, ephemeral=True)


class QuickDrawView(discord.ui.View):
    def __init__(self, players):
        super().__init__(timeout=None)
        self.players = {player.id: player for player in players}
        self.go = False
        self.clicker = None
        self.early = False
        self.done = asyncio.Event()

    async def interaction_check(self, interaction):
        if interaction.user.id not in self.players:
            await interaction.response.send_message("You're not in this draw.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label='Wait...', style=discord.ButtonStyle.secondary)
    async def draw(self, interaction, button):
        await interaction.response.defer()
        if self.clicker is None:
            self.clicker = self.players[interaction.user.id]
            self.early = not self.go
            self.done.set()


def register_games(bot, create_fancy_embed):
    def game_embed(author, title, content):
        return create_fancy_embed(author, discord.Color.dark_red(), title, content)

    def payout(game, winner, loser):
        if winner.id == bot.user.id:
            return ''
        if loser.id == bot.user.id:
            allowed, reset = economy.use_timer(winner.id, f'reward_{game}', EGO_REWARD_LIMIT)
            if not allowed:
                return f'\nNo more {economy.COIN} from Ego here until <t:{reset}:R>.'
            earned = economy.earn_coins(winner.id, WIN_COINS)
            return f'\n**{winner.display_name}** earned {earned} {economy.COIN}'
        earned = economy.earn_coins(winner.id, WIN_COINS)
        lost = economy.lose_coins(loser.id, LOSS_COINS)
        return (f'\n**{winner.display_name}** earned {earned} {economy.COIN}'
                f'\n**{loser.display_name}** lost {lost} {economy.COIN}')

    async def challenge(ctx, opponent, game_name, rules):
        if opponent is None or (ctx.guild is None and opponent.id != bot.user.id):
            text = f'Use `${ctx.command.name} @user` in a server, or `${ctx.command.name}` in my DMs.'
            await reply(ctx, game_embed(ctx.author, game_name, text), notice=True)
            return None
        solo = opponent.id == bot.user.id
        if (opponent.bot and not solo) or opponent.id == ctx.author.id:
            await reply(ctx, game_embed(ctx.author, game_name, 'Challenge another person or me.'), notice=True)
            return None
        if ctx.author.id in busy_players or opponent.id in busy_players:
            await reply(ctx, game_embed(ctx.author, game_name, 'One of you is already in a game.'), notice=True)
            return None

        if solo:
            busy_players.add(ctx.author.id)
            try:
                return await reply(ctx, game_embed(ctx.author, game_name, 'You challenge me. Begin.'))
            except discord.HTTPException as error:
                print(f'Challenge failed: {error}')
                busy_players.discard(ctx.author.id)
                return None

        busy_players.update((ctx.author.id, opponent.id))
        view = ChallengeView(ctx.author, opponent, rules)
        message = None
        try:
            text = f'{opponent.mention}, **{ctx.author.display_name}** challenges you!'
            message = await reply(ctx, game_embed(ctx.author, game_name, text), view)
            clearing.hold(message)
            try:
                await view.wait()
            finally:
                clearing.release(message)
            if view.accepted:
                return message
            result = 'Challenge declined.' if view.accepted is False else 'Challenge expired.'
            await safety.edit(message, embed=game_embed(ctx.author, game_name, result), view=None)
        except discord.HTTPException as error:
            print(f'Challenge failed: {error}')
        except asyncio.CancelledError:
            busy_players.difference_update((ctx.author.id, opponent.id))
            raise
        busy_players.difference_update((ctx.author.id, opponent.id))
        return None

    def totem_rewards(fighters, winner):
        rewards = []
        for fighter in fighters:
            player = fighter.player
            if player.totem_active and winner.member.id != bot.user.id and combat.roll(player.chance(combat.TOTEM_CHANCE), player.rerolls):
                rewards.append(items.random_lunar(passive_only=True))
        return rewards

    async def offer_reward(ctx, winner, key):
        title = 'Totem of Sacrifice'
        if economy.at_limit(winner.id, key):
            message = await ctx.send(embed=game_embed(winner, title, economy.limit_text(key)))
            attach(ctx, message)
            return
        view = TotemView(winner)
        text = f'{winner.mention}, the totem rewards you:\n{describe(key)}\n\nPick it up?'
        try:
            message = await ctx.send(embed=game_embed(winner, title, text), view=view)
            attach(ctx, message)
            clearing.hold(message)
            try:
                await view.wait()
            finally:
                clearing.release(message)
            outcome = economy.give_lunar(winner.id, key) if view.taken else f'You left {items.label(key)} behind.'
            await message.edit(embed=game_embed(winner, title, outcome), view=None)
        except discord.HTTPException as error:
            print(f'Totem reward failed: {error}')

    def consume_totems(fighters):
        for fighter in fighters:
            if fighter.player.totem_active and economy.get_equipment(fighter.member.id) == 'totem':
                economy.set_equipment(fighter.member.id, None)

    async def play_duel(ctx, message, fighters):
        round_number = 1
        winner_member, rewards = None, []
        log, intro = combat.BattleLog(), 'Choose in secret. Both moves are revealed together.\n\n'
        sides = []
        for fighter, enemy in (fighters, fighters[::-1]):
            power = empact.score(enemy.member.id)
            sides.append(battle.ally_side(fighter.player, empact.cave_power(power), empact.tier(power)))
        fight = battle.Battle(*sides)
        automatic = 0
        while True:
            view = RoundView(fighters)
            out = all(fighter.member.id in view.choices for fighter in fighters if fighter.member.id != bot.user.id)
            for fighter, enemy in (fighters, fighters[::-1]):
                if fighter.member.id == bot.user.id and fighter.member.id not in view.choices:
                    view.choices[fighter.member.id] = (*ego_choice(fighter.player, enemy.player), None)
            view.embed = game_embed(ctx.author, f'Orbit Duel - Round {round_number}',
                                    intro + duel_report(fighters, log, fight))
            view.message = message
            await safety.edit(message, embed=view.embed, view=view)
            if len(view.choices) == len(fighters):
                view.stop()
                if out:
                    automatic += 1
                    await asyncio.sleep(AUTO_PAUSE)
                    if automatic > AUTO_ROUNDS:
                        result = "The duel dragged on too long. It's a draw!"
                        break
            await view.wait()
            if len(view.choices) < len(fighters):
                ready = [f for f in fighters if f.member.id in view.choices]
                if ready:
                    loser = next(f for f in fighters if f is not ready[0])
                    result = f'{ready[0].player.name} wins by forfeit!'
                    result += payout('duel', ready[0].member, loser.member)
                    winner_member, rewards = ready[0].member, totem_rewards(fighters, ready[0])
                else:
                    result = 'Duel cancelled.'
                break
            players = [f.player for f in fighters]
            log = combat.resolve_duel(players, {f.player: view.choices[f.member.id] for f in fighters}, fight)
            intro = ''
            consume_totems(fighters)
            alive = [f for f in fighters if f.player.side.standing()]
            if fight.over():
                winner = f'{alive[0].player.name} wins!' if alive else "It's a draw!"
                result = f'{duel_report(fighters, log, fight, bombs=False)}\n\n{winner}'
                if alive:
                    loser = next(f for f in fighters if f is not alive[0])
                    result += payout('duel', alive[0].member, loser.member)
                    winner_member, rewards = alive[0].member, totem_rewards(fighters, alive[0])
                break
            round_number += 1
        await safety.edit(message, embed=game_embed(ctx.author, 'Orbit Duel', result), view=None)
        for key in rewards:
            await offer_reward(ctx, winner_member, key)

    async def play_quickdraw(ctx, message, opponent):
        solo = opponent.id == bot.user.id
        view = QuickDrawView((ctx.author,) if solo else (ctx.author, opponent))
        await safety.edit(message, embed=game_embed(ctx.author, 'Quick Draw',
                                            'Click when you see 💣. Click early and you lose.'), view=view)
        try:
            try:
                await asyncio.wait_for(view.done.wait(), timeout=random.uniform(3, 9))
            except asyncio.TimeoutError:
                view.go = True
                view.draw.label = 'DRAW!'
                view.draw.emoji = '💣'
                view.draw.style = discord.ButtonStyle.success
                await safety.edit(message, embed=game_embed(ctx.author, 'Quick Draw', '💣 **NOW!** 💣'), view=view)
                try:
                    wait_time = random.uniform(*EGO_REACTION) if solo else 15
                    await asyncio.wait_for(view.done.wait(), timeout=wait_time)
                except asyncio.TimeoutError:
                    pass
        finally:
            view.stop()

        if view.clicker is None:
            result = f'**{opponent.display_name}** was faster and wins!' if solo else 'Nobody drew.'
        elif view.early:
            winner = opponent if view.clicker.id == ctx.author.id else ctx.author
            result = f'**{view.clicker.display_name}** drew too early. **{winner.display_name}** wins!'
            result += payout('quickdraw', winner, view.clicker)
        else:
            result = f'**{view.clicker.display_name}** was fastest and wins!'
            loser = opponent if view.clicker.id == ctx.author.id else ctx.author
            result += payout('quickdraw', view.clicker, loser)
        await safety.edit(message, embed=game_embed(ctx.author, 'Quick Draw', result), view=None)

    @bot.command()
    async def duel(ctx, opponent: Optional[Union[discord.Member, discord.User]] = None):
        if opponent is None and ctx.guild is None:
            opponent = bot.user
        message = await challenge(ctx, opponent, 'Orbit Duel', DUEL_RULES)
        if message is None:
            return
        clearing.hold(message)
        try:
            await play_duel(ctx, message, (Fighter(ctx.author, load_player(ctx.author)),
                                           Fighter(opponent, load_player(opponent))))
        except discord.NotFound:
            print('A game message was deleted, ending that game')
        except (discord.HTTPException, *safety.FLAKY):
            await safety.give_up(ctx, message)
            raise
        finally:
            clearing.release(message)
            busy_players.difference_update((ctx.author.id, opponent.id))

    @bot.command()
    async def quickdraw(ctx, opponent: Optional[Union[discord.Member, discord.User]] = None):
        if opponent is None and ctx.guild is None:
            opponent = bot.user
        message = await challenge(ctx, opponent, 'Quick Draw', QUICKDRAW_RULES)
        if message is None:
            return
        clearing.hold(message)
        try:
            await play_quickdraw(ctx, message, opponent)
        except discord.NotFound:
            print('A game message was deleted, ending that game')
        except (discord.HTTPException, *safety.FLAKY):
            await safety.give_up(ctx, message)
            raise
        finally:
            clearing.release(message)
            busy_players.difference_update((ctx.author.id, opponent.id))
