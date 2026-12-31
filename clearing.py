import asyncio
import collections
import os
import time
from typing import Final
import discord
from discord.ext import commands, tasks
import economy
import replies

CLEAR_INTERVAL: Final[int] = 2 * 60
FRESH_TIME: Final[int] = 60
NOTICE_TIME: Final[int] = 10
COMMUNAL_WINDOW_TIME: Final[int] = 30
GAME_COMMANDS: Final[tuple] = ('lookaround', 'duel', 'quickdraw', 'trade', 'logbook')

INTRO: Final[str] = (
    f'Play minigames, look around for loot and trade here. This channel is cleared every {CLEAR_INTERVAL // 60} '
    'minutes; games still being played are left alone.\n\n'
    f'**`$lookaround`** - Find {economy.COIN}, items, enemies and more\n'
    '**`$duel @user`** - Orbit Duel (ping me to play alone)\n'
    '**`$quickdraw @user`** - Quick Draw (ping me to play alone)\n'
    '**`$inventory`** - Your lunar coins, equipment, items and stats\n'
    '**`$logbook`** - What each item and enemy does\n'
    '**`$trade @user`** - Trade items, equipment and coins\n'
    "**`$odds`** - to see all possible chances of `$lookaround`\n"
)

held: collections.Counter = collections.Counter()
games: dict = {}


def hold(message):
    if message is not None:
        held[message.id] += 1
        games[message.id] = asyncio.current_task()


def release(message):
    if message is not None:
        held[message.id] -= 1
        if held[message.id] <= 0:
            del held[message.id]
            games.pop(message.id, None)


def end_game(message_id):
    task = games.pop(message_id, None)
    if task and not task.done():
        print(f'Game message {message_id} was deleted, ending that game')
        task.cancel()


def window_ids():
    return {record.message.id for key, record in replies.last_replies.items()
            if key[2] in replies.WINDOWS and record.view and not record.view.is_finished()}


def intro_embed(next_clear):
    return discord.Embed(title=f'{economy.EGO} Welcome', description=f'{INTRO}\n\n**Next clear <t:{next_clear}:R>**',
                         colour=discord.Color.dark_red())


def look_status(user_id):
    from lookaround import LOOK_LIMIT, LOOK_WINDOW
    if not economy.look_limit_enabled:
        return 'You have unlimited look arounds.'
    looks_left, look_reset = economy.timer_status(user_id, 'lookaround', LOOK_LIMIT, LOOK_WINDOW)
    status = f'You have {looks_left}/{LOOK_LIMIT} look arounds left'
    if look_reset:
        status += f', refills <t:{look_reset}:R>'
    return status + '.'


class IntroView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label='My look arounds', style=discord.ButtonStyle.secondary, custom_id='ego:looks')
    async def looks(self, interaction, button):
        await interaction.response.send_message(look_status(interaction.user.id), ephemeral=True)


class CommunalChannel(commands.CheckFailure):
    pass


def channel_list(name):
    return {int(i) for i in os.getenv(name, '').split(',') if i.strip()}


def communal_channels():
    return channel_list('COMMUNAL_CHANNELS') - channel_list('CLEARING_CHANNELS')


def register_clearing(bot):
    channel_ids = channel_list('CLEARING_CHANNELS')
    communal_ids = communal_channels()
    view = None

    @bot.check
    async def not_communal(ctx):
        if ctx.channel.id not in communal_ids or ctx.command.name not in GAME_COMMANDS:
            return True
        places = ' or '.join(f'<#{channel_id}>' for channel_id in sorted(channel_ids)) or 'a clearing channel'
        embed = discord.Embed(description=f'{ctx.author.mention} this channel is for talking. Play in {places}.',
                              colour=discord.Color.dark_red())
        await ctx.send(embed=embed, delete_after=NOTICE_TIME)
        raise CommunalChannel()

    previous_error = bot.on_command_error

    async def on_command_error(ctx, error):
        if not isinstance(error, CommunalChannel):
            await previous_error(ctx, error)

    bot.on_command_error = on_command_error

    async def find_intro(channel):
        message_id = economy.get_intro(channel.id)
        if message_id is None:
            return None
        try:
            return await channel.fetch_message(message_id)
        except discord.NotFound:
            return None

    async def sweep(channel):
        next_clear = int(time.time()) + CLEAR_INTERVAL
        message = await find_intro(channel)
        intro = message.id if message else None
        if message:
            await message.edit(embed=intro_embed(next_clear), view=view)

        def removable(message):
            age = discord.utils.utcnow() - (message.edited_at or message.created_at)
            return not (message.id == intro or message.id in held or message.id in window_ids()
                        or age.total_seconds() < FRESH_TIME)

        await channel.purge(limit=None, check=removable)
        if intro is None:
            message = await channel.send(embed=intro_embed(next_clear), view=view)
            economy.set_intro(channel.id, message.id)

    @tasks.loop(seconds=CLEAR_INTERVAL)
    async def clear_channels():
        for channel_id in channel_ids:
            channel = bot.get_channel(channel_id)
            if channel is None:
                print(f'Channel {channel_id} not found, check CLEARING_CHANNELS')
                continue
            try:
                await sweep(channel)
            except discord.HTTPException as error:
                print(f'Could not clear channel {channel_id}: {error}')

    async def start_clearing():
        nonlocal view
        if view is None:
            view = IntroView()
            bot.add_view(view)
        if channel_ids and not clear_channels.is_running():
            clear_channels.start()

    async def message_deleted(payload):
        end_game(payload.message_id)

    async def messages_deleted(payload):
        for message_id in payload.message_ids:
            end_game(message_id)

    bot.add_listener(start_clearing, 'on_ready')
    bot.add_listener(message_deleted, 'on_raw_message_delete')
    bot.add_listener(messages_deleted, 'on_raw_bulk_message_delete')
    return clear_channels