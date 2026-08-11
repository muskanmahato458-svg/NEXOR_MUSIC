import random

from pyrogram import filters
from pyrogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from pytgcalls.types.input_stream import AudioPiped
from pytgcalls.exceptions import NoActiveGroupCall

import config
import db
import music_queue as q
from clients import bot, assistant, call_py, LOGGER
from youtube import search_track, get_stream_url
from helpers import smallcaps_title, random_processing_text, format_duration, fancy_italic
from nowplaying import generate_now_playing_card

OWNER_FILTER = filters.user(config.OWNER_ID) if config.OWNER_ID else filters.create(lambda _, __, ___: False)


# ---------------------------------------------------------------------------
# Peer cache helper — "Peer id invalid" error se bachne ke liye.
# Assistant account jab kisi chat mein direct koi update receive nahi karta
# (sirf VC join karta hai), to pyrogram uska peer/access_hash cache nahi kar
# paata aur baad mein change_stream/leave_group_call fail ho jaata hai.
# Isliye error aane par ek baar dialogs refresh karke retry karte hain.
# ---------------------------------------------------------------------------
async def _refresh_assistant_peers():
    try:
        async for _ in assistant.get_dialogs():
            pass
    except Exception as e:
        LOGGER.warning(f"Peer refresh fail: {e}")


def _is_peer_error(e: Exception) -> bool:
    return isinstance(e, ValueError) and "Peer id invalid" in str(e)


def _controls_keyboard():
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("▶️", callback_data="m_resume"),
                InlineKeyboardButton("⏸", callback_data="m_pause"),
                InlineKeyboardButton("🔁", callback_data="m_replay"),
                InlineKeyboardButton("⏭", callback_data="m_skip"),
                InlineKeyboardButton("⏹", callback_data="m_stop"),
            ],
            [InlineKeyboardButton("⊙ CLOSE ⊙", callback_data="m_close")],
        ]
    )


def _start_keyboard(bot_username: str):
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("➕ Add Me To Your Group", url=f"https://t.me/{bot_username}?startgroup=true")],
            [
                InlineKeyboardButton("👑 Owner", url=config.OWNER_URL),
                InlineKeyboardButton("🛠 Support", url=config.SUPPORT_URL),
            ],
            [
                InlineKeyboardButton("📢 Channel", url=config.CHANNEL_URL),
                InlineKeyboardButton("❓ Help", callback_data="help_menu"),
            ],
        ]
    )


def _help_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back_to_start")]])


HELP_TEXT = (
    "🦋 **ᴀᴠᴀɪʟᴀʙʟᴇ ᴄᴏᴍᴍᴀɴᴅs**\n\n"
    "`/play <song>` — gaana bajao ya queue mein daalo\n"
    "`/skip` — agla gaana\n"
    "`/pause` — pause karo\n"
    "`/resume` — resume karo\n"
    "`/stop` — band karo\n"
    "`/id` — apni/group ki ID dekho"
)


def _welcome_text(user_name: str, user_id: int, bot_name: str, bot_username: str) -> str:
    user_tag = f"[{smallcaps_title(user_name)}](tg://user?id={user_id})"
    bot_tag = f"[{fancy_italic(bot_name)}](https://t.me/{bot_username})"
    return (
        f"🦋 ʜᴇʏ {user_tag}..!! ✦\n\n"
        f"🦋 ᴡᴇʟᴄᴏᴍᴇ ᴛᴏ {bot_tag}\n"
        f"『 ᴘʀᴇᴍɪᴜᴍ ✧ ᴀᴅ-ꜰʀᴇᴇ ✧ ᴜʟᴛʀᴀ sᴍᴏᴏᴛʜ 』\n\n"
        f"🦋 ʜɪɢʜ • Qᴜᴀʟɪᴛʏ • ᴍᴜsɪᴄ • ʙᴏᴛ\n"
        f"ғᴏʀ ᴛᴇʟᴇɢʀᴀᴍ ɢʀᴏᴜᴘs & ᴄʜᴀɴɴᴇʟs\n\n"
        f"🦋✦ ɪɴsᴛᴀɴᴛ sᴛʀᴇᴀᴍɪɴɢ\n"
        f"🦋✦ ᴜʟᴛʀᴀ sᴍᴏᴏᴛʜ ᴘʟᴀʏʙᴀᴄᴋ\n"
        f"🦋✦ ᴄʀʏsᴛᴀʟ ᴄʟᴇᴀʀ sᴏᴜɴᴅ • ɴᴏ ʟᴀɢ\n\n"
        f"🦋✦ ᴛᴀᴘ ʜᴇʟᴘ ᴛᴏ ᴠɪᴇᴡ ᴀʟʟ ᴄᴏᴍᴍᴀɴᴅs\n\n"
        f"🦋ᴘᴏᴡᴇʀᴇᴅ ʙʏ : 『 ʀᴏʏᴀʟ ɴᴇᴛᴡᴏʀᴋ 』\n\n"
        f"╭───────────── ✦ ─────────────╮\n"
        f"❖ ᴇɴᴊᴏʏ ᴛʜᴇ ᴍᴜsɪᴄ ❖\n"
        f"╰───────────── ✦ ─────────────╯"
    )


# ---------------------------------------------------------------------------
# /start
# ---------------------------------------------------------------------------
@bot.on_message(filters.command("start"))
async def start_cmd(client, message: Message):
    await db.add_user(message.from_user.id)
    if message.chat.type != "private":
        await db.add_chat(message.chat.id)
    me = await bot.get_me()

    await message.reply_text(
        _welcome_text(message.from_user.first_name, message.from_user.id, me.first_name, me.username),
        reply_markup=_start_keyboard(me.username),
        disable_web_page_preview=True,
    )

    # Owner ko batao ki kisne bot use kiya (private chat mein)
    if message.chat.type == "private" and config.OWNER_ID and message.from_user.id != config.OWNER_ID:
        try:
            await bot.send_message(
                config.OWNER_ID,
                f"👤 Bot use kiya:\n"
                f"Name: {message.from_user.first_name}\n"
                f"Username: @{message.from_user.username}\n"
                f"ID: `{message.from_user.id}`",
            )
        except Exception as e:
            LOGGER.warning(f"Owner notify fail: {e}")


@bot.on_callback_query(filters.regex("^help_menu$"))
async def help_menu_cb(client, cq: CallbackQuery):
    await cq.answer()
    await cq.message.edit_text(HELP_TEXT, reply_markup=_help_keyboard())


@bot.on_callback_query(filters.regex("^back_to_start$"))
async def back_to_start_cb(client, cq: CallbackQuery):
    await cq.answer()
    me = await bot.get_me()
    await cq.message.edit_text(
        _welcome_text(cq.from_user.first_name, cq.from_user.id, me.first_name, me.username),
        reply_markup=_start_keyboard(me.username),
        disable_web_page_preview=True,
    )


# ---------------------------------------------------------------------------
# Bot ko group mein add kiya jaana
# ---------------------------------------------------------------------------
@bot.on_message(filters.new_chat_members)
async def added_to_group(client, message: Message):
    me = await bot.get_me()
    if not any(u.id == me.id for u in message.new_chat_members):
        return

    await db.add_chat(message.chat.id)
    adder = message.from_user.first_name if message.from_user else "there"

    await message.reply_text(
        f"🎉 ʜᴇʏ **{adder}**!\n\n"
        f"ᴛʜᴀɴᴋ ʏᴏᴜ ғᴏʀ ᴀᴅᴅɪɴɢ **[{me.first_name}](https://t.me/{me.username})** ɪɴ {message.chat.title}.\n\n"
        f"🎶 **{me.first_name}** ɪs ɴᴏᴡ ʀᴇᴀᴅʏ ᴛᴏ sᴛʀᴇᴀᴍ ᴍᴜsɪᴄ, ᴍᴀɴᴀɢᴇ ᴄʜᴀᴛs ᴀɴᴅ ᴅᴇʟɪᴠᴇʀ ᴛʜᴇ ʙᴇsᴛ ᴇxᴘᴇʀɪᴇɴᴄᴇ.",
        reply_markup=_start_keyboard(me.username),
        disable_web_page_preview=True,
    )


# ---------------------------------------------------------------------------
# /play
# ---------------------------------------------------------------------------
@bot.on_message(filters.command("play") & filters.group)
async def play_command(client, message: Message):
    if len(message.command) < 2:
        return await message.reply_text(
            "❌ Gaane ka naam bhi likho!\nExample: `/play Aaj Ki Raat`"
        )

    query = message.text.split(None, 1)[1]
    chat_id = message.chat.id
    requester = message.from_user.mention if message.from_user else "Someone"

    status = await message.reply_text(random_processing_text())

    track = await search_track(query)
    if not track:
        return await status.edit_text("❌ Kuch nahi mila, doosra naam try karo.")

    try:
        stream_url = await get_stream_url(track["id"])
    except Exception as e:
        LOGGER.error(f"Stream URL error: {e}")
        return await status.edit_text(
            "❌ Yeh gaana load nahi ho paya, thodi der baad try karo ya koi aur gaana bhejo."
        )

    track["stream_url"] = stream_url
    track["requested_by"] = requester

    # Agar pehle se kuch baj raha hai -> queue mein daal do
    if q.is_playing(chat_id):
        position = q.push(chat_id, track)
        await status.delete()
        await message.reply_text(
            f"🎵 {smallcaps_title('added to queue at')} #{position}\n"
            f"📝 {smallcaps_title('title')} : {track['title']}\n"
            f"🕐 {smallcaps_title('duration')} : {track['duration']} ᴍɪɴᴜᴛᴇs\n"
            f"👤 {smallcaps_title('requested')} : {requester}"
        )
        return

    await status.delete()
    await _start_playing(chat_id, track, message)


async def _start_playing(chat_id: int, track: dict, message: Message):
    """VC join/change karke track play karta hai aur Now Playing card bhejta hai."""
    try:
        try:
            await call_py.join_group_call(chat_id, AudioPiped(track["stream_url"]))
        except NoActiveGroupCall:
            return await message.reply_text(
                "❌ **Voice Chat active nahi hai!**\n\n"
                "Pehle group mein Voice Chat start karo:\n"
                "Group Settings → Voice Chat → Start Voice Chat\n\n"
                "Phir `/play` dobara bhejo."
            )
        except Exception as e:
            if _is_peer_error(e):
                await _refresh_assistant_peers()
            try:
                await call_py.change_stream(chat_id, AudioPiped(track["stream_url"]))
            except Exception as e2:
                LOGGER.error(f"Play error: {e2}")
                return await message.reply_text(
                    "❌ **Play nahi ho paya**\n\n"
                    "Voice chat active hai ya nahi ek baar check kar lo, phir dobara try karo."
                )

        q.set_now_playing(chat_id, track)
        await _send_now_playing(chat_id, track, message)

    except Exception as e:
        LOGGER.error(f"_start_playing fatal error: {e}")
        await message.reply_text("❌ Kuch gadbad ho gayi, dobara try karo.")


async def _send_now_playing(chat_id: int, track: dict, message: Message):
    caption = (
        f"▶️ **Now Playing**\n"
        f"🎵 {track['title']}\n"
        f"🕐 {track['duration']}\n"
        f"👤 {smallcaps_title('requested')} : {track.get('requested_by', 'Unknown')}"
    )
    card = await generate_now_playing_card(track.get("thumbnail"), track["title"], track["duration"])
    try:
        if card:
            await bot.send_photo(chat_id, card, caption=caption, reply_markup=_controls_keyboard())
        elif track.get("thumbnail"):
            await bot.send_photo(chat_id, track["thumbnail"], caption=caption, reply_markup=_controls_keyboard())
        else:
            await message.reply_text(caption, reply_markup=_controls_keyboard())
    except Exception as e:
        LOGGER.warning(f"Now playing card send fail: {e}")
        await message.reply_text(caption, reply_markup=_controls_keyboard())


# ---------------------------------------------------------------------------
# Stream khatam hone par queue se agla gaana
# ---------------------------------------------------------------------------
@call_py.on_stream_end()
async def on_stream_end(client, update):
    chat_id = update.chat_id
    next_track = q.pop_next(chat_id)

    if not next_track:
        q.set_now_playing(chat_id, None)
        try:
            await call_py.leave_group_call(chat_id)
        except Exception as e:
            LOGGER.warning(f"Auto leave fail: {e}")
        return

    try:
        try:
            await call_py.change_stream(chat_id, AudioPiped(next_track["stream_url"]))
        except Exception as e:
            if _is_peer_error(e):
                await _refresh_assistant_peers()
            await call_py.join_group_call(chat_id, AudioPiped(next_track["stream_url"]))

        q.set_now_playing(chat_id, next_track)
        caption = (
            f"▶️ **Now Playing**\n"
            f"🎵 {next_track['title']}\n"
            f"🕐 {next_track['duration']}\n"
            f"👤 {smallcaps_title('requested')} : {next_track.get('requested_by', 'Unknown')}"
        )
        card = await generate_now_playing_card(
            next_track.get("thumbnail"), next_track["title"], next_track["duration"]
        )
        if card:
            await bot.send_photo(chat_id, card, caption=caption, reply_markup=_controls_keyboard())
        elif next_track.get("thumbnail"):
            await bot.send_photo(chat_id, next_track["thumbnail"], caption=caption, reply_markup=_controls_keyboard())
        else:
            await bot.send_message(chat_id, caption, reply_markup=_controls_keyboard())
    except Exception as e:
        LOGGER.error(f"Auto-play next error: {e}")


# ---------------------------------------------------------------------------
# /skip /pause /resume /stop
# ---------------------------------------------------------------------------
@bot.on_message(filters.command("skip") & filters.group)
async def skip_command(client, message: Message):
    chat_id = message.chat.id
    next_track = q.pop_next(chat_id)
    if not next_track:
        q.set_now_playing(chat_id, None)
        try:
            await call_py.leave_group_call(chat_id)
        except Exception:
            pass
        return await message.reply_text("⏭ Queue khaali hai, VC se nikal gaya.")

    try:
        await call_py.change_stream(chat_id, AudioPiped(next_track["stream_url"]))
    except Exception as e:
        if _is_peer_error(e):
            await _refresh_assistant_peers()
        try:
            await call_py.join_group_call(chat_id, AudioPiped(next_track["stream_url"]))
        except Exception as e2:
            LOGGER.error(f"Skip error: {e2}")
            return await message.reply_text("❌ Skip nahi ho paya, dobara try karo.")

    q.set_now_playing(chat_id, next_track)
    await _send_now_playing(chat_id, next_track, message)


@bot.on_message(filters.command("pause") & filters.group)
async def pause_command(client, message: Message):
    try:
        await call_py.pause_stream(message.chat.id)
        q.set_state(message.chat.id, "paused")
        await message.reply_text("⏸ Paused.")
    except Exception as e:
        await message.reply_text(f"❌ {e}")


@bot.on_message(filters.command("resume") & filters.group)
async def resume_command(client, message: Message):
    try:
        await call_py.resume_stream(message.chat.id)
        q.set_state(message.chat.id, "playing")
        await message.reply_text("▶️ Resumed.")
    except Exception as e:
        await message.reply_text(f"❌ {e}")


@bot.on_message(filters.command(["stop", "end"]) & filters.group)
async def stop_command(client, message: Message):
    try:
        await call_py.leave_group_call(message.chat.id)
    except Exception:
        pass
    q.clear(message.chat.id)
    await message.reply_text("⏹️ Voice chat band kar diya.")


# ---------------------------------------------------------------------------
# Inline buttons (Now Playing card ke neeche)
# ---------------------------------------------------------------------------
@bot.on_callback_query(filters.regex("^m_"))
async def controls_callback(client, cq: CallbackQuery):
    chat_id = cq.message.chat.id
    action = cq.data

    try:
        if action == "m_resume":
            await call_py.resume_stream(chat_id)
            q.set_state(chat_id, "playing")
            await cq.answer("▶️ Resumed")

        elif action == "m_pause":
            await call_py.pause_stream(chat_id)
            q.set_state(chat_id, "paused")
            await cq.answer("⏸ Paused")

        elif action == "m_replay":
            track = q.get_now_playing(chat_id)
            if track:
                await call_py.change_stream(chat_id, AudioPiped(track["stream_url"]))
                await cq.answer("🔁 Replaying")
            else:
                await cq.answer("Kuch bhi nahi baj raha.", show_alert=True)

        elif action == "m_skip":
            await cq.answer("⏭ Skipping")
            next_track = q.pop_next(chat_id)
            if not next_track:
                q.set_now_playing(chat_id, None)
                await call_py.leave_group_call(chat_id)
                await cq.message.reply_text("⏭ Queue khaali hai, VC se nikal gaya.")
            else:
                await call_py.change_stream(chat_id, AudioPiped(next_track["stream_url"]))
                q.set_now_playing(chat_id, next_track)
                await _send_now_playing(chat_id, next_track, cq.message)

        elif action == "m_stop":
            await call_py.leave_group_call(chat_id)
            q.clear(chat_id)
            await cq.answer("⏹ Stopped")
            await cq.message.reply_text("⏹️ Voice chat band kar diya.")

        elif action == "m_close":
            await cq.answer()
            await cq.message.delete()

    except Exception as e:
        LOGGER.warning(f"Callback error ({action}): {e}")
        await cq.answer(f"❌ {e}", show_alert=True)


# ---------------------------------------------------------------------------
# Owner: /broadcast
# ---------------------------------------------------------------------------
@bot.on_message(filters.command("broadcast") & OWNER_FILTER)
async def broadcast_command(client, message: Message):
    if len(message.command) < 2 and not message.reply_to_message:
        return await message.reply_text("❌ Broadcast ke liye message do!\nExample: `/broadcast Hello everyone`")

    text = message.text.split(None, 1)[1] if len(message.command) > 1 else None
    users = await db.get_all_users()
    status = await message.reply_text(f"📢 Broadcasting to {len(users)} users...")

    sent, failed = 0, 0
    for uid in users:
        try:
            if message.reply_to_message:
                await message.reply_to_message.copy(uid)
            else:
                await bot.send_message(uid, text)
            sent += 1
        except Exception:
            failed += 1

    await status.edit_text(f"✅ Broadcast done.\nSent: {sent}\nFailed: {failed}")


# ---------------------------------------------------------------------------
# /id — user aur chat id batao
# ---------------------------------------------------------------------------
@bot.on_message(filters.command("id"))
async def id_command(client, message: Message):
    user_id = message.from_user.id if message.from_user else "Unknown"
    lines = [f"👤 **Your ID:** `{user_id}`"]
    if message.chat.type != "private":
        lines.append(f"👥 **Chat ID:** `{message.chat.id}`")
    if message.reply_to_message and message.reply_to_message.from_user:
        lines.append(f"↩️ **Replied User ID:** `{message.reply_to_message.from_user.id}`")
    await message.reply_text("\n".join(lines))
