import asyncio
import threading

import aiohttp
import uvicorn
from fastapi import FastAPI
from pyrogram import idle
from pyrogram.types import BotCommand

import config
from clients import bot, assistant, call_py, LOGGER

# Handlers register karne ke liye import karna zaroori hai
import play  # noqa: F401

web = FastAPI()


@web.get("/")
async def root():
    return {"status": "running"}


def run_web():
    uvicorn.run(web, host="0.0.0.0", port=config.PORT, log_level="warning")


async def keep_alive():
    """
    Render free web services 15 min inactivity ke baad sula deta hai.
    Isliye bot khud apne hi URL ko periodically ping karta rehta hai taaki
    process kabhi offline na ho. RENDER_EXTERNAL_URL Render khud provide
    karta hai deploy ke time, isko manually set karne ki zaroorat nahi.
    """
    if not config.RENDER_EXTERNAL_URL:
        LOGGER.info("RENDER_EXTERNAL_URL set nahi hai — keep-alive ping skip ho raha hai.")
        return

    async with aiohttp.ClientSession() as session:
        while True:
            await asyncio.sleep(config.PING_INTERVAL)
            try:
                async with session.get(config.RENDER_EXTERNAL_URL, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                    LOGGER.info(f"Keep-alive ping: {resp.status}")
            except Exception as e:
                LOGGER.warning(f"Keep-alive ping fail: {e}")


async def register_bot_commands():
    """Bot commands set karta hai taaki group mein '/' likhne par menu dikhe."""
    try:
        await bot.set_bot_commands(
            [
                BotCommand("start", "Bot ko start karo"),
                BotCommand("play", "Gaana bajao"),
                BotCommand("skip", "Agla gaana"),
                BotCommand("pause", "Pause karo"),
                BotCommand("resume", "Resume karo"),
                BotCommand("stop", "Band karo"),
                BotCommand("id", "Apni/group ki ID dekho"),
            ]
        )
    except Exception as e:
        LOGGER.warning(f"Bot commands set nahi ho paye: {e}")


async def main():
    await bot.start()
    LOGGER.info("✅ Bot started")

    await assistant.start()
    LOGGER.info("✅ Assistant started")

    # IMPORTANT: assistant ke dialogs ek baar fetch kar lo taaki pyrogram
    # har group/channel ka peer + access_hash cache kar le. Isके bina
    # thodi der baad "ValueError: Peer id invalid: ..." aata hai jab
    # bot change_stream/leave_group_call try karta hai kisi aise chat par
    # jiska peer assistant ke local cache mein nahi hai.
    try:
        async for _ in assistant.get_dialogs():
            pass
        LOGGER.info("✅ Assistant peers cached")
    except Exception as e:
        LOGGER.warning(f"Dialogs cache karne mein error: {e}")

    await call_py.start()
    LOGGER.info("✅ PyTgCalls started — ab bot music bajane ke liye taiyar hai")

    await register_bot_commands()

    if config.LOG_GROUP_ID:
        try:
            await bot.send_message(config.LOG_GROUP_ID, "✅ Bot restart ho gaya hai aur ab online hai.")
        except Exception as e:
            LOGGER.warning(f"Log group mein message nahi bhej paya: {e}")

    asyncio.create_task(keep_alive())

    await idle()

    await bot.stop()
    await assistant.stop()
    LOGGER.info("🛑 Bot stopped")


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    asyncio.get_event_loop().run_until_complete(main())
