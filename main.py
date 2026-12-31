from typing import Final
from datetime import timedelta
import asyncio
import json
import os
import re
import time
import unicodedata
from dotenv import load_dotenv
from discord import Intents
from discord.ext import commands, tasks
import discord
import random
import economy
from admin import register_admin
from clearing import register_clearing
from games import register_games
from replies import register_windows, reply
from logbook import register_logbook
from trade import register_trade
from lookaround import register_lookaround, LOOK_LIMIT, LOOK_WINDOW

load_dotenv()
TOKEN: Final[str] = os.getenv('DISCORD_TOKEN')
OWNER_IDS: Final[set[int]] = {int(user_id) for user_id in os.getenv('OWNER_IDS').split(',')}
CHANNEL_IDS: Final[set[int]] = {int(i) for i in os.getenv('CHANNEL_IDS', '').split(',') if i.strip()}
IGNORED_IDS: Final[set[int]] = {int(i) for i in os.getenv('IGNORED_IDS', '').split(',') if i.strip()}
MOD_CHANNEL_ID: Final[int] = int(os.getenv('MOD_CHANNEL_ID'))

SLUR_FILE: Final[str] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'slurs.json')
LEET: Final[dict] = str.maketrans('013457@$!', 'oieastasi')
MASKED_LINK: Final[re.Pattern] = re.compile(r'\[([^\]]*)\]\(<?https?://[^)]*\)', re.IGNORECASE)
LINK: Final[re.Pattern] = re.compile(r'<?(?:https?://|www\.|discord\.gg/)\S+', re.IGNORECASE)
LOOKBACK: Final[int] = 50
LOOKBACK_GAP: Final[float] = 5.0
COMMAND_DELETE_DELAY: Final[float] = 1.0
ASSIMILATE_COOLDOWN: Final[float] = 60.0
SLUR_MAX_AGE: Final[timedelta] = timedelta(days=1)

conversion_delay: float = 2.0
copy_attachments: bool = True
queue: asyncio.Queue = asyncio.Queue()
queued_ids: set = set()
converted_ids: dict = {}

intents: Intents = Intents.default()
intents.message_content = True  # NOQA
intents.members = True  # NOQA
bot = commands.Bot(intents=intents, command_prefix='$', help_command=None)


def load_slurs():
    with open(SLUR_FILE, encoding='utf-8') as file:
        words = [word.strip().lower() for word in json.load(file) if word.strip()]
    return [(word, re.compile(r'(?<![a-z])' + ''.join(re.escape(char) + '+' for char in word) + r'(?:e?s+)?(?![a-z])'))
            for word in words]


SLURS: Final[list] = load_slurs()


def find_slurs(text):
    text = unicodedata.normalize('NFKD', text.lower())
    text = ''.join(char for char in text if unicodedata.category(char) not in ('Mn', 'Cf'))
    versions = (text, text.translate(LEET))
    return [word for word, pattern in SLURS if any(pattern.search(version) for version in versions)]


def has_slur(text):
    return bool(find_slurs(text))


def is_too_old(message):
    return discord.utils.utcnow() - (message.edited_at or message.created_at) > SLUR_MAX_AGE


def strip_links(text):
    text = MASKED_LINK.sub(r'\1', text)
    return LINK.sub('', text).strip()


def create_fancy_embed(author, color, title, content):
    embed = discord.Embed()
    embed.set_author(name=f'Initiated by {author.name}')
    embed.title = title
    embed.description = content
    embed.colour = color
    return embed


def is_allowed(author):
    is_admin = isinstance(author, discord.Member) and author.guild_permissions.administrator
    return author.id in OWNER_IDS or is_admin


async def reply_embed(ctx, content, title=''):
    embed = create_fancy_embed(ctx.author, discord.Color.dark_red(), title, content)
    await ctx.send(embed=embed)


async def report(message):
    channel = bot.get_channel(MOD_CHANNEL_ID)
    if channel is None:
        print('Moderation channel not found, check MOD_CHANNEL_ID')
        return
    embed = create_fancy_embed(message.author, discord.Color.dark_red(), 'Slur blocked',
                               discord.utils.format_dt(message.created_at, 'F'))
    for start in range(0, len(message.content), 1024):
        name = 'Message:' if start == 0 else '\u200b'
        embed.add_field(name=name, value=message.content[start:start + 1024], inline=False)
    embed.add_field(name='Offender', value=f'{message.author.mention} (`{message.author.id}`)', inline=False)
    embed.add_field(name='Word', value=', '.join(find_slurs(message.content))[:1024], inline=False)
    try:
        await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as error:
        print(f'Could not send the report: {error}')


async def punish(message):
    try:
        await message.delete()
    except discord.NotFound:
        return
    except discord.Forbidden:
        print(f'Missing permission to delete message {message.id}')
        return
    await report(message)


async def convert(message):
    if has_slur(message.content):
        if not is_too_old(message):
            await punish(message)
        return

    if message.content.startswith(bot.command_prefix):
        await message.delete()
        return

    if message.author.id in IGNORED_IDS:
        return

    files = []
    content = message.content
    if copy_attachments:
        files = [await attachment.to_file(spoiler=attachment.is_spoiler())
                 for attachment in message.attachments
                 if attachment.size <= message.guild.filesize_limit]
    else:
        content = strip_links(content)

    await message.delete()

    chunks = [content[i:i + 2000] for i in range(0, len(content), 2000)] or ['']
    no_pings = discord.AllowedMentions.none()
    reference = None
    if message.type == discord.MessageType.reply and message.reference:
        target_id = converted_ids.get(message.reference.message_id, message.reference.message_id)
        reference = discord.MessageReference(message_id=target_id, channel_id=message.channel.id,
                                             fail_if_not_exists=False)

    for index, chunk in enumerate(chunks):
        chunk_files = files if index == len(chunks) - 1 else []
        if not chunk and not chunk_files:
            continue
        sent = await message.channel.send(chunk, files=chunk_files, allowed_mentions=no_pings,
                                          reference=reference if index == 0 else None)
        if index == 0:
            converted_ids[message.id] = sent.id


async def add_to_queue(message):
    if message.author.bot or message.channel.id not in CHANNEL_IDS:
        return
    if message.type not in (discord.MessageType.default, discord.MessageType.reply):
        return
    if has_slur(message.content):
        if not is_too_old(message):
            await punish(message)
        return
    if message.author.id in IGNORED_IDS and not message.content.startswith(bot.command_prefix):
        return
    if message.id in queued_ids:
        return
    queued_ids.add(message.id)
    queue.put_nowait((message.channel.id, message.id))


async def consume_history():
    for channel_id in CHANNEL_IDS:
        channel = bot.get_channel(channel_id)
        if channel is None:
            print(f'Channel {channel_id} not found, check CHANNEL_IDS')
            continue
        try:
            messages = [message async for message in channel.history(limit=LOOKBACK)]
        except discord.HTTPException as error:
            print(f'Could not read channel history: {error}')
            continue
        for message in reversed(messages):
            try:
                await add_to_queue(message)
            except discord.HTTPException as error:
                print(f'Could not check message {message.id}: {error}')


@tasks.loop()
async def lookback():
    await consume_history()
    await asyncio.sleep(LOOKBACK_GAP + conversion_delay)


@tasks.loop()
async def convert_queue():
    channel_id, message_id = await queue.get()
    try:
        await asyncio.sleep(conversion_delay)
        message = await bot.get_channel(channel_id).fetch_message(message_id)
        await convert(message)
    except discord.NotFound:
        pass
    except discord.HTTPException as error:
        print(f'Could not convert message {message_id}: {error}')
    finally:
        queued_ids.discard(message_id)


@bot.listen('on_message')
async def queue_new_message(message):
    await add_to_queue(message)


@bot.listen('on_raw_message_edit')
async def check_edit(payload):
    if payload.channel_id not in CHANNEL_IDS:
        return
    try:
        message = await bot.get_channel(payload.channel_id).fetch_message(payload.message_id)
    except discord.NotFound:
        return
    if not message.author.bot and has_slur(message.content) and not is_too_old(message):
        await punish(message)


@bot.listen('on_command')
async def delete_command(ctx):
    if ctx.guild is None:
        return
    if ctx.channel.id in CHANNEL_IDS and has_slur(ctx.message.content):
        return
    await ctx.message.delete(delay=COMMAND_DELETE_DELAY)


@bot.command()
@commands.cooldown(1, ASSIMILATE_COOLDOWN, commands.BucketType.user)
async def assimilate(ctx):
    reference = ctx.message.reference
    if ctx.guild is None or reference is None:
        return
    permissions = ctx.channel.permissions_for(ctx.guild.me)
    if not (permissions.manage_messages and permissions.send_messages):
        return
    try:
        target = await ctx.channel.fetch_message(reference.message_id)
        if target.author.bot or target.author.id in IGNORED_IDS:
            return
        if target.type not in (discord.MessageType.default, discord.MessageType.reply):
            return
        if has_slur(target.content):
            if not is_too_old(target):
                await punish(target)
            return
        await convert(target)
    except discord.NotFound:
        pass
    except discord.HTTPException as error:
        print(f'Could not assimilate message {reference.message_id}: {error}')


@assimilate.error
async def assimilate_error(ctx, error):
    if not isinstance(error, commands.CommandOnCooldown):
        print(f'Assimilate failed: {error}')


@bot.command(name='help')
async def show_help(ctx):
    looks_left, look_reset = economy.timer_status(ctx.author.id, 'lookaround', LOOK_LIMIT, LOOK_WINDOW)
    look_status = f'{looks_left}/{LOOK_LIMIT} uses left'
    if look_reset:
        look_status += f', refills <t:{look_reset}:R>'
    if not economy.look_limit_enabled:
        look_status = 'unlimited uses'
    wait = assimilate.get_cooldown_retry_after(ctx)
    assimilate_status = f'ready <t:{int(time.time() + wait) + 1}:R>' if wait else 'ready now'
    content = ("**$help** - Shows this list\n"
               "**$duel @user** - Orbit Duel\n"
               "**$quickdraw @user** - Quick Draw\n"
               f"**$assimilate** - Reply to a message to assimilate it ({assimilate_status})\n"
               f"**$lookaround** - Look around ({look_status})\n"
               "**$inventory** - Your lunar coins, equipment and items\n"
               "**$logbook** - What each item does\n"
               "**$odds** - All look around odds\n"
               "**$trade @user** - Trade items, equipment and coins\n\n"
               "**Admin only**\n"
               f"**$delay <seconds>** - Time before a message is converted (now {conversion_delay:g}s)\n"
               #"**$attachments** - Toggles copying attachments and links "
               #f"(now {'on' if copy_attachments else 'off'})\n"
               "**$shutdown** - Turns the bot off\n\n"
               "**Owner only**\n"
               "**$give @user <coins or item> <amount>**\n"
               "**$peek @user** - See someone's inventory\n"
               "**$playas <monster or ego> @user** - Fight as a monster\n"
               "**$take @user <coins or item> <amount>**\n"
               "**$restock @user** - Refill look around uses\n"
               "**$wipe @user** - Erase a player's coins, items and timers\n"
               f"**$looklimit** - Toggles the look around limit (now {'on' if economy.look_limit_enabled else 'off'})")
    await reply(ctx, create_fancy_embed(ctx.author, discord.Color.dark_red(), 'Commands', content))


@bot.command()
async def delay(ctx, seconds: float):
    global conversion_delay
    if not is_allowed(ctx.author):
        await reply_embed(ctx, "You don't have permission to use this command.")
        return
    if not 0 <= seconds <= 3600:
        await reply_embed(ctx, "Delay must be between 0 and 3600 seconds.")
        return
    conversion_delay = seconds
    await reply_embed(ctx, f"Conversion delay set to {seconds:g} seconds.")


@bot.command()
async def attachments(ctx):
    global copy_attachments
    if not is_allowed(ctx.author):
        await reply_embed(ctx, "You don't have permission to use this command.")
        return
    copy_attachments = not copy_attachments
    await reply_embed(ctx, f"Copying attachments and links: {'on' if copy_attachments else 'off'}")


@bot.command()
async def shutdown(ctx):
    if not is_allowed(ctx.author):
        await reply_embed(ctx, "You don't have permission to use this command.")
        return
    await reply_embed(ctx, "*Dies*")
    await asyncio.sleep(COMMAND_DELETE_DELAY + 1)
    await bot.close()


@bot.event
async def on_ready() -> None:
    print(f'{bot.user} is now running!')
    if not lookback.is_running():
        lookback.start()
    if not convert_queue.is_running():
        convert_queue.start()


register_windows(bot, create_fancy_embed)
register_games(bot, create_fancy_embed)
register_lookaround(bot, create_fancy_embed)
register_logbook(bot, create_fancy_embed)
register_trade(bot, create_fancy_embed)
register_admin(bot, create_fancy_embed, OWNER_IDS)
register_clearing(bot)


def main() -> None:
    bot.run(token=TOKEN)


if __name__ == '__main__':
    main()
