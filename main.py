"""Telegram Group Voice Chat Music Bot."""
import asyncio
import html
import logging
import os
import shutil
import sys
import uuid
from collections import defaultdict
from urllib.parse import urlparse

import yt_dlp
from dotenv import load_dotenv
from pyrogram import Client, filters
from pyrogram.enums import ParseMode
from pyrogram.errors import UserAlreadyParticipant
from pyrogram.types import (InlineKeyboardButton, InlineKeyboardMarkup,
                            InputMediaPhoto)
from pytgcalls import PyTgCalls, idle
from pytgcalls import filters as call_filters
from pytgcalls.exceptions import NoActiveGroupCall, NotInCallError
from pytgcalls.types import (ChatUpdate, GroupCallConfig, MediaStream,
                             StreamEnded)

import queue_manager as qm
import thumbnail

os.chdir(os.path.dirname(os.path.abspath(__file__)))
# Lets yt-dlp find the Deno binary installed inside the virtualenv
os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")
load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("musicbot")

missing = [k for k in ("API_ID", "API_HASH", "BOT_TOKEN", "SESSION_STRING") if not os.getenv(k)]
if missing:
    sys.exit(f"Missing in .env: {', '.join(missing)}")

API_ID, API_HASH = int(os.environ["API_ID"]), os.environ["API_HASH"]
COOKIES = os.getenv("COOKIES_FILE", "cookies.txt")

bot = Client("musicbot", API_ID, API_HASH, bot_token=os.environ["BOT_TOKEN"],
             parse_mode=ParseMode.HTML, in_memory=True)
assistant = Client("assistant", API_ID, API_HASH,
                   session_string=os.environ["SESSION_STRING"], in_memory=True)
calls = PyTgCalls(assistant)

locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
cards: dict = {}  # chat_id -> current Now Playing message

KEYBOARD = InlineKeyboardMarkup([
    [InlineKeyboardButton("⏸ Pause", "pause"),
     InlineKeyboardButton("▶️ Resume", "resume"),
     InlineKeyboardButton("⏭ Skip", "skip")],
    [InlineKeyboardButton("📜 Queue", "queue"),
     InlineKeyboardButton("⏹ End", "end")],
])


# ---------------- yt-dlp ----------------
def cookie_problem():
    """Return a description of what is wrong with cookies.txt, or None."""
    try:
        with open(COOKIES, encoding="utf-8") as f:
            rows = [l for l in f if l.count("\t") >= 6]
    except (OSError, UnicodeError):
        return "cookies.txt missing ya unreadable hai"
    return None if rows else "cookies.txt mein koi cookie nahi hai"


def ydl_options(**extra):
    opts = {"format": "bestaudio/best", "noplaylist": True, "quiet": True,
            "socket_timeout": 20, **extra}
    if not cookie_problem():
        opts["cookiefile"] = COOKIES
    return opts


def is_youtube(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")


def fmt_duration(seconds) -> str:
    if not seconds:
        return "Live"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def search(query: str, user: str) -> qm.Track:
    if query.startswith(("http://", "https://")):
        if not is_youtube(query):
            raise ValueError("Sirf YouTube links supported hain.")
        target = query
    else:
        target = f"ytsearch1:{query}"
    with yt_dlp.YoutubeDL(ydl_options()) as ydl:
        info = ydl.extract_info(target, download=False)
    if "entries" in info:
        if not info["entries"]:
            raise ValueError("Koi result nahi mila.")
        info = info["entries"][0]
    if info.get("is_live"):
        raise ValueError("Live streams supported nahi hain.")
    return qm.Track(info.get("title", "Unknown"), fmt_duration(info.get("duration")),
                    info["webpage_url"], info.get("thumbnail", ""), user)


def download(url: str) -> str:
    os.makedirs("downloads", exist_ok=True)
    out = f"downloads/{uuid.uuid4().hex}.%(ext)s"
    with yt_dlp.YoutubeDL(ydl_options(outtmpl=out)) as ydl:
        info = ydl.extract_info(url, download=True)
        return ydl.prepare_filename(info)


def error_text(exc: Exception) -> str:
    msg = str(exc)
    if any(k in msg.lower() for k in ("sign in", "cookies", "confirm your age")):
        reason = cookie_problem() or "cookies.txt shayad expire ho gayi hai"
        return f"🍪 YouTube login maang raha hai: {reason}. Bot owner nayi cookies export kare."
    return f"❌ Error: <code>{html.escape(msg[:300])}</code>"


# ---------------- Playback ----------------
def caption(t: qm.Track) -> str:
    return (f"🎵 <b>{html.escape(t.title[:200])}</b>\n\n"
            f"⏱ Duration: {t.duration}\n"
            f"👤 Requested by: {html.escape(t.requested_by)}\n"
            f"⏭ Up Next: {html.escape((t.next_song or 'Queue empty')[:200])}")


async def delete_card(chat_id):
    msg = cards.pop(chat_id, None)
    if msg:
        try:
            await msg.delete()
        except Exception:
            pass


async def send_card(chat_id, track, edit=False):
    """A card failure must never stop the music."""
    path = None
    try:
        path = await thumbnail.make_thumbnail(track)
        if edit and chat_id in cards:
            await cards[chat_id].edit_media(
                InputMediaPhoto(path, caption=caption(track)), reply_markup=KEYBOARD)
        else:
            await delete_card(chat_id)
            cards[chat_id] = await bot.send_photo(
                chat_id, path, caption=caption(track), reply_markup=KEYBOARD)
    except Exception:
        log.exception("Now Playing card failed")
        if not edit:
            await bot.send_message(chat_id, caption(track), reply_markup=KEYBOARD)
    finally:
        thumbnail.remove(path)


async def leave(chat_id, text=None):
    """Clear the queue, delete files and leave VC. Call while holding the lock."""
    for t in qm.clear(chat_id):
        thumbnail.remove(t.file_path)
    await delete_card(chat_id)
    try:
        await calls.leave_call(chat_id)
    except (NotInCallError, NoActiveGroupCall):
        pass
    except Exception:
        log.exception("leave_call failed")
    if text:
        await bot.send_message(chat_id, text)


async def start_current(chat_id):
    """Play the head of the queue, skipping broken tracks. Call while holding the lock."""
    while track := qm.get_current(chat_id):
        try:
            track.file_path = await asyncio.to_thread(download, track.url)
            await calls.play(
                chat_id,
                MediaStream(track.file_path, video_flags=MediaStream.Flags.IGNORE),
                config=GroupCallConfig(auto_start=False),
            )
        except NoActiveGroupCall:
            return await leave(chat_id, "🔇 Voice Chat active nahi hai. Pehle VC start karo, phir /play.")
        except Exception as e:
            log.exception("Could not play %s", track.url)
            await bot.send_message(chat_id, error_text(e))
            qm.pop(chat_id)
            thumbnail.remove(track.file_path)
            continue
        return await send_card(chat_id, track)
    await leave(chat_id, "✅ Queue khatam. Voice Chat chhod raha hoon.")


async def advance(chat_id):
    old = qm.pop(chat_id)
    if old:
        thumbnail.remove(old.file_path)
    await start_current(chat_id)


async def ensure_assistant(chat_id):
    """Make sure the assistant account is in the group and knows the chat."""
    try:
        await assistant.get_chat_member(chat_id, "me")
        return
    except Exception:
        pass
    async for dialog in assistant.get_dialogs():  # refresh peer cache after restart
        if dialog.chat.id == chat_id:
            return
    chat = await bot.get_chat(chat_id)
    link = chat.username or await bot.export_chat_invite_link(chat_id)
    try:
        await assistant.join_chat(link)
    except UserAlreadyParticipant:
        pass


# ---------------- Controls (shared by commands and buttons) ----------------
def queue_text(chat_id) -> str:
    q = qm.get_queue(chat_id)
    if not q:
        return "📭 Queue empty hai."
    lines = [f"▶️ <b>Now:</b> {html.escape(q[0].title[:80])} ({q[0].duration})"]
    lines += [f"{i}. {html.escape(t.title[:80])} ({t.duration})" for i, t in enumerate(q[1:11], 1)]
    if len(q) > 11:
        lines.append(f"...aur {len(q) - 11} songs")
    return "\n".join(lines)


async def control(chat_id, action) -> str:
    async with locks[chat_id]:
        if not qm.get_current(chat_id):
            return "Abhi kuch nahi chal raha."
        try:
            if action == "pause":
                await calls.pause(chat_id)
                return "⏸ Paused"
            if action == "resume":
                await calls.resume(chat_id)
                return "▶️ Resumed"
            if action == "skip":
                await advance(chat_id)
                return "⏭ Skipped"
            await leave(chat_id)
            return "⏹ Stopped, queue clear."
        except NotInCallError:
            await leave(chat_id)
            return "Bot VC mein nahi tha, queue clear kar di."
        except Exception as e:
            log.exception("%s failed", action)
            return f"❌ {action} fail hua: {type(e).__name__}"


# ---------------- Handlers ----------------
@bot.on_message(filters.command("start"))
async def start_cmd(_, m):
    await m.reply_text(
        "🎶 <b>VC Music Bot</b>\n\nGroup mein Voice Chat start karo, phir:\n"
        "/play &lt;song ya YouTube link&gt;\n/queue /skip /pause /resume /stop")


@bot.on_message(filters.command("play") & filters.group)
async def play_cmd(_, m):
    query = " ".join(m.command[1:]).strip()
    if not query:
        return await m.reply_text("Song ka naam do: <code>/play Kesariya</code>")
    if not shutil.which("ffmpeg"):
        return await m.reply_text("❌ Server par FFmpeg install nahi hai.")
    status = await m.reply_text("🔎 Dhoond raha hoon...")
    chat_id = m.chat.id
    if m.from_user:
        user = m.from_user.first_name or "User"
    else:
        user = m.sender_chat.title if m.sender_chat else "Admin"

    try:
        await ensure_assistant(chat_id)
    except Exception as e:
        log.exception("Assistant join failed")
        return await status.edit_text(
            "❌ Assistant join nahi ho paaya. Usse manually add karo ya bot ko "
            f"'Invite Users' admin permission do. ({type(e).__name__})")
    try:
        track = await asyncio.to_thread(search, query, user)
    except Exception as e:
        log.warning("Search failed: %s", e)
        return await status.edit_text(error_text(e))

    async with locks[chat_id]:
        position = qm.add(chat_id, track)
        if position == 0:
            await start_current(chat_id)
            await status.delete()
        else:
            await status.edit_text(f"➕ Queue #{position}: <b>{html.escape(track.title[:200])}</b>")
            if position == 1:  # "Up Next" on the card changed
                await send_card(chat_id, qm.get_current(chat_id), edit=True)


@bot.on_message(filters.command("queue") & filters.group)
async def queue_cmd(_, m):
    await m.reply_text(queue_text(m.chat.id))


@bot.on_message(filters.command(["pause", "resume", "skip", "stop", "end"]) & filters.group)
async def control_cmd(_, m):
    action = m.command[0].lower()
    action = "end" if action == "stop" else action
    await m.reply_text(await control(m.chat.id, action))


@bot.on_callback_query(filters.regex("^(pause|resume|skip|queue|end)$"))
async def buttons(_, cq):
    chat_id = cq.message.chat.id
    if cq.data == "queue":
        await cq.answer()
        return await bot.send_message(chat_id, queue_text(chat_id))
    await cq.answer("Processing...")  # answer before a slow skip
    await bot.send_message(chat_id, await control(chat_id, cq.data))


@calls.on_update(call_filters.stream_end(StreamEnded.Type.AUDIO))
async def on_stream_end(_, update):
    async with locks[update.chat_id]:
        if qm.get_current(update.chat_id):
            await advance(update.chat_id)


@calls.on_update(call_filters.chat_update(
    ChatUpdate.Status.KICKED | ChatUpdate.Status.LEFT_GROUP | ChatUpdate.Status.CLOSED_VOICE_CHAT))
async def on_call_closed(_, update):
    async with locks[update.chat_id]:
        await leave(update.chat_id)


async def main():
    if not shutil.which("ffmpeg"):
        log.error("FFmpeg not found. Install it first.")
    if cookie_problem():
        log.warning("%s. YouTube may block requests.", cookie_problem())
    shutil.rmtree("downloads", ignore_errors=True)  # leftovers from last run
    await bot.start()
    await calls.start()  # also starts the assistant
    log.info("Bot is running")
    await idle()
    await bot.stop()


if __name__ == "__main__":
    bot.run(main())
