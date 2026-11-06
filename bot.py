"""ShadowOverDanube: players write to the bot, masters answer from their group by replying."""

import asyncio
import logging
import os
from contextlib import suppress
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, ReactionTypeEmoji, ReplyParameters, User

from store import Links, reply_target

BOT_TOKEN = os.environ["BOT_TOKEN"]
MASTERS_CHAT_ID = int(os.environ["MASTERS_CHAT_ID"]) if os.environ.get("MASTERS_CHAT_ID") else None
# Topic in the masters group where all player messages go; unset = the group's main chat.
MASTERS_TOPIC_ID = int(os.environ["MASTERS_TOPIC_ID"]) if os.environ.get("MASTERS_TOPIC_ID") else None
DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))

GREETING = "Пиши сюда — тебе ответят."
# Telegram allows 4096 / 1024 characters; stay below so the sender line never pushes a message over.
TEXT_LIMIT = 4000
CAPTION_LIMIT = 1000
CAPTIONED = {"photo", "video", "animation", "audio", "document", "voice"}
NETWORK_ATTEMPTS = 5
NETWORK_PAUSE = 3  # seconds

log = logging.getLogger("shadow-over-danube")
dp = Dispatcher()


async def retrying(call):
    """Run a Bot API call; wait out Telegram's flood limit and short network drops, then send again."""
    network_failures = 0
    while True:
        try:
            return await call()
        except TelegramRetryAfter as e:
            log.warning("flood limit, waiting %s s", e.retry_after)
            await asyncio.sleep(e.retry_after)
        except TelegramNetworkError as e:
            network_failures += 1
            if network_failures >= NETWORK_ATTEMPTS:
                raise
            log.warning("network error (%s), retrying in %s s", e.message, NETWORK_PAUSE)
            await asyncio.sleep(NETWORK_PAUSE)


def sender(user: User) -> str:
    name = user.full_name + (f" (@{user.username})" if user.username else "")
    return f"👤 {name} · id {user.id}"


async def post_for_player(bot: Bot, links: Links, message: Message, head: str) -> None:
    """Put a player's message into the players topic: one post when possible, sender line first."""
    if MASTERS_CHAT_ID is None:
        log.warning("MASTERS_CHAT_ID is not set, message from %s not relayed", message.from_user.id)
        return
    chat, topic = MASTERS_CHAT_ID, MASTERS_TOPIC_ID
    posted = []
    try:
        if message.text is not None and len(message.text) <= TEXT_LIMIT:
            text = f"{head}\n{message.text}"
            posted.append(await retrying(lambda: bot.send_message(chat, text, message_thread_id=topic)))
        elif message.content_type in CAPTIONED:
            caption = (f"{head}\n{message.caption}" if message.caption else head)[:CAPTION_LIMIT]
            posted.append(await retrying(lambda: message.copy_to(chat, message_thread_id=topic, caption=caption)))
    except TelegramBadRequest as e:
        log.warning("single post failed (%s), sending sender line + copy", e.message)
    if not posted:
        header = await retrying(lambda: bot.send_message(chat, head, message_thread_id=topic))
        posted.append(header)
        reply = {"message_thread_id": topic, "reply_parameters": ReplyParameters(message_id=header.message_id)}
        try:
            posted.append(await retrying(lambda: message.copy_to(chat, **reply)))
        except TelegramBadRequest as e:
            note = f"⚠️ Не удалось переслать это сообщение: {e.message}"
            posted.append(await retrying(lambda: bot.send_message(chat, note, **reply)))
    for sent in posted:
        links.add(chat, sent.message_id, message.from_user.id)


@dp.message(CommandStart(), F.chat.type == "private")
async def on_start(message: Message, bot: Bot, links: Links) -> None:
    """Greet the player; /start itself reaches the masters like any message, so they can reply and write first."""
    await retrying(lambda: message.answer(GREETING))
    await post_for_player(bot, links, message, sender(message.from_user))


@dp.message(F.chat.type == "private")
async def on_player_message(message: Message, bot: Bot, links: Links) -> None:
    await post_for_player(bot, links, message, sender(message.from_user))


@dp.message(Command("chatid"), F.chat.type.in_({"group", "supergroup"}))
async def on_chatid(message: Message) -> None:
    """Send it inside the topic meant for players: the answer is ready to paste into .env."""
    text = f"MASTERS_CHAT_ID={message.chat.id}"
    if message.is_topic_message:
        text += f"\nMASTERS_TOPIC_ID={message.message_thread_id}"
    await retrying(lambda: message.reply(text))


@dp.message(F.chat.type.in_({"group", "supergroup"}), F.reply_to_message)
async def on_master_reply(message: Message, bot: Bot, links: Links) -> None:
    player = reply_target(links, message.chat.id, MASTERS_CHAT_ID, message.reply_to_message.message_id)
    if player is None:
        return
    try:
        await retrying(lambda: message.copy_to(player))
    except (TelegramForbiddenError, TelegramBadRequest) as e:
        await retrying(lambda: message.reply(f"⚠️ Не доставлено: {e.message}"))
        return
    with suppress(TelegramBadRequest):  # reactions may be switched off in the group
        await bot.set_message_reaction(message.chat.id, message.message_id, [ReactionTypeEmoji(emoji="👍")])


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if MASTERS_CHAT_ID is None:
        log.warning("MASTERS_CHAT_ID is not set: add the bot to the group, send /chatid@<bot> in the players topic")
    # One update at a time: player messages reach the topic, and replies reach players, in the order they were sent.
    # While Telegram makes the bot wait (flood limit), everything else waits too — order matters more than speed here.
    await dp.start_polling(Bot(BOT_TOKEN), handle_as_tasks=False, links=Links(DATA_DIR / "links.sqlite3"))


if __name__ == "__main__":
    asyncio.run(main())
