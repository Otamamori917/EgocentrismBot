import asyncio
import random
from typing import Final, Optional, Union
import discord
import combat
import economy
import items
from logbook import describe

CHALLENGE_TIME: Final[int] = 60
TURN_TIME: Final[int] = 60
EGO_REACTION: Final[tuple] = (0.6, 1.4)

DUEL_RULES: Final[str] = (
    f'**Orbit Duel**\n'
    f'Each player starts with {combat.BASE_HP} HP and {combat.START_BOMBS} bomb. Both pick a move in secret each turn.\n\n'
    f'**Fire** - Throw any number of your bombs. Each has a {combat.HIT_CHANCE:.0%} chance to hit for 1 damage.\n'
    f'**Orbit** - Gain {combat.ORBIT_GAIN} bombs, up to {combat.MAX_BOMBS}.\n'
    f'**Guard** - Block incoming damage. Each point blocked uses up one of your bombs.\n'
    f'**Equipment** - Use your lunar equipment.\n\n'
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
    return combat.Player(f'**{member.display_name}**', economy.get_items(member.id), economy.get_equipment(member.id))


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


class Fighter:
    def __init__(self, member, player):
        self.member = member
        self.player = player


def bomb_text(bombs):
    if not bombs:
        return 'no bombs'
    return '💣' * bombs if bombs <= 10 else f'💣 x{bombs}'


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
            text = round_view.choose(fighter.member.id, 'fire', int(select.values[0]))
            await interaction.response.edit_message(content=text, view=None)

        select.callback = callback
        self.add_item(select)


class RoundView(discord.ui.View):
    def __init__(self, fighters):
        super().__init__(timeout=TURN_TIME)
        self.fighters = {fighter.member.id: fighter for fighter in fighters}
        self.choices = {}
        self.pending = set()
        if all(fighter.player.has_move() for fighter in fighters):
            self.remove_item(self.wait_turn)

    async def interaction_check(self, interaction):
        if interaction.data.get('custom_id') == HELP_ID:
            return True
        if interaction.user.id not in self.fighters:
            await interaction.response.send_message("You're not in this duel.", ephemeral=True)
            return False
        if interaction.user.id in self.choices:
            await interaction.response.send_message('You already locked in.', ephemeral=True)
            return False
        return True

    def choose(self, user_id, action, amount=0):
        if self.is_finished() or user_id in self.choices:
            return 'Too late, that choice is locked.'
        self.choices[user_id] = (action, amount, user_id in self.pending)
        if len(self.choices) == len(self.fighters):
            self.stop()
        return 'Locked in.'

    async def pick(self, interaction, action):
        player = self.fighters[interaction.user.id].player
        if not player.can(action):
            await interaction.response.send_message("You can't do that right now.", ephemeral=True)
            return
        await interaction.response.send_message(self.choose(interaction.user.id, action), ephemeral=True)

    @discord.ui.button(label='Fire', style=discord.ButtonStyle.danger)
    async def fire(self, interaction, button):
        fighter = self.fighters[interaction.user.id]
        if not fighter.player.can('fire'):
            await interaction.response.send_message("You can't fire right now.", ephemeral=True)
            return
        await interaction.response.send_message('How many?', view=AmountView(self, fighter), ephemeral=True)

    @discord.ui.button(label='Orbit', style=discord.ButtonStyle.primary)
    async def orbit(self, interaction, button):
        await self.pick(interaction, 'orbit')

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
            await interaction.response.send_message(self.choose(user_id, 'hellfire'), ephemeral=True)
        else:
            self.pending.add(user_id)
            text = f'{items.label(player.equipment)} will activate with your move. Now pick one.'
            await interaction.response.send_message(text, ephemeral=True)

    @discord.ui.button(label='Wait', style=discord.ButtonStyle.secondary)
    async def wait_turn(self, interaction, button):
        if self.fighters[interaction.user.id].player.has_move():
            await interaction.response.send_message('You still have a move to make.', ephemeral=True)
            return
        await interaction.response.send_message(self.choose(interaction.user.id, 'wait'), ephemeral=True)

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
            await ctx.send(embed=game_embed(ctx.author, game_name, text))
            return None
        solo = opponent.id == bot.user.id
        if (opponent.bot and not solo) or opponent.id == ctx.author.id:
            await ctx.send(embed=game_embed(ctx.author, game_name, 'Challenge another person or me.'))
            return None
        if ctx.author.id in busy_players or opponent.id in busy_players:
            await ctx.send(embed=game_embed(ctx.author, game_name, 'One of you is already in a game.'))
            return None

        if solo:
            busy_players.add(ctx.author.id)
            try:
                return await ctx.send(embed=game_embed(ctx.author, game_name, 'You challenge me. Begin.'))
            except discord.HTTPException as error:
                print(f'Challenge failed: {error}')
                busy_players.discard(ctx.author.id)
                return None

        busy_players.update((ctx.author.id, opponent.id))
        view = ChallengeView(ctx.author, opponent, rules)
        message = None
        try:
            text = f'{opponent.mention}, **{ctx.author.display_name}** challenges you!'
            message = await ctx.send(embed=game_embed(ctx.author, game_name, text), view=view)
            await view.wait()
            if view.accepted:
                return message
            result = 'Challenge declined.' if view.accepted is False else 'Challenge expired.'
            await message.edit(embed=game_embed(ctx.author, game_name, result), view=None)
        except discord.HTTPException as error:
            print(f'Challenge failed: {error}')
        busy_players.difference_update((ctx.author.id, opponent.id))
        return None

    def totem_rewards(fighters, winner):
        rewards = []
        for fighter in fighters:
            player = fighter.player
            if player.totem_active and winner.member.id != bot.user.id and combat.roll(combat.TOTEM_CHANCE, player.rerolls):
                rewards.append(items.random_lunar(passive_only=True))
        return rewards

    async def offer_reward(ctx, winner, key):
        title = 'Totem of Sacrifice'
        view = TotemView(winner)
        text = f'{winner.mention}, the totem rewards you:\n{describe(key)}\n\nPick it up?'
        try:
            message = await ctx.send(embed=game_embed(winner, title, text), view=view)
            await view.wait()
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
        log = 'Choose in secret. Both moves are revealed together.'
        while True:
            status = '\n'.join(f'{f.player.name}: {f.player.health_text()}  |  {bomb_text(f.player.bombs)}'
                               for f in fighters)
            view = RoundView(fighters)
            for fighter, enemy in (fighters, fighters[::-1]):
                if fighter.member.id == bot.user.id:
                    view.choices[fighter.member.id] = ego_choice(fighter.player, enemy.player)
            await message.edit(embed=game_embed(ctx.author, f'Orbit Duel - Round {round_number}',
                                                f'{log}\n\n{status}'), view=view)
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
            log = combat.resolve_duel(players, {f.player: view.choices[f.member.id] for f in fighters})
            consume_totems(fighters)
            alive = [f for f in fighters if f.player.hp > 0]
            if len(alive) < len(fighters):
                winner = f'{alive[0].player.name} wins!' if alive else "It's a draw!"
                score = '\n'.join(f'{f.player.name}: {f.player.health_text()}' for f in fighters)
                result = f'{log}\n\n{score}\n\n{winner}'
                if alive:
                    loser = next(f for f in fighters if f is not alive[0])
                    result += payout('duel', alive[0].member, loser.member)
                    winner_member, rewards = alive[0].member, totem_rewards(fighters, alive[0])
                break
            round_number += 1
        await message.edit(embed=game_embed(ctx.author, 'Orbit Duel', result), view=None)
        for key in rewards:
            await offer_reward(ctx, winner_member, key)

    async def play_quickdraw(ctx, message, opponent):
        solo = opponent.id == bot.user.id
        view = QuickDrawView((ctx.author,) if solo else (ctx.author, opponent))
        await message.edit(embed=game_embed(ctx.author, 'Quick Draw',
                                            'Click when you see 💣. Click early and you lose.'), view=view)
        try:
            try:
                await asyncio.wait_for(view.done.wait(), timeout=random.uniform(3, 9))
            except asyncio.TimeoutError:
                view.go = True
                view.draw.label = 'DRAW!'
                view.draw.emoji = '💣'
                view.draw.style = discord.ButtonStyle.success
                await message.edit(embed=game_embed(ctx.author, 'Quick Draw', '💣 **NOW!** 💣'), view=view)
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
        await message.edit(embed=game_embed(ctx.author, 'Quick Draw', result), view=None)

    @bot.command()
    async def duel(ctx, opponent: Optional[Union[discord.Member, discord.User]] = None):
        if opponent is None and ctx.guild is None:
            opponent = bot.user
        message = await challenge(ctx, opponent, 'Orbit Duel', DUEL_RULES)
        if message is None:
            return
        try:
            await play_duel(ctx, message, (Fighter(ctx.author, load_player(ctx.author)),
                                           Fighter(opponent, load_player(opponent))))
        finally:
            busy_players.difference_update((ctx.author.id, opponent.id))

    @bot.command()
    async def quickdraw(ctx, opponent: Optional[Union[discord.Member, discord.User]] = None):
        if opponent is None and ctx.guild is None:
            opponent = bot.user
        message = await challenge(ctx, opponent, 'Quick Draw', QUICKDRAW_RULES)
        if message is None:
            return
        try:
            await play_quickdraw(ctx, message, opponent)
        finally:
            busy_players.difference_update((ctx.author.id, opponent.id))