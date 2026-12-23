
import json
import os
import random
import re
import sqlite3
import unicodedata
from pathlib import Path

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    MessageHandler,
    ContextTypes,
    filters,
)

BASE_DIR = Path(__file__).resolve().parent
PHOTOS_DIR = BASE_DIR / "photos"
PLAYERS_FILE = BASE_DIR / "players.json"
DB_FILE = BASE_DIR / "scores.db"

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

ACTIVE_GAMES = {}


def normalize(text):
    text = unicodedata.normalize("NFKC", text.lower().strip())
    text = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", text)
    text = re.sub(r"[أإآٱ]", "ا", text)
    text = re.sub(r"ى", "ي", text)
    text = re.sub(r"ؤ", "و", text)
    text = re.sub(r"ئ", "ي", text)
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def load_players():
    with open(PLAYERS_FILE, encoding="utf-8") as f:
        source = json.load(f)

    result = []

    for p in source:
        path = PHOTOS_DIR / p["image"]

        if not path.is_file():
            continue

        answers = set(
            normalize(x)
            for x in [p["name"], *p.get("answers", [])]
            if isinstance(x, str) and x.strip()
        )

        result.append({
            "name": p["name"],
            "image": path,
            "answers": answers
        })

    return result


def init_db():
    with sqlite3.connect(DB_FILE) as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS scores (
            chat_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            username TEXT NOT NULL,
            first_name TEXT NOT NULL,
            points INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, user_id)
        )
        """)


def add_point(chat_id, user):
    with sqlite3.connect(DB_FILE) as db:
        db.execute("""
        INSERT INTO scores
        (chat_id, user_id, username, first_name, points)
        VALUES (?, ?, ?, ?, 1)

        ON CONFLICT(chat_id, user_id) DO UPDATE SET
            username = excluded.username,
            first_name = excluded.first_name,
            points = scores.points + 1
        """, (
            chat_id,
            user.id,
            user.username or "",
            user.first_name or "لاعب"
        ))

        return db.execute(
            """
            SELECT points FROM scores
            WHERE chat_id = ? AND user_id = ?
            """,
            (chat_id, user.id)
        ).fetchone()[0]


async def start_game(update, context):
    chat_id = update.effective_chat.id
    msg = update.effective_message

    try:
        players = load_players()
    except (OSError, ValueError, KeyError) as e:
        print("Error loading players:", e)
        await msg.reply_text("فيه مشكلة في ملفات اللاعبين.")
        return

    if not players:
        await msg.reply_text("مفيش صور جاهزة للاعبين.")
        return

    old = ACTIVE_GAMES.get(chat_id)

    choices = [
        p for p in players
        if not old or p["name"] != old["name"]
    ]

    player = random.choice(choices or players)

    ACTIVE_GAMES[chat_id] = player

    with open(player["image"], "rb") as photo:
        await msg.reply_photo(
            photo=photo,
            caption="⚽ مين اللاعب ده؟"
        )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user

    if not msg or not msg.text or not user:
        return

    chat_id = update.effective_chat.id
    text = normalize(msg.text)

    # الكلمة السرية لبدء جولة جديدة
    if text == "لاعب":
        await start_game(update, context)
        return

    # تجاهل أي رسالة لو مفيش تحدي شغال
    player = ACTIVE_GAMES.get(chat_id)

    if not player:
        return

    # تجاهل الإجابات الغلط بدون أي رد
    if text not in player["answers"]:
        return

    # الإجابة صحيحة
    points = add_point(chat_id, user)

    # إنهاء الجولة
    ACTIVE_GAMES.pop(chat_id, None)

    await msg.reply_text(
        f"✅ صح يا {user.first_name}!\n"
        f"🏆 نقاطك: {points}"
    )


def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN مش موجود في Secrets.")

    init_db()

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    # البوت يستقبل الرسائل النصية فقط
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message
        )
    )

    print("Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
