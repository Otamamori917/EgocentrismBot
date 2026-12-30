import collections
import os
from typing import Final
import discord
from discord.ext import tasks
import economy
import replies

CLEAR_INTERVAL: Final[int] = 4 * 60
FRESH_TIME: Final[int] = 60

INTRO: Final[str] = (
    f'Play minigames, look around for loot and trade here. This channel is cleared every {CLEAR_INTERVAL // 60} '
    'minutes; games still being played are left alone.\n\n'
    f'**$lookaround** - Find {economy.COIN}, items, enemies and more\n'
    '**$duel @user** - Orbit Duel (ping me to play alone)\n'
    '**$quickdraw @user** - Quick Draw (ping me to play alone)\n'
    '**$inventory** - Your lunar coins, equipment, items and stats\n'
    '**$logbook** - What each item and enemy does\n'
    '**$trade @user** - Trade items, equipment and coins\n'
    '**$help** - Every command and your look around uses'
)

held: collections.Counter = collections.Counter()


def hold(message):
    if message is not None:
        held[message.id] += 1


def release(message):
    if message is not None:
        held[message.id] -= 1
        if held[message.id] <= 0:
            del held[message.id]


def window_ids():
    return {record.message.id for key, record in replies.last_replies.items()
            if key[2] in replies.WINDOWS and record.view and not record.view.is_finished()}


def register_clearing(bot):
    channel_ids = {int(i) for i in os.getenv('CLEARING_CHANNELS', '').split(',') if i.strip()}

    async def find_intro(channel):
        message_id = economy.get_intro(channel.id)
        if message_id is None:
            return None
        try:
            await channel.fetch_message(message_id)
        except discord.NotFound:
            return None
        return message_id

    async def sweep(channel):
        intro = await find_intro(channel)

        def removable(message):
            age = discord.utils.utcnow() - (message.edited_at or message.created_at)
            return not (message.id == intro or message.id in held or message.id in window_ids()
                        or age.total_seconds() < FRESH_TIME)

        await channel.purge(limit=None, check=removable)
        if intro is None:
            embed = discord.Embed(title=f'{economy.EGO} Welcome', description=INTRO, colour=discord.Color.dark_red())
            message = await channel.send(embed=embed)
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
        if channel_ids and not clear_channels.is_running():
            clear_channels.start()

    bot.add_listener(start_clearing, 'on_ready')
    return clear_channels