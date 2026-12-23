import json
import os
import random
import re
import sqlite3
import unicodedata
from pathlib import Path

from telegram import Update
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler,
    ContextTypes, filters,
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
        answers = set(normalize(x) for x in [p["name"], *p.get("answers", [])] if x.strip())
        result.append({"name": p["name"], "image": path, "answers": answers})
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
        )""")


def add_point(chat_id, user):
    with sqlite3.connect(DB_FILE) as db:
        db.execute("""
        INSERT INTO scores(chat_id,user_id,username,first_name,points)
        VALUES(?,?,?,?,1)
        ON CONFLICT(chat_id,user_id) DO UPDATE SET
          username=excluded.username,
          first_name=excluded.first_name,
          points=scores.points+1
        """, (chat_id, user.id, user.username or "", user.first_name or "لاعب"))
        return db.execute(
            "SELECT points FROM scores WHERE chat_id=? AND user_id=?",
            (chat_id, user.id)
        ).fetchone()[0]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "⚽ أهلاً بيك في لعبة خمن اللاعب!\n\n"
        "/play - ابعت صورة لاعب\n"
        "/answer الاسم - جاوب على الصورة\n"
        "/skip - اكشف الإجابة\n"
        "/score - نقاطك\n"
        "/leaderboard - ترتيب اللاعبين\n"
        "/help - المساعدة\n\n"
        "في الجروب: أول إجابة صحيحة تكسب نقطة!"
    )


async def play(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    msg = update.effective_message
    try:
        players = load_players()
    except (OSError, ValueError, KeyError) as e:
        print("Error loading players:", e)
        await msg.reply_text("فيه مشكلة في players.json. راجع الملف.")
        return
    if not players:
        await msg.reply_text(
            "لسه مفيش صور جاهزة.\n"
            "شغّل download_images.py الأول لتحميل الصور."
        )
        return
    old = ACTIVE_GAMES.get(chat_id)
    choices = [p for p in players if not old or p["name"] != old["name"]]
    player = random.choice(choices or players)
    ACTIVE_GAMES[chat_id] = player
    with open(player["image"], "rb") as photo:
        await msg.reply_photo(
            photo=photo,
            caption="⚽ مين اللاعب ده؟\nاكتب اسمه أو /answer الاسم\n🏆 أول إجابة صحيحة تكسب نقطة!"
        )


async def check_answer(update, context, answer):
    chat_id = update.effective_chat.id
    msg = update.effective_message
    user = update.effective_user
    if not answer.strip():
        await msg.reply_text("اكتب اسم اللاعب بعد /answer.")
        return
    player = ACTIVE_GAMES.get(chat_id)
    if not player:
        await msg.reply_text("مفيش تحدي شغال! اكتب /play.")
        return
    if normalize(answer) in player["answers"]:
        points = add_point(chat_id, user)
        ACTIVE_GAMES.pop(chat_id, None)
        await msg.reply_text(
            f"✅ إجابة صحيحة يا {user.first_name}!\n"
            f"اللاعب هو: {player['name']}\n"
            f"🏆 نقاطك: {points}\n\nاكتب /play لتحدي جديد."
        )
    else:
        await msg.reply_text("❌ إجابة غلط، جرّب تاني!")


async def answer_command(update, context):
    await check_answer(update, context, " ".join(context.args).strip())


async def text_answer(update, context):
    msg = update.effective_message
    if msg and msg.text:
        await check_answer(update, context, msg.text)


async def skip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    player = ACTIVE_GAMES.pop(update.effective_chat.id, None)
    if not player:
        await update.effective_message.reply_text("مفيش تحدي شغال حاليًا.")
        return
    await update.effective_message.reply_text(
        f"⏭️ الإجابة هي: {player['name']}\nاكتب /play لتحدي جديد."
    )


async def score(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with sqlite3.connect(DB_FILE) as db:
        row = db.execute(
            "SELECT points FROM scores WHERE chat_id=? AND user_id=?",
            (update.effective_chat.id, update.effective_user.id)
        ).fetchone()
    await update.effective_message.reply_text(
        f"🏆 نقاطك يا {update.effective_user.first_name}: {row[0] if row else 0}"
    )


async def leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with sqlite3.connect(DB_FILE) as db:
        rows = db.execute("""
            SELECT first_name, username, points FROM scores
            WHERE chat_id=? ORDER BY points DESC, first_name ASC LIMIT 10
        """, (update.effective_chat.id,)).fetchall()
    if not rows:
        await update.effective_message.reply_text("لسه مفيش نقاط. ابدأوا بـ /play!")
        return
    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 ترتيب اللاعبين:"]
    for i, (name, username, points) in enumerate(rows):
        label = f"@{username}" if username else name
        lines.append(f"{medals[i] if i < 3 else str(i+1)+'.'} {label} — {points} نقطة")
    await update.effective_message.reply_text("\n".join(lines))


def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN مش موجود في متغيرات البيئة / Secrets.")
    init_db()
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", start))
    app.add_handler(CommandHandler("play", play))
    app.add_handler(CommandHandler("answer", answer_command))
    app.add_handler(CommandHandler("skip", skip))
    app.add_handler(CommandHandler("score", score))
    app.add_handler(CommandHandler("leaderboard", leaderboard))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_answer))
    print("Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
