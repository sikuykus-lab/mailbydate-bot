#!/usr/bin/env python3

import os
"""
MailByDateBot — бот для тренировок с жёсткой мотивацией через буллинг.
Ключ: YOUR_BOT_TOKEN
"""

import asyncio
import aiosqlite
import random
from datetime import datetime, timedelta, time, date
from aiogram import Bot, Dispatcher, F, BaseMiddleware
from aiogram.types import (
    Message, CallbackQuery, TelegramObject,
    InlineKeyboardMarkup, InlineKeyboardButton,
    KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove,
    BotCommand,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ.get("ADMIN_TELEGRAM_ID", "0"))

bot = Bot(token=TOKEN)
dp = Dispatcher(storage=MemoryStorage())
scheduler = AsyncIOScheduler()

# Хранит последнюю категорию атаки, отправленную пользователю (tg_id -> category)
LAST_BULLY_CATEGORY: dict[int, str] = {}

DB = "/opt/mailbydate-bot/mailbydate.db"

# Кнопки нижней панели (как в ServerConsoleBot)
BTN_MY_EX = "Мои упражнения"
BTN_ADD = "Добавить упражнение"
BTN_RATING = "Рейтинг"
BTN_USERS = "👑 Пользователи"
BTN_HELP = "Помощь"
BTN_CLOSE = "Закрыть"

# Баллы: максимум за день одинаков для всех, делится на число упражнений в этот день
DAILY_POINTS_POOL = 20
DAILY_PENALTY_POOL = 10

REMINDER_WINDOWS = {
    "60": (55, 65),
    "30": (25, 35),
    "5": (3, 7),
}

def terms_consent_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Согласен", callback_data="accept_terms_btn")],
    ])


TERMS_CONSENT_TEXT = (
    "⚠️ **Важно — прочитайте перед продолжением**\n\n"
    "Нажимая «Согласен», вы подтверждаете, что **сами несёте полную ответственность** "
    "за своё физическое, психологическое, ментальное и материальное здоровье.\n\n"
    "Автор **не несёт никакой ответственности** — ни за вас, ни за влияние, которое бот может оказать на вас.\n\n"
    "Нажимая «Согласен», вы даёте согласие с пользовательским соглашением и подтверждаете, "
    "что **прочли его**, используя команду **/terms**.\n\n"
    "Если не согласны — не нажимайте кнопку и не используйте бота."
)

TERMS_FULL = (
    "**Пользовательское соглашение бота «Надзиратель»**\n\n"
    "1. **Характер сервиса.** Бот — инструмент самомотивации через жёсткие, грубые, "
    "унизительные и провокационные формулировки. Это **заложено в функционал** намеренно.\n\n"
    "2. **Отказ от ответственности.** Разработчик/администратор бота **не является** "
    "медицинским, психологическим или фитнес-консультантом и **не несёт ответственности** за:\n"
    "— физическое, психологическое, эмоциональное или ментальное состояние пользователя;\n"
    "— последствия тренировок, пропусков тренировок или реакции на сообщения бота;\n"
    "— любой прямой или косвенный ущерб, связанный с использованием бота.\n\n"
    "3. **Ваша ответственность.** Вы подтверждаете, что:\n"
    "— используете бот **добровольно** и **на свой риск**;\n"
    "— вам **исполнилось 18 лет** (или вы достигли возраста совершеннолетия в вашей юрисдикции);\n"
    "— при наличии заболеваний, травм или психологических особенностей **сами оцениваете** "
    "возможность использования бота и при необходимости обращаетесь к врачу/специалисту;\n"
    "— **сами отвечаете** за объём, интенсивность и безопасность любых физических нагрузок;\n"
    "— понимаете, что сообщения бота могут вас **расстроить, разозлить или задеть** — это ожидаемое поведение.\n\n"
    "4. **Нет гарантий.** Бот предоставляется «как есть», без гарантий результата, "
    "мотивации, улучшения формы или иных ожиданий.\n\n"
    "5. **Прекращение использования.** Вы можете в любой момент **прекратить** "
    "использование бота (перестать писать, заблокировать бота, удалить аккаунт Telegram).\n\n"
    "6. **Принятие.** Команда **/yes** означает, что вы **прочитали**, **поняли** и **полностью принимаете** "
    "настоящие условия, освобождаете автора/администратора от претензий, связанных с использованием бота.\n\n"
    "Если не согласны — **не используйте** бота и **не отправляйте** /yes."
)

ALLOWED_WITHOUT_TERMS = {"/start", "/yes", "/terms", "/agreement", "/соглашение"}

DEADLINE_PRESETS = ["07:00", "09:00", "12:00", "15:00", "18:00", "21:00", "23:00"]
GROUP_PRESETS = ["Утро", "День", "Вечер"]

# ==================== БД ====================
async def init_db():
    async with aiosqlite.connect(DB) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                tg_id INTEGER UNIQUE,
                username TEXT,
                status TEXT DEFAULT 'pending',  -- pending/approved/blocked
                rights TEXT DEFAULT 'user',     -- user/admin
                rating INTEGER DEFAULT 0,
                ui_mode TEXT DEFAULT 'keyboard',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # миграция для существующей БД
        try:
            await db.execute("ALTER TABLE users ADD COLUMN ui_mode TEXT DEFAULT 'keyboard'")
        except Exception:
            pass
        try:
            await db.execute("ALTER TABLE users ADD COLUMN terms_accepted INTEGER DEFAULT 0")
        except Exception:
            pass
        try:
            await db.execute("ALTER TABLE users ADD COLUMN terms_accepted_at TEXT")
        except Exception:
            pass
        try:
            await db.execute("ALTER TABLE users ADD COLUMN terms_read INTEGER DEFAULT 0")
        except Exception:
            pass
        try:
            await db.execute("ALTER TABLE exercises ADD COLUMN deadline TEXT")
        except Exception:
            pass
        try:
            await db.execute("ALTER TABLE exercises ADD COLUMN group_name TEXT DEFAULT ''")
        except Exception:
            pass
        await db.execute("UPDATE exercises SET deadline = time WHERE deadline IS NULL AND time IS NOT NULL")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS exercises (
                id INTEGER PRIMARY KEY,
                user_id INTEGER,
                name TEXT,
                days TEXT,           -- "1,3,5" (пн,ср,пт)
                time TEXT,           -- "08:00"
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS completions (
                id INTEGER PRIMARY KEY,
                user_id INTEGER,
                exercise_id INTEGER,
                date TEXT,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS rating_log (
                id INTEGER PRIMARY KEY,
                user_id INTEGER,
                delta INTEGER,
                reason TEXT,
                date TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS bully_effectiveness (
                id INTEGER PRIMARY KEY,
                user_id INTEGER,
                category TEXT,
                completions INTEGER DEFAULT 0,
                last_used TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS reminder_log (
                id INTEGER PRIMARY KEY,
                user_id INTEGER,
                exercise_id INTEGER,
                date TEXT,
                kind TEXT,
                UNIQUE(user_id, exercise_id, date, kind)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS miss_log (
                id INTEGER PRIMARY KEY,
                user_id INTEGER,
                exercise_id INTEGER,
                date TEXT,
                UNIQUE(user_id, exercise_id, date)
            )
        """)
        await db.commit()


def build_user_keyboard(user_id: int) -> ReplyKeyboardMarkup:
    """Нижняя панель — как в ServerConsoleBot."""
    rows = [
        [KeyboardButton(text=BTN_MY_EX), KeyboardButton(text=BTN_ADD)],
        [KeyboardButton(text=BTN_RATING), KeyboardButton(text=BTN_HELP)],
    ]
    if user_id == ADMIN_ID:
        rows.append([KeyboardButton(text=BTN_USERS)])
    rows.append([KeyboardButton(text=BTN_CLOSE)])
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        is_persistent=True,
        selective=False,
    )


HELP_TEXT = (
    "📋 **Команды бота Надзиратель**\n\n"
    "| Команда | Что делает | Доступ |\n"
    "|---------|------------|--------|\n"
    "| `/start` | Вход / показать панель | Все |\n"
    "| `/menu` | Главное меню + кнопки | Approved |\n"
    "| `/keyboard` | Показать кнопки внизу | Approved |\n"
    "| `/hide` | Скрыть кнопки (только команды) | Approved |\n"
    "| `/ex` | Мои упражнения | Approved |\n"
    "| `/add` | Добавить упражнение | Approved |\n"
    "| `/rating` | Рейтинг и позиция | Approved |\n"
    "| `/users` | Пользователи | Admin |\n"
    "| `/help` | Эта таблица | Все |\n"
    "| `/deadlines` | Дедлайны упражнений и групп | Approved |\n"
    "| `/terms` | Условия использования (обязательно до /yes) | Все |\n"
    "| `/yes` | Принять условия (только после /terms) | Все |\n\n"
    "Можно пользоваться **кнопками внизу** или **командами** — как удобнее.\n"
    "Скрыли панель — вернуть: `/keyboard` или `/start`."
)


async def is_terms_accepted(user_id: int) -> bool:
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT terms_accepted FROM users WHERE tg_id=?", (user_id,))
        row = await cur.fetchone()
        return bool(row and row[0])


async def is_terms_read(user_id: int) -> bool:
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT terms_read FROM users WHERE tg_id=?", (user_id,))
        row = await cur.fetchone()
        return bool(row and row[0])


async def mark_terms_read(user_id: int, username: str | None = None):
    uname = username or str(user_id)
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT 1 FROM users WHERE tg_id=?", (user_id,))
        if not await cur.fetchone():
            await db.execute(
                "INSERT INTO users (tg_id, username, status, terms_read) VALUES (?, ?, 'pending', 1)",
                (user_id, uname),
            )
        else:
            await db.execute("UPDATE users SET terms_read=1 WHERE tg_id=?", (user_id,))
        await db.commit()


async def accept_terms(user_id: int):
    async with aiosqlite.connect(DB) as db:
        await db.execute(
            "UPDATE users SET terms_accepted=1, terms_accepted_at=? WHERE tg_id=?",
            (datetime.now().isoformat(), user_id),
        )
        await db.commit()


async def get_user_rating(tg_id: int) -> int:
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT rating FROM users WHERE tg_id=?", (tg_id,))
        row = await cur.fetchone()
        return row[0] if row else 0


def get_tone(rating: int) -> str:
    if rating >= 5:
        return "normal"
    if rating >= 0:
        return "firm"
    if rating >= -10:
        return "harsh"
    return "contempt"


def tone_text(rating: int, normal: str, firm: str | None = None, harsh: str | None = None, contempt: str | None = None) -> str:
    t = get_tone(rating)
    if t == "normal":
        return normal
    if t == "firm":
        return firm or normal
    if t == "harsh":
        return harsh or firm or normal
    return contempt or harsh or firm or normal


def exercise_scheduled_on_day(days_csv: str, weekday: int) -> bool:
    if not days_csv:
        return False
    return str(weekday) in {d.strip() for d in days_csv.split(",") if d.strip()}


def parse_hhmm(text: str):
    try:
        return datetime.strptime(text.strip(), "%H:%M").time()
    except ValueError:
        return None


def exercise_deadline(row) -> str:
    """deadline или legacy time."""
    if len(row) >= 5 and row[4]:
        return row[4]
    return row[2] if len(row) > 2 else "21:00"


async def get_scheduled_today(db, user_id: int, day: date) -> list:
    wd = day.weekday()
    cur = await db.execute(
        "SELECT id, name, time, days, deadline, group_name FROM exercises WHERE user_id=?",
        (user_id,),
    )
    return [row for row in await cur.fetchall() if exercise_scheduled_on_day(row[3], wd)]


async def get_user_groups(db, user_id: int) -> list[str]:
    cur = await db.execute(
        "SELECT DISTINCT group_name FROM exercises WHERE user_id=? AND group_name != ''",
        (user_id,),
    )
    return [r[0] for r in await cur.fetchall()]


def deadline_keyboard(prefix: str, ex_id: int | None = None, group: str | None = None) -> InlineKeyboardMarkup:
    rows = []
    row = []
    for t in DEADLINE_PRESETS:
        if group:
            cb = f"{prefix}g:{group}:{t.replace(':', '')}"
        elif ex_id is not None:
            cb = f"{prefix}{ex_id}:{t.replace(':', '')}"
        else:
            cb = f"{prefix}{t.replace(':', '')}"
        row.append(InlineKeyboardButton(text=t, callback_data=cb))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    if ex_id is not None:
        rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="deadline_menu")])
    elif group:
        rows.append([InlineKeyboardButton(text="◀️ К группам", callback_data="deadline_groups")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def calc_points_for_completion(scheduled_count: int) -> int:
    if scheduled_count <= 0:
        return 5
    return max(1, round(DAILY_POINTS_POOL / scheduled_count))


def calc_penalty_for_miss(scheduled_count: int) -> int:
    if scheduled_count <= 0:
        return DAILY_PENALTY_POOL
    return max(1, round(DAILY_PENALTY_POOL / scheduled_count))


async def complete_exercise(tg_id: int, ex_id: int) -> tuple[bool, str, int]:
    """Отметить выполнение. Возвращает (ok, message, points)."""
    today = datetime.now().date().isoformat()
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT id, username, rating FROM users WHERE tg_id=?", (tg_id,))
        row = await cur.fetchone()
        if not row:
            return False, "Нет доступа.", 0
        uid, uname, rating = row

        cur = await db.execute(
            "SELECT 1 FROM completions WHERE user_id=? AND exercise_id=? AND date=?",
            (uid, ex_id, today),
        )
        if await cur.fetchone():
            return False, "Уже отмечено сегодня.", 0

        scheduled = await get_scheduled_today(db, uid, datetime.now().date())
        scheduled_count = len(scheduled)
        points = calc_points_for_completion(scheduled_count)

        await db.execute(
            "INSERT INTO completions (user_id, exercise_id, date) VALUES (?, ?, ?)",
            (uid, ex_id, today),
        )
        new_rating = rating + points
        await db.execute("UPDATE users SET rating=? WHERE id=?", (new_rating, uid))
        await db.execute(
            "INSERT INTO rating_log (user_id, delta, reason, date) VALUES (?, ?, ?, ?)",
            (uid, points, f"completion ex={ex_id} sched={scheduled_count}", today),
        )

        category = LAST_BULLY_CATEGORY.pop(tg_id, None)
        if category:
            await db.execute(
                "INSERT INTO bully_effectiveness (user_id, category, completions, last_used) VALUES (?, ?, 1, ?)",
                (uid, category, datetime.now().isoformat()),
            )

        await db.commit()

        cur = await db.execute("SELECT tg_id FROM users WHERE status='approved' AND terms_accepted=1")
        for (other_id,) in await cur.fetchall():
            if other_id != tg_id:
                try:
                    await bot.send_message(
                        other_id,
                        f"🔥 @{uname} выполнил упражнение! +{points}. Молодец.",
                    )
                except Exception:
                    pass

    return True, f"Отмечено! +{points} (сегодня {scheduled_count} упражн. в плане).", points


class TermsMiddleware(BaseMiddleware):
    async def __call__(self, handler, event: TelegramObject, data: dict):
        user = None
        if isinstance(event, Message):
            user = event.from_user
            text = (event.text or "").strip()
            cmd = text.split()[0].lower().split("@")[0] if text.startswith("/") else None
            if cmd in ALLOWED_WITHOUT_TERMS:
                return await handler(event, data)
        elif isinstance(event, CallbackQuery):
            user = event.from_user
            if user and user.id == ADMIN_ID and event.data and (
                event.data.startswith("approve:") or event.data.startswith("reject:")
            ):
                return await handler(event, data)

        if user and not await is_terms_accepted(user.id):
            if isinstance(event, Message):
                await event.answer(TERMS_SHORT, parse_mode="Markdown")
            elif isinstance(event, CallbackQuery):
                await event.answer("Сначала /terms и /yes", show_alert=True)
            return None
        return await handler(event, data)


async def ensure_user_access(user_id: int, username: str | None = None) -> tuple[bool, int]:
    """Проверка доступа. Админ всегда approved."""
    uname = username or str(user_id)
    async with aiosqlite.connect(DB) as db:
        if user_id == ADMIN_ID:
            await db.execute("""
                INSERT INTO users (tg_id, username, status, rights, rating)
                VALUES (?, ?, 'approved', 'admin', COALESCE((SELECT rating FROM users WHERE tg_id=?), 0))
                ON CONFLICT(tg_id) DO UPDATE SET status='approved', rights='admin'
            """, (ADMIN_ID, uname, ADMIN_ID))
            cur = await db.execute("SELECT rating FROM users WHERE tg_id=?", (ADMIN_ID,))
            rating = (await cur.fetchone())[0]
            await db.commit()
            return True, rating

        cur = await db.execute("SELECT status, rating FROM users WHERE tg_id=?", (user_id,))
        row = await cur.fetchone()
        if not row or row[0] != "approved":
            return False, 0
        return True, row[1]


async def set_ui_mode(user_id: int, mode: str):
    async with aiosqlite.connect(DB) as db:
        await db.execute("UPDATE users SET ui_mode=? WHERE tg_id=?", (mode, user_id))
        await db.commit()


async def show_panel(message: Message, user_id: int, rating: int, *, force_keyboard: bool = False):
    """Показать нижнюю панель или только текст (режим commands)."""
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT ui_mode FROM users WHERE tg_id=?", (user_id,))
        row = await cur.fetchone()
        ui_mode = row[0] if row else "keyboard"

    text = tone_text(
        rating,
        f"Панель активна. Рейтинг: {rating}",
        f"Панель. Рейтинг {rating}.",
        f"Ну вот, рейтинг {rating}. Панель.",
        f"Рейтинг {rating}. Панель, если ещё не сдох.",
    )
    if force_keyboard or ui_mode != "commands":
        await set_ui_mode(user_id, "keyboard")
        await message.answer(text, reply_markup=build_user_keyboard(user_id))
    else:
        await message.answer(text + "\n\nКнопки скрыты. /keyboard — показать панель.")


async def setup_bot_commands():
    await bot.set_my_commands([
        BotCommand(command="start", description="Вход / панель"),
        BotCommand(command="terms", description="Условия использования"),
        BotCommand(command="yes", description="Принять условия"),
        BotCommand(command="menu", description="Главное меню"),
        BotCommand(command="keyboard", description="Показать кнопки"),
        BotCommand(command="hide", description="Скрыть кнопки"),
        BotCommand(command="ex", description="Мои упражнения"),
        BotCommand(command="add", description="Добавить упражнение"),
        BotCommand(command="rating", description="Рейтинг"),
        BotCommand(command="deadlines", description="Дедлайны упражнений"),
        BotCommand(command="terms", description="Условия (до /yes)"),
        BotCommand(command="help", description="Список команд"),
    ])


# ==================== УТИЛИТЫ БУЛЛИНГА ====================
# Бот = НАДЗИРАТЕЛЬ.
# Характер: Унизить, унизить и ещё раз унизить. Не за что унизить — найдём за что.
# Буллинг включается ТОЛЬКО если:
#   - рейтинг < 0, ИЛИ
#   - пользователь пропустил хотя бы 1 день занятий.
# Если человек стабильно занимается и рейтинг ≥ 0 — бот молчит (никаких негативных комментариев).

BULLY_INTENSITY = {
    "low": [
        "Ты опять сливаешь, {name}. Рейтинг {rating}. Я уже тебя запомнил, урод.",
        "Слабак. {missed} пропусков. Я веду счёт, тварь.",
        "{name}, ты позор. -10. И это только начало, мудак.",
        "Опять 'завтра'. Ты уже сам себе не веришь, жалкий.",
        "Ты думаешь, кнопка 'выполнил' сама нажмётся? Рейтинг {rating}, пиздец.",
        "Смотри на {rating}. Это не рейтинг. Это твоя цена, ничтожество.",
        "Ты пропустил {missed} раз. Я это фиксирую, безвольный.",
        "Даже если бы ты был вещью — ты бы уже сломался от своей лени.",
        "{name}, ты не пропускаешь. Ты показываешь, что ты — тряпка.",
        "Рейтинг {rating}. Честно. Как и твоя дисциплина, которой нет.",
    ],
    "medium": [
        "Опять? Ты серьёзно думаешь, что я это потерплю, {name}? {rating}.",
        "Ты меня уже достал, урод. Ещё один пропуск — и я начну по-настоящему.",
        "Нытьё не принимается. Жми 'выполнил' или заткнись, слабак.",
        "Второй день подряд сливаешь. Я это заметил, безмозглый.",
        "{name}, ты не забыл про свои упражнения? Или просто трус?",
        "Твой календарь уже пишет тебе приговор. А я — подтверждаю, пиздец.",
        "{missed} пропусков подряд. Это уже не случайность. Это ты, тварь.",
        "Рейтинг {rating}. На твоём месте я бы уже удалил бота и смирился с тем, что я — ноль.",
        "Ты не тренируешься. Ты просто существуешь и занимаешь место, как мебель.",
        "Я добавил тебя в список тех, кто сам себя обманывает каждый день.",
        "'Я устал' — это не причина. Это отговорка. И меня они не интересуют, жалкий.",
        "Смотри на свой рейтинг и пойми: я не собираюсь тебя жалеть, урод.",
    ],
    "high": [
        "Ты думаешь, что справишься? Смешно, {name}.",
        "Продолжай пропускать, тварь. Я с удовольствием буду тебя ломать каждый день.",
        "Твой рейтинг — это зеркало. А воли у тебя нет, безвольный.",
        "4 дня не трогаешь упражнения. Я бы на твоём месте уже не вставал с пола, пиздец.",
        "{name}, ты не человек. Ты материал для моей работы, ничтожество.",
        "{missed} пропусков. Я уже не думаю, что это лень. Я думаю, что это твоя суть.",
        "Рейтинг {rating}. Это не число. Это приговор, мудак.",
        "Ты не слабак. Ты трус, который врёт себе каждое утро, жалкий.",
        "Я составляю досье на тебя. Хочешь, зачитаю, урод?",
        "Ты пропускаешь так часто, что я начинаю думать: а может, ты просто не способен, тварь?",
        "Твой рейтинг падает быстрее, чем твоё самоуважение. А оно уже на нуле.",
        "Продолжай. Я уже жду, как ты будешь оправдываться через месяц, безмозглый.",
    ],
    "rage": [
        "ТЫ УЖЕ 3 ДНЯ ПРОПУСКАЕШЬ, ТВАРЬ. Я ТЕБЯ НЕ ЖАЛЕЮ.",
        "{name}, ты не человек. Ты ошибка, которую я фиксирую. -10, урод.",
        "Если ты не начнёшь — я буду писать тебе каждый час. И я не шучу, пиздец.",
        "{missed} раз подряд. Ты думаешь, я забуду? Я ничего не забываю, жалкий.",
        "ТЫ ТРЕТИЙ ДЕНЬ СЛИВАЕШЬ. Я НАЧИНАЮ ДУМАТЬ, ЧТО ТЫ ПРОСТО НИЧТОЖЕСТВО.",
        "{name}, ты не ленивый. Ты просто трус. И я это вижу насквозь.",
        "Ты пропустил {missed} тренировок. Я бы на твоём месте уже не жил с собой, тварь.",
        "ТЫ ДУМАЕШЬ, ЧТО ТАК МОЖНО ЖИТЬ? Я ТЕБЯ СЕЙЧАС РАЗБЕРУ ПО КОСТОЧКАМ.",
        "{name}, ты не слабак. Ты пустое место. И я это записал, урод.",
        "4 дня без движений. Я начинаю думать, что ты специально меня провоцируешь, мудак.",
        "ТЫ ПРОПУСТИЛ {missed} РАЗ. ЭТО УЖЕ НЕ ЛЕНЬ. ЭТО ТВОЯ СУТЬ, БЛЯДЬ.",
        "Если ты сейчас не нажмёшь 'выполнил' — я начну писать тебе каждые 30 минут. Это не угроза. Это обещание, тварь.",
        "Ты не просто пропускаешь. Ты показываешь мне, что ты — ноль, жалкий.",
        "Рейтинг {rating}. Это уже не рейтинг. Это твоя могила, пиздец.",
    ],
}

# === КАТЕГОРИИ АТАК НАДЗИРАТЕЛЯ (для анализа эффективности) ===
BULLY_CATEGORIES = {
    "fear_of_failure": [
        "Ты боишься, что если начнёшь — выяснится, что ты действительно слабак. Поэтому и не начинаешь, трус.",
        "Ты не 'попробуешь'. Ты уже пробовал. И провалился. И будешь проваливаться, пока не сломаешься.",
        "Ты думаешь, что 'я постараюсь' — это что-то значит? Нет. Только результат, жалкий.",
        "Ты не боишься боли. Ты боишься усилий. И это делает тебя ещё более жалким.",
    ],
    "self_pity": [
        "Твоя жалость к себе — это твоя камера. И я — твой надзиратель, урод.",
        "Ты сам себя ненавидишь за то, что не можешь встать. И правильно делаешь, {name}.",
        "Ты каждый день доказываешь мне, что ты не способен. Продолжай, тварь.",
        "Ты живёшь одну и ту же жизнь каждый день. И удивляешься, почему всё стоит на месте. Потому что ты — на месте.",
    ],
    "lack_of_balls": [
        "Ты смотришь на других и думаешь 'вот бы так'. А другие просто встают. А ты — нет, потому что у тебя нет яиц.",
        "Ты не 'занят'. Ты просто боишься начать, потому что боишься, что не справишься, трус.",
        "Ты не жертва обстоятельств. Ты жертва собственного выбора каждый блядский день, жалкий.",
        "Ты хочешь результат, но не хочешь процесса. Так не работает, {name}. Ты просто трус.",
    ],
    "daily_self_deception": [
        "Ты каждый вечер говоришь себе 'завтра'. И каждое утро просыпаешься тем же самым ничтожеством.",
        "Ты уже сто раз себе врал про 'с понедельника'. Я больше не верю ни одному твоему слову, тварь.",
        "Ты не 'начнёшь с понедельника'. Ты уже сто раз начал и сто раз слил. Я это записал, пиздец.",
        "Ты сам себя обманываешь, что 'завтра будет легче'. Нет. Завтра будет так же, потому что ты — ты.",
    ],
    "comfort_in_weakness": [
        "Ты не ленивый. Ты просто каждый день выбираешь оставаться слабым, потому что тебе так удобно, тварь.",
        "Твоя проблема не во времени. Твоя проблема в том, что тебе удобно быть жалким, {name}.",
        "Ты не тренируешься не потому что 'тяжело'. А потому что тебе комфортно быть ничтожеством, пиздец.",
        "Каждый день ты выбираешь между 'стать лучше' и 'остаться таким же'. Ты всегда выбираешь второе, безмозглый.",
    ],
    "no_discipline_character": [
        "Твоя лень — это не черта. Это твой ежедневный выбор. И ты его делаешь, потому что ты слабак.",
        "Ты не 'устал'. Ты просто не хочешь напрягаться. И я не собираюсь это терпеть, урод.",
        "Ты не 'попробуешь завтра'. Ты уже сто раз попробовал и сто раз сдал. Я веду счёт, урод.",
        "'Я просто ленивый' — это не оправдание. Это твоё признание, что ты сам себя сломал, тварь.",
    ],
    "ego_destruction": [
        "Я здесь не для того, чтобы тебя жалеть. Я здесь для того, чтобы тебя сломать, {name}.",
        "Ты каждый раз, когда пропускаешь, подтверждаешь мне, что я прав: ты — ничтожество.",
        "Ты думаешь, что 'я не в настроении' — это нормальная причина? Нет. Это твоя слабость, тварь.",
        "Ты уже столько раз сдал, что я начинаю думать: а может, ты просто не хочешь быть лучше?",
    ],
    "future_regret": [
        "Ты не ждёшь момента. Ты ждёшь, когда уже будет слишком поздно, и тогда сможешь сказать 'я пытался'.",
        "Ты каждый день просыпаешься и выбираешь быть тем же самым. Я бы на твоём месте уже сдох от стыда.",
        "Твоя жизнь не двигается, потому что ты сам её тормозишь своей ленью. И ты это знаешь.",
        "Ты не ждёшь мотивации. Ты ждёшь, когда кто-то другой сделает тебя сильным. Никто не придёт, жалкий.",
    ],
}

def get_bully_message(name: str, rating: int, missed_streak: int):
    """
    Возвращает (message, category_or_none).
    category — только для truth-уровня (для анализа, что работает на человека).
    """
    # 50% шанс выдать targeted truth из конкретной категории
    if missed_streak > 0 and random.random() < 0.50:
        category = random.choice(list(BULLY_CATEGORIES.keys()))
        template = random.choice(BULLY_CATEGORIES[category])
        msg = template.format(name=name, rating=rating, missed=missed_streak)
        return msg, category

    if missed_streak >= 3 or rating < -30:
        template = random.choice(BULLY_INTENSITY["rage"])
    elif rating < 0:
        template = random.choice(BULLY_INTENSITY["low"])
    elif rating < 20:
        template = random.choice(BULLY_INTENSITY["medium"])
    else:
        template = random.choice(BULLY_INTENSITY["high"])

    msg = template.format(name=name, rating=rating, missed=missed_streak)
    return msg, None

# ==================== FSM ====================
class Reg(StatesGroup):
    waiting_approval = State()

class AddEx(StatesGroup):
    name = State()
    choosing_days = State()
    choosing_deadline = State()
    custom_deadline = State()
    choosing_group = State()
    custom_group = State()

# ==================== РЕГИСТРАЦИЯ ====================
@dp.message(F.text == "/start")
async def start(m: Message, state: FSMContext):
    uid = m.from_user.id
    uname = m.from_user.username or m.from_user.first_name

    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT status, terms_accepted FROM users WHERE tg_id=?", (uid,))
        row = await cur.fetchone()
        if not row:
            await db.execute(
                "INSERT INTO users (tg_id, username, status) VALUES (?, ?, 'pending')",
                (uid, uname),
            )
            await db.commit()
            row = ("pending", 0)

    if not row[1]:
        await m.answer(TERMS_CONSENT_TEXT, reply_markup=terms_consent_keyboard(), parse_mode="Markdown")
        return

    if uid == ADMIN_ID:
        ok, rating = await ensure_user_access(uid, uname)
        await show_panel(m, uid, rating, force_keyboard=True)
        return

    status = row[0]
    if status == "approved":
        async with aiosqlite.connect(DB) as db:
            cur = await db.execute("SELECT rating FROM users WHERE tg_id=?", (uid,))
            rating = (await cur.fetchone())[0]
        await show_panel(m, uid, rating, force_keyboard=True)
    elif status == "pending":
        await m.answer("Жди подтверждения.")
    else:
        await m.answer("Ты заблокирован.")


@dp.message(F.text.in_({"/terms", "/agreement", "/соглашение"}))
async def cmd_terms(m: Message):
    await mark_terms_read(m.from_user.id, m.from_user.username or m.from_user.first_name)
    await m.answer(TERMS_FULL, parse_mode="Markdown")
    await m.answer(
        "Если вы **прочитали** и **согласны** с условиями — нажмите кнопку ниже.\n"
        "Если не согласны — просто не используйте бота.",
        reply_markup=terms_consent_keyboard(),
        parse_mode="Markdown",
    )


@dp.message(F.text == "/yes")
async def cmd_yes(m: Message):
    uid = m.from_user.id
    uname = m.from_user.username or m.from_user.first_name

    read = await is_terms_read(uid)
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT status FROM users WHERE tg_id=?", (uid,))
        row = await cur.fetchone()
        if not row:
            await db.execute(
                "INSERT INTO users (tg_id, username, status) VALUES (?, ?, 'pending')",
                (uid, uname),
            )
            await db.commit()
            status = "pending"
        else:
            status = row[0]

    await accept_terms(uid)
    if read:
        await m.answer(
            "✅ Условия приняты. Вы подтвердили добровольное использование бота на свой риск.",
            parse_mode="Markdown",
        )
    else:
        await m.answer(
            "✅ Принято.\n\n"
            "Вы не читали полное соглашение — это ваша ответственность. "
            "Если что-то пойдёт не так — сами виноваты.",
            parse_mode="Markdown",
        )

    if uid == ADMIN_ID:
        ok, rating = await ensure_user_access(uid, uname)
        await show_panel(m, uid, rating, force_keyboard=True)
        return

    if status == "approved":
        async with aiosqlite.connect(DB) as db:
            cur = await db.execute("SELECT rating FROM users WHERE tg_id=?", (uid,))
            rating = (await cur.fetchone())[0]
        await show_panel(m, uid, rating, force_keyboard=True)
    elif status == "pending":
        # уведомить админа о новом запросе, если ещё не было
        async with aiosqlite.connect(DB) as db:
            cur = await db.execute("SELECT status FROM users WHERE tg_id=?", (uid,))
            if (await cur.fetchone())[0] == "pending":
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [
                        InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"approve:{uid}"),
                        InlineKeyboardButton(text="❌ Отказать", callback_data=f"reject:{uid}"),
                    ]
                ])
                try:
                    await bot.send_message(
                        ADMIN_ID,
                        f"🆕 Запрос на регистрацию (условия приняты):\n@{m.from_user.username} ({uid})",
                        reply_markup=kb,
                    )
                except Exception:
                    pass
        await m.answer("Жди подтверждения доступа.")
    else:
        await m.answer("Доступ заблокирован.")


@dp.callback_query(F.data == "accept_terms_btn")
async def cb_accept_terms(c: CallbackQuery):
    uid = c.from_user.id
    uname = c.from_user.username or c.from_user.first_name

    await accept_terms(uid)

    # Если это первый раз — уведомляем админа (как в cmd_yes)
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT status FROM users WHERE tg_id=?", (uid,))
        row = await cur.fetchone()
        status = row[0] if row else "pending"

    if uid == ADMIN_ID:
        ok, rating = await ensure_user_access(uid, uname)
        await c.message.edit_text("✅ Условия приняты.")
        await show_panel(c.message, uid, rating, force_keyboard=True)
        await c.answer()
        return

    if status == "approved":
        async with aiosqlite.connect(DB) as db:
            cur = await db.execute("SELECT rating FROM users WHERE tg_id=?", (uid,))
            rating = (await cur.fetchone())[0]
        await c.message.edit_text("✅ Условия приняты.")
        await show_panel(c.message, uid, rating, force_keyboard=True)
    elif status == "pending":
        # уведомить админа, если ещё не было
        async with aiosqlite.connect(DB) as db:
            cur = await db.execute("SELECT status FROM users WHERE tg_id=?", (uid,))
            if (await cur.fetchone())[0] == "pending":
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [
                        InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"approve:{uid}"),
                        InlineKeyboardButton(text="❌ Отказать", callback_data=f"reject:{uid}"),
                    ]
                ])
                try:
                    await bot.send_message(
                        ADMIN_ID,
                        f"🆕 Запрос на регистрацию (условия приняты):\n@{c.from_user.username} ({uid})",
                        reply_markup=kb,
                    )
                except Exception:
                    pass
        await c.message.edit_text("✅ Условия приняты.\n\nЖди подтверждения доступа.")
    else:
        await c.message.edit_text("Доступ заблокирован.")
    await c.answer()


@dp.message(F.text.in_({"/menu", "/keyboard", "/panel"}))
async def menu(m: Message):
    ok, rating = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        await m.answer("Нет доступа.")
        return
    await show_panel(m, m.from_user.id, rating, force_keyboard=True)


@dp.message(F.text.in_({"/hide", "/close", "/скрыть"}))
async def hide_keyboard(m: Message):
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        await m.answer("Нет доступа.")
        return
    await set_ui_mode(m.from_user.id, "commands")
    await m.answer(
        "Панель скрыта. Управление через команды: /ex /add /rating\n"
        "Вернуть кнопки: /keyboard или /start",
        reply_markup=ReplyKeyboardRemove(),
    )


# ==================== КОМАНДЫ (дублируют кнопки) ====================
@dp.message(F.text.in_({"/ex", "/exercises", "/мои"}))
async def cmd_exercises(m: Message):
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        await m.answer("Нет доступа.")
        return
    await my_ex_from_message(m)


@dp.message(F.text.in_({"/add", "/new", "/добавить"}))
async def cmd_add(m: Message, state: FSMContext):
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        await m.answer("Нет доступа.")
        return
    await add_ex_start_from_message(m, state)


@dp.message(F.text.in_({"/rating", "/score", "/рейтинг"}))
async def cmd_rating(m: Message):
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        await m.answer("Нет доступа.")
        return
    await show_rating(m.from_user.id, m)


@dp.message(F.text.in_({"/users", "/список"}))
async def cmd_users(m: Message):
    if m.from_user.id != ADMIN_ID:
        return
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        return
    await admin_users_from_message(m)


@dp.message(F.text.in_({"/help", "/commands", "/команды", "/помощь"}))
async def cmd_help(m: Message):
    await m.answer(HELP_TEXT, parse_mode="Markdown")


async def my_ex_from_message(m: Message):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("""
            SELECT e.id, e.name, e.time, e.days, e.deadline, e.group_name
            FROM exercises e JOIN users u ON e.user_id = u.id 
            WHERE u.tg_id=?
        """, (m.from_user.id,))
        exs = await cur.fetchall()

    if not exs:
        rating = await get_user_rating(m.from_user.id)
        msg = tone_text(rating, "У тебя пока нет упражнений. /add", None, "Нет упражнений. /add", "Даже упражнений нет. /add")
        await m.answer(msg)
        return

    kb = []
    for ex in exs:
        dl = ex[4] or ex[2]
        grp = f" [{ex[5]}]" if ex[5] else ""
        kb.append([InlineKeyboardButton(
            text=f"{ex[1]} — до {dl}{grp}",
            callback_data=f"done_{ex[0]}",
        )])
    kb.append([InlineKeyboardButton(text="⚙️ Дедлайны", callback_data="deadline_menu")])
    rating = await get_user_rating(m.from_user.id)
    msg = tone_text(
        rating,
        "Твои упражнения. Нажми «выполнил»:\n/deadlines — настроить сроки",
        "Упражнения. Выполняй:",
        "Ну вот твои упражнения. Жми «выполнил».",
        "Упражнения. Выполняй, раз взялся.",
    )
    await m.answer(msg, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))


async def add_ex_start_from_message(m: Message, state: FSMContext):
    rating = await get_user_rating(m.from_user.id)
    msg = tone_text(rating, "Название упражнения:", None, "Ну давай, название:", "Название, если ещё не забыл.")
    await m.answer(msg)
    await state.set_state(AddEx.name)


async def show_rating(user_id: int, message_or_callback):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT rating FROM users WHERE tg_id=?", (user_id,))
        row = await cur.fetchone()
        if not row:
            await message_or_callback.answer("Нет доступа.")
            return
        rating = row[0]

        # Позиция
        cur = await db.execute("SELECT tg_id FROM users WHERE status='approved' ORDER BY rating DESC")
        all_ratings = await cur.fetchall()
        pos = next((i+1 for i, (tid,) in enumerate(all_ratings) if tid == user_id), 0)

    text = f"Твой рейтинг: **{rating}**\nПозиция: **{pos}**"
    if isinstance(message_or_callback, Message):
        await message_or_callback.answer(text, parse_mode="Markdown")
    else:
        await message_or_callback.message.edit_text(text)


async def admin_users_from_message(m: Message):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT tg_id, username, status, rights, rating FROM users WHERE tg_id != ?", (ADMIN_ID,))
        users = await cur.fetchall()

    kb = []
    for u in users:
        tg_id, uname, status, rights, rating = u
        kb.append([InlineKeyboardButton(
            text=f"@{uname} | {status} | {rights} | {rating}",
            callback_data=f"user_{tg_id}"
        )])
    await m.answer("Пользователи:", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))


# ==================== АДМИН — быстрые подтверждения ====================
@dp.callback_query(F.data.startswith(("approve:", "reject:")))
async def handle_approval(c: CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return

    action, user_tg_id = c.data.split(":", 1)
    user_tg_id = int(user_tg_id)

    new_status = "approved" if action == "approve" else "blocked"
    async with aiosqlite.connect(DB) as db:
        await db.execute("UPDATE users SET status=? WHERE tg_id=?", (new_status, user_tg_id))
        await db.commit()

        cur = await db.execute("SELECT username FROM users WHERE tg_id=?", (user_tg_id,))
        row = await cur.fetchone()
        uname = row[0] if row else str(user_tg_id)

    # Редактируем сообщение админу
    text = f"{'✅ Подтверждён' if action == 'approve' else '❌ Отклонён'}: @{uname} ({user_tg_id})"
    await c.message.edit_text(text)

    # Уведомляем пользователя
    try:
        if action == "approve":
            terms_ok = await is_terms_accepted(user_tg_id)
            if terms_ok:
                await bot.send_message(
                    user_tg_id,
                    "✅ Доступ подтверждён.",
                    reply_markup=build_user_keyboard(user_tg_id),
                )
                await bot.send_message(user_tg_id, "Панель активна. Рейтинг: 0")
            else:
                await bot.send_message(
                    user_tg_id,
                    "✅ Доступ подтверждён.\n\n"
                    "Перед использованием прими условия:\n/terms — прочитать\n/yes — принять",
                )
        else:
            await bot.send_message(user_tg_id, "❌ Доступ отклонён.")
    except:
        pass

    await c.answer("Готово")


# ==================== АДМИН ====================
@dp.callback_query(F.data == "admin_users")
async def admin_users(c: CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT tg_id, username, status, rights, rating FROM users WHERE tg_id != ?", (ADMIN_ID,))
        users = await cur.fetchall()

    kb = []
    for u in users:
        tg_id, uname, status, rights, rating = u
        kb.append([InlineKeyboardButton(
            text=f"@{uname} | {status} | {rights} | {rating}",
            callback_data=f"user_{tg_id}"
        )])
    await c.message.edit_text("Пользователи:", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))

@dp.callback_query(F.data.startswith("user_"))
async def user_card(c: CallbackQuery):
    if c.from_user.id != ADMIN_ID: return
    tg_id = int(c.data.split("_")[1])
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,))
        u = await cur.fetchone()
        cur2 = await db.execute("SELECT name, days, time FROM exercises WHERE user_id=(SELECT id FROM users WHERE tg_id=?)", (tg_id,))
        exs = await cur2.fetchall()

    text = f"Пользователь {u[2]} ({u[1]})\nСтатус: {u[3]}\nПрава: {u[4]}\nРейтинг: {u[5]}"
    text += "\nУпражнения:\n" + "\n".join([f"• {e[0]} ({e[1]}) в {e[2]}" for e in exs]) if exs else "\nУпражнений нет"

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Заблокировать", callback_data=f"block_{tg_id}")],
        [InlineKeyboardButton(text="Разблокировать", callback_data=f"unblock_{tg_id}")],
        [InlineKeyboardButton(text="Сменить права", callback_data=f"rights_{tg_id}")],
        [InlineKeyboardButton(text="Редактировать упражнения", callback_data=f"edit_ex_{tg_id}")],
        [InlineKeyboardButton(text="◀️ Назад к списку", callback_data="admin_users")],
    ])
    await c.message.edit_text(text, reply_markup=kb)

@dp.callback_query(F.data.startswith(("block_", "unblock_")))
async def block_unblock(c: CallbackQuery):
    if c.from_user.id != ADMIN_ID: return
    action, tg_id = c.data.split("_")
    new_status = "blocked" if action == "block" else "approved"
    async with aiosqlite.connect(DB) as db:
        await db.execute("UPDATE users SET status=? WHERE tg_id=?", (new_status, int(tg_id)))
        await db.commit()
    await c.answer("Готово")
    await admin_users(c)

# ==================== ДОБАВЛЕНИЕ УПРАЖНЕНИЙ ====================
async def _ask_deadline(target, state: FSMContext):
    kb = deadline_keyboard("adddl_")
    kb.inline_keyboard.append([InlineKeyboardButton(text="⌨️ Своё время", callback_data="adddl_custom")])
    await target.answer(
        "⏰ **До какого времени** нужно выполнить?\n"
        "Напоминания придут за 60, 30 и 5 минут до дедлайна.",
        reply_markup=kb,
        parse_mode="Markdown",
    )
    await state.set_state(AddEx.choosing_deadline)


async def _ask_group(target, state: FSMContext, user_id: int):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT id FROM users WHERE tg_id=?", (user_id,))
        uid = (await cur.fetchone())[0]
        groups = await get_user_groups(db, uid)

    rows = [[InlineKeyboardButton(text="Без группы", callback_data="addgrp_")]]
    for g in GROUP_PRESETS:
        rows.append([InlineKeyboardButton(text=f"📁 {g}", callback_data=f"addgrp_{g}")])
    for g in groups:
        if g not in GROUP_PRESETS:
            rows.append([InlineKeyboardButton(text=f"📁 {g}", callback_data=f"addgrp_{g}")])
    rows.append([InlineKeyboardButton(text="✏️ Новая группа", callback_data="addgrp_new")])
    await target.answer(
        "📁 **Группа** (необязательно): упражнения в одной группе можно менять дедлайн разом через /deadlines",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        parse_mode="Markdown",
    )
    await state.set_state(AddEx.choosing_group)


async def _save_new_exercise(user_id: int, data: dict) -> str:
    deadline = data["deadline"]
    group = data.get("group_name", "") or ""
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT id FROM users WHERE tg_id=?", (user_id,))
        uid = (await cur.fetchone())[0]
        await db.execute(
            "INSERT INTO exercises (user_id, name, days, time, deadline, group_name) VALUES (?, ?, ?, ?, ?, ?)",
            (uid, data["name"], ",".join(map(str, sorted(data["days"]))), deadline, deadline, group),
        )
        await db.commit()
    grp = f", группа «{group}»" if group else ""
    return f"✅ «{data['name']}» — выполнить до **{deadline}**{grp}"


@dp.callback_query(F.data == "add_ex")
async def add_ex_start(c: CallbackQuery, state: FSMContext):
    rating = await get_user_rating(c.from_user.id)
    msg = tone_text(rating, "Название упражнения:", None, "Ну давай, название:", "Название, если ещё не забыл.")
    await c.message.answer(msg)
    await state.set_state(AddEx.name)


@dp.message(AddEx.name)
async def add_ex_name(m: Message, state: FSMContext):
    await state.update_data(name=m.text, days=set())
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Пн", callback_data="day_0"), InlineKeyboardButton(text="Вт", callback_data="day_1")],
        [InlineKeyboardButton(text="Ср", callback_data="day_2"), InlineKeyboardButton(text="Чт", callback_data="day_3")],
        [InlineKeyboardButton(text="Пт", callback_data="day_4"), InlineKeyboardButton(text="Сб", callback_data="day_5")],
        [InlineKeyboardButton(text="Вс", callback_data="day_6")],
        [InlineKeyboardButton(text="Готово", callback_data="days_done")],
    ])
    await m.answer("Выбери дни недели (нажимай для вкл/выкл):", reply_markup=kb)
    await state.set_state(AddEx.choosing_days)


@dp.callback_query(AddEx.choosing_days, F.data.startswith("day_"))
async def toggle_day(c: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    days = set(data.get("days") or [])
    if isinstance(days, list):
        days = set(days)
    d = int(c.data.split("_")[1])
    if d in days:
        days.remove(d)
    else:
        days.add(d)
    await state.update_data(days=days)
    await c.answer("+" if d in days else "-")


@dp.callback_query(AddEx.choosing_days, F.data == "days_done")
async def add_days_done(c: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data.get("days"):
        await c.answer("Выбери хотя бы один день", show_alert=True)
        return
    await _ask_deadline(c.message, state)


@dp.callback_query(AddEx.choosing_deadline, F.data.startswith("adddl_"))
async def add_pick_deadline(c: CallbackQuery, state: FSMContext):
    part = c.data.removeprefix("adddl_")
    if part == "custom":
        await c.message.answer("Введи время дедлайна (HH:MM), например 19:30:")
        await state.set_state(AddEx.custom_deadline)
        await c.answer()
        return
    hh, mm = part[:2], part[2:]
    await state.update_data(deadline=f"{hh}:{mm}")
    await _ask_group(c.message, state, c.from_user.id)
    await c.answer()


@dp.message(AddEx.custom_deadline)
async def add_custom_deadline(m: Message, state: FSMContext):
    t = parse_hhmm(m.text or "")
    if not t:
        await m.answer("Формат HH:MM, например 19:30")
        return
    await state.update_data(deadline=t.strftime("%H:%M"))
    await _ask_group(m, state, m.from_user.id)


@dp.callback_query(AddEx.choosing_group, F.data.startswith("addgrp_"))
async def add_pick_group(c: CallbackQuery, state: FSMContext):
    grp = c.data.removeprefix("addgrp_")
    if grp == "new":
        await c.message.answer("Название новой группы (например «После работы»):")
        await state.set_state(AddEx.custom_group)
        await c.answer()
        return
    await state.update_data(group_name=grp)
    data = await state.get_data()
    msg = await _save_new_exercise(c.from_user.id, data)
    await state.clear()
    await c.message.answer(msg, parse_mode="Markdown")


@dp.message(AddEx.custom_group)
async def add_custom_group(m: Message, state: FSMContext):
    grp = (m.text or "").strip()[:40]
    if not grp:
        await m.answer("Введи название группы")
        return
    await state.update_data(group_name=grp)
    data = await state.get_data()
    msg = await _save_new_exercise(m.from_user.id, data)
    await state.clear()
    await m.answer(msg, parse_mode="Markdown")


# ==================== ДЕДЛАЙНЫ ====================
@dp.message(F.text.in_({"/deadlines", "/дедлайны", "/сроки"}))
async def cmd_deadlines(m: Message):
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        await m.answer("Нет доступа.")
        return
    await show_deadline_menu(m.from_user.id, m)


async def show_deadline_menu(user_tg_id: int, target):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT id FROM users WHERE tg_id=?", (user_tg_id,))
        uid = (await cur.fetchone())[0]
        cur = await db.execute(
            "SELECT id, name, deadline, time, group_name FROM exercises WHERE user_id=? ORDER BY group_name, name",
            (uid,),
        )
        exs = await cur.fetchall()
        groups = await get_user_groups(db, uid)

    rating = await get_user_rating(user_tg_id)
    if not exs:
        text = tone_text(rating, "Упражнений пока нет. Добавь через /add", None, "Нет упражнений. /add", "Даже упражнений нет. /add")
        kb = None
    else:
        title = tone_text(rating, "⚙️ **Дедлайны упражнений**\n", "Дедлайны.\n", "Дедлайны, если ещё интересно.\n", "Дедлайны. Раз взялся — делай.\n")
        lines = [title]
        kb_rows = []
        for ex_id, name, dl, t, grp in exs:
            deadline = dl or t or "?"
            g = f" [{grp}]" if grp else ""
            lines.append(f"• {name} — до **{deadline}**{g}")
            kb_rows.append([InlineKeyboardButton(
                text=f"✏️ {name}",
                callback_data=f"deadline_edit_{ex_id}",
            )])
        if groups:
            kb_rows.append([InlineKeyboardButton(text="📁 Группы", callback_data="deadline_groups")])
        text = "\n".join(lines)
        kb = InlineKeyboardMarkup(inline_keyboard=kb_rows)

    if isinstance(target, Message):
        await target.answer(text, reply_markup=kb, parse_mode="Markdown")
    else:
        await target.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")


@dp.callback_query(F.data == "deadline_menu")
async def cb_deadline_menu(c: CallbackQuery):
    await show_deadline_menu(c.from_user.id, c)


@dp.callback_query(F.data.startswith("deadline_edit_"))
async def cb_deadline_edit(c: CallbackQuery):
    ex_id = int(c.data.split("_")[2])
    await c.message.edit_text(
        "Выбери новый дедлайн:",
        reply_markup=deadline_keyboard("dlset_", ex_id=ex_id),
    )


@dp.callback_query(F.data.startswith("dlset_"))
async def cb_deadline_set(c: CallbackQuery):
    payload = c.data.removeprefix("dlset_")
    ex_id_s, hhmm = payload.split(":", 1)
    ex_id = int(ex_id_s)
    deadline = f"{hhmm[:2]}:{hhmm[2:]}"
    async with aiosqlite.connect(DB) as db:
        await db.execute(
            "UPDATE exercises SET deadline=?, time=? WHERE id=?",
            (deadline, deadline, ex_id),
        )
        await db.commit()
    await c.answer(f"Дедлайн: {deadline}")
    await show_deadline_menu(c.from_user.id, c)


@dp.callback_query(F.data == "deadline_groups")
async def cb_deadline_groups(c: CallbackQuery):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT id FROM users WHERE tg_id=?", (c.from_user.id,))
        uid = (await cur.fetchone())[0]
        groups = await get_user_groups(db, uid)
    if not groups:
        await c.answer("Групп пока нет", show_alert=True)
        return
    kb = [[InlineKeyboardButton(text=f"📁 {g}", callback_data=f"grpedit_{g}")] for g in groups]
    kb.append([InlineKeyboardButton(text="◀️ Назад", callback_data="deadline_menu")])
    await c.message.edit_text(
        "Выбери группу — дедлайн изменится у **всех** упражнений в ней:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb),
        parse_mode="Markdown",
    )


@dp.callback_query(F.data.startswith("grpedit_"))
async def cb_group_deadline_edit(c: CallbackQuery):
    group = c.data.removeprefix("grpedit_")
    await c.message.edit_text(
        f"Новый дедлайн для группы «{group}»:",
        reply_markup=deadline_keyboard("grpset_", group=group),
    )


@dp.callback_query(F.data.startswith("grpset_g:"))
async def cb_group_deadline_set(c: CallbackQuery):
    _, group, hhmm = c.data.split(":", 2)
    deadline = f"{hhmm[:2]}:{hhmm[2:]}"
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT id FROM users WHERE tg_id=?", (c.from_user.id,))
        uid = (await cur.fetchone())[0]
        await db.execute(
            "UPDATE exercises SET deadline=?, time=? WHERE user_id=? AND group_name=?",
            (deadline, deadline, uid, group),
        )
        await db.commit()
    await c.answer(f"Группа «{group}»: до {deadline}")
    await cb_deadline_groups(c)

# ==================== ВЫПОЛНЕНИЕ + УВЕДОМЛЕНИЯ ====================
@dp.callback_query(F.data == "my_ex")
async def my_ex(c: CallbackQuery):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("""
            SELECT e.id, e.name, e.time, e.days, e.deadline, e.group_name
            FROM exercises e JOIN users u ON e.user_id = u.id 
            WHERE u.tg_id=?
        """, (c.from_user.id,))
        exs = await cur.fetchall()

    kb = []
    for ex in exs:
        dl = ex[4] or ex[2]
        grp = f" [{ex[5]}]" if ex[5] else ""
        kb.append([InlineKeyboardButton(
            text=f"{ex[1]} — до {dl}{grp}",
            callback_data=f"done_{ex[0]}",
        )])
    kb.append([InlineKeyboardButton(text="⚙️ Дедлайны", callback_data="deadline_menu")])
    await c.message.edit_text(
        "Твои упражнения. Нажми «выполнил»:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb),
    )

@dp.callback_query(F.data.startswith("done_"))
async def mark_done(c: CallbackQuery):
    ex_id = int(c.data.split("_")[1])
    ok, msg, _ = await complete_exercise(c.from_user.id, ex_id)
    if ok:
        rating = await get_user_rating(c.from_user.id)
        done = tone_text(rating, "Готово!", "Сделано.", "Ну наконец-то.", "Хоть что-то сделал.")
        await c.answer(done)
        try:
            await c.message.edit_text(msg)
        except Exception:
            await c.message.answer(msg)
    else:
        await c.answer(msg, show_alert=True)

# ==================== РЕЙТИНГ И БУЛЛИНГ ====================
async def morning_rating():
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute(
            "SELECT tg_id, username, rating FROM users WHERE status='approved' AND terms_accepted=1 ORDER BY rating DESC"
        )
        top = await cur.fetchall()
        if not top: return
        winner = top[0]
        for tg_id, uname, rating in top:
            pos = top.index((tg_id, uname, rating)) + 1
            msg = f"Утренний рейтинг:\n1. @{winner[1]} — {winner[2]}\nТы на {pos} месте."
            if pos > 1 or rating < 0:
                bully_msg, _ = get_bully_message(uname, rating, 0)
                msg += f"\n{bully_msg}"
            try:
                await bot.send_message(tg_id, msg)
            except: pass

# ==================== НАПОМИНАНИЯ ====================
async def send_reminder_once(db, user_id: int, ex_id: int, kind: str) -> bool:
    today = datetime.now().date().isoformat()
    try:
        await db.execute(
            "INSERT INTO reminder_log (user_id, exercise_id, date, kind) VALUES (?, ?, ?, ?)",
            (user_id, ex_id, today, kind),
        )
        return True
    except Exception:
        return False


async def send_reminders():
    now = datetime.now()
    today = now.date()
    wd = today.weekday()

    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("""
            SELECT e.id, e.name, COALESCE(e.deadline, e.time) AS dl, e.days,
                   u.id, u.tg_id, u.username, u.rating
            FROM exercises e
            JOIN users u ON e.user_id = u.id
            WHERE u.status='approved' AND u.terms_accepted=1
        """)
        rows = await cur.fetchall()

        for ex_id, name, dl_str, days, uid, tg_id, uname, rating in rows:
            if not exercise_scheduled_on_day(days, wd):
                continue
            try:
                ex_time = datetime.strptime(dl_str, "%H:%M").time()
            except (ValueError, TypeError):
                continue
            delta = (datetime.combine(today, ex_time) - now).total_seconds() / 60

            for kind, (lo, hi) in REMINDER_WINDOWS.items():
                if not (lo <= delta <= hi):
                    continue
                if not await send_reminder_once(db, uid, ex_id, kind):
                    continue
                await db.commit()

                mins = int(delta)
                if kind == "5":
                    kb = InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="✅ Выполнил", callback_data=f"done_{ex_id}")]
                    ])
                    text = f"⏰ Через {mins} мин — **{name}**.\nПора."
                    if rating < 0:
                        bully_msg, category = get_bully_message(uname, rating, 1)
                        text += f"\n{bully_msg}"
                        if category:
                            LAST_BULLY_CATEGORY[tg_id] = category
                    try:
                        await bot.send_message(tg_id, text, reply_markup=kb, parse_mode="Markdown")
                    except Exception:
                        pass
                else:
                    text = f"⏰ Через {mins} мин — {name}."
                    if rating < 0:
                        bully_msg, category = get_bully_message(uname, rating, 1)
                        text += f"\n{bully_msg}"
                        if category:
                            LAST_BULLY_CATEGORY[tg_id] = category
                    try:
                        await bot.send_message(tg_id, text)
                    except Exception:
                        pass


async def check_missed_exercises():
    """Штраф после дедлайна (+15 мин), если упражнение не выполнено."""
    now = datetime.now()
    today = now.date()
    today_str = today.isoformat()

    async with aiosqlite.connect(DB) as db:
        cur = await db.execute(
            "SELECT id, tg_id, rating FROM users WHERE status='approved' AND terms_accepted=1"
        )
        users = await cur.fetchall()

        for uid, tg_id, rating in users:
            scheduled = await get_scheduled_today(db, uid, today)
            if not scheduled:
                continue
            penalty_each = calc_penalty_for_miss(len(scheduled))

            for ex_id, name, _t, _days, dl, _grp in scheduled:
                deadline_str = dl or _t
                try:
                    deadline_t = datetime.strptime(deadline_str, "%H:%M").time()
                except (ValueError, TypeError):
                    continue
                deadline_dt = datetime.combine(today, deadline_t)
                if now < deadline_dt + timedelta(minutes=15):
                    continue

                cur = await db.execute(
                    "SELECT 1 FROM completions WHERE user_id=? AND exercise_id=? AND date=?",
                    (uid, ex_id, today_str),
                )
                if await cur.fetchone():
                    continue
                try:
                    await db.execute(
                        "INSERT INTO miss_log (user_id, exercise_id, date) VALUES (?, ?, ?)",
                        (uid, ex_id, today_str),
                    )
                except Exception:
                    continue

                new_rating = rating - penalty_each
                rating = new_rating
                await db.execute("UPDATE users SET rating=? WHERE id=?", (new_rating, uid))
                await db.execute(
                    "INSERT INTO rating_log (user_id, delta, reason, date) VALUES (?, ?, ?, ?)",
                    (uid, -penalty_each, f"miss ex={ex_id} after {deadline_str}", today_str),
                )
            await db.commit()

# ==================== КНОПКИ НИЖНЕЙ ПАНЕЛИ ====================
@dp.message(F.text == BTN_CLOSE)
async def btn_close(m: Message):
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        await m.answer("Нет доступа.")
        return
    await set_ui_mode(m.from_user.id, "commands")
    await m.answer(
        "Панель скрыта. Команды: /ex /add /rating\nВернуть кнопки: /keyboard",
        reply_markup=ReplyKeyboardRemove(),
    )


@dp.message(F.text == BTN_MY_EX)
async def btn_my_ex(m: Message, state: FSMContext):
    if await state.get_state():
        return
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        await m.answer("Нет доступа.")
        return
    await my_ex_from_message(m)


@dp.message(F.text == BTN_ADD)
async def btn_add(m: Message, state: FSMContext):
    if await state.get_state():
        return
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        await m.answer("Нет доступа.")
        return
    await add_ex_start_from_message(m, state)


@dp.message(F.text == BTN_RATING)
async def btn_rating(m: Message, state: FSMContext):
    if await state.get_state():
        return
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        await m.answer("Нет доступа.")
        return
    await show_rating(m.from_user.id, m)


@dp.message(F.text == BTN_HELP)
async def btn_help(m: Message, state: FSMContext):
    if await state.get_state():
        return
    await m.answer(HELP_TEXT, parse_mode="Markdown")


@dp.message(F.text == BTN_USERS)
async def btn_users(m: Message, state: FSMContext):
    if await state.get_state():
        return
    if m.from_user.id != ADMIN_ID:
        return
    ok, _ = await ensure_user_access(m.from_user.id, m.from_user.username or m.from_user.first_name)
    if not ok:
        return
    await admin_users_from_message(m)


# ==================== ЗАПУСК ====================
async def main():
    await init_db()
    dp.message.middleware(TermsMiddleware())
    dp.callback_query.middleware(TermsMiddleware())
    await setup_bot_commands()
    scheduler.add_job(morning_rating, CronTrigger(hour=8, minute=0))
    scheduler.add_job(send_reminders, CronTrigger(minute="*/5"))
    scheduler.add_job(check_missed_exercises, CronTrigger(minute="*/30"))
    scheduler.start()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
