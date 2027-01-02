from typing import Final
import discord
from discord.ext import commands

EDIT_RANGE: Final[int] = 5
WINDOW_TIME: Final[int] = 180
WINDOWS: Final[tuple] = ('inventory', 'logbook', 'odds')
BLOCKED: Final[tuple] = ('lookaround', 'duel', 'quickdraw', 'trade', 'help')

last_replies: dict = {}
block_notices: dict = {}


class WindowOpen(commands.CheckFailure):
    pass


class Reply:
    def __init__(self, message, view):
        self.message = message
        self.view = view
        self.extras = []


async def remove(message):
    try:
        await message.delete()
    except discord.HTTPException:
        pass


async def is_recent(ctx, message):
    try:
        return any([old.id == message.id async for old in ctx.channel.history(limit=EDIT_RANGE, before=ctx.message)])
    except discord.HTTPException:
        return False


async def reply(ctx, embed, view=None, notice=False):
    key = (ctx.author.id, ctx.channel.id, ctx.command.name)
    slot = key + ('notice',) if notice else key
    old = last_replies.pop(slot, None)
    if not notice:
        warning = last_replies.pop(key + ('notice',), None)
        if warning:
            await remove(warning.message)

    message = None
    if old:
        if old.view:
            old.view.replaced = True
            old.view.stop()
        for extra in old.extras:
            await remove(extra)
        if await is_recent(ctx, old.message):
            try:
                message = await old.message.edit(embed=embed, view=view)
            except discord.HTTPException:
                pass
        if message is None:
            await remove(old.message)

    if message is None:
        message = await ctx.send(embed=embed, view=view) if view else await ctx.send(embed=embed)
    last_replies[slot] = Reply(message, view)
    return message


def attach(ctx, message):
    record = last_replies.get((ctx.author.id, ctx.channel.id, ctx.command.name))
    if record:
        record.extras.append(message)


async def clear_block_notice(user_id, channel_id):
    if any((user_id, channel_id, name) in last_replies for name in WINDOWS):
        return
    notice = block_notices.pop((user_id, channel_id), None)
    if notice:
        await remove(notice)


class Window(discord.ui.View):
    def __init__(self, owner, channel_id, command):
        super().__init__(timeout=WINDOW_TIME)
        self.owner = owner
        self.key = (owner.id, channel_id, command)
        self.message = None
        self.replaced = False

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner.id:
            await interaction.response.send_message("This isn't yours.", ephemeral=True)
            return False
        return True

    async def shut(self):
        self.stop()
        record = last_replies.get(self.key)
        if record and record.view is self:
            del last_replies[self.key]
        if self.message:
            await remove(self.message)
        await clear_block_notice(*self.key[:2])

    async def close(self, interaction):
        await interaction.response.defer()
        await self.shut()

    async def on_timeout(self):
        await self.shut()


async def open_window(ctx, embed, view):
    view.message = await reply(ctx, embed, view)


async def close_windows(user_id, channel_id):
    for name in WINDOWS:
        record = last_replies.get((user_id, channel_id, name))
        if record and record.view:
            await record.view.shut()


async def find_window(ctx):
    for name in WINDOWS:
        key = (ctx.author.id, ctx.channel.id, name)
        record = last_replies.get(key)
        if not record or not record.view or record.view.is_finished():
            continue
        try:
            await ctx.channel.fetch_message(record.message.id)
        except discord.NotFound:
            record.view.stop()
            del last_replies[key]
            continue
        except discord.HTTPException:
            pass
        return name, record.message
    return None


def register_windows(bot, create_fancy_embed):
    @bot.check
    async def windows_closed(ctx):
        if ctx.command.name not in BLOCKED:
            return True
        found = await find_window(ctx)
        if not found:
            return True
        name, window = found
        key = (ctx.author.id, ctx.channel.id)
        old = block_notices.pop(key, None)
        if old:
            await remove(old)
        embed = create_fancy_embed(ctx.author, discord.Color.dark_red(), 'Ego',
                                   f'Close your [{name}]({window.jump_url}) first.')
        block_notices[key] = await ctx.send(embed=embed)
        raise WindowOpen()

    @bot.event
    async def on_command_error(ctx, error):
        if not isinstance(error, WindowOpen):
            await commands.Bot.on_command_error(bot, ctx, error)
