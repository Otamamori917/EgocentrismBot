import asyncio
from typing import Final
import aiohttp
import discord

EDIT_TRIES: Final[int] = 3
EDIT_TIMEOUT: Final[int] = 20
RETRY_PAUSE: Final[float] = 2
FLAKY: Final[tuple] = (discord.DiscordServerError, asyncio.TimeoutError, aiohttp.ClientError, OSError)


async def edit(message, **kwargs):
    for attempt in range(1, EDIT_TRIES + 1):
        try:
            return await asyncio.wait_for(message.edit(**kwargs), EDIT_TIMEOUT)
        except FLAKY as error:
            print(f'Message update failed (try {attempt} of {EDIT_TRIES}): {type(error).__name__}')
            if attempt == EDIT_TRIES:
                raise
            await asyncio.sleep(RETRY_PAUSE * attempt)


async def give_up(ctx, message):
    embed = discord.Embed(description=f'{ctx.author.mention} Discord stopped responding, so that game ended.',
                          colour=discord.Color.dark_red())
    for action in (lambda: message.edit(view=None) if message else None, lambda: ctx.send(embed=embed)):
        try:
            pending = action()
            if pending is not None:
                await asyncio.wait_for(pending, EDIT_TIMEOUT)
        except (discord.HTTPException, *FLAKY) as error:
            print(f'Could not tell the player the game ended: {type(error).__name__}')