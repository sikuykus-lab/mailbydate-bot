# Schedule Reminder Bot — тренировки по расписанию

Короче: **дни + время в Telegram → APScheduler → напоминание в слот**, SQLite, без внешнего cron.

Задача: человек сам выбирает, когда бот пишет; админ видит, кто отвечает «сделал». Ранняя ветка habit-tracker (актуальная развитая — `nadziratel-bot` на GitHub).

---

## Что сделано

- **FSM онбординг** — дни недели, время, часовой пояс.
- **Напоминания в слот** — APScheduler внутри процесса.
- **Callback «сделал / перенёс»** — история в SQLite.
- **Throttling** — не флудит при спаме кнопок.
- **Админ-статистика** — кто активен, кто пропускает.

---

## Фишки и удобство

| Фишка | Зачем |
|-------|-------|
| Reply-клавиатура дней | Без /start каждый раз |
| Часовой пояс в профиле | Слоты в локальном времени |
| REMINDER_LOG | Разбор дисциплины |
| Один процесс | Не нужен системный cron на слоты |

---

## Схема данных

```mermaid
flowchart TB
  subgraph user ["Пользователь"]
    ON["Онбординг FSM"]
    CB["callback сделал/перенёс"]
  end

  subgraph bot ["Бот"]
    PR["SQLite profile"]
    SCH["APScheduler"]
    LOG["REMINDER_LOG"]
  end

  ON --> PR
  SCH -->|"в слот"| user
  CB --> LOG
  LOG --> PR
```

---

## Процесс пользователя

```mermaid
flowchart LR
  A["/start"] --> B["Выбор дней\nи времени"]
  B --> C["Ждёт слот"]
  C --> D["Напоминание"]
  D --> E{"Сделал?"}
  E -->|да| F["Лог + похвала"]
  E -->|перенёс| G["Следующий слот"]
```

**Администратор:**

```mermaid
flowchart TD
  R1["BOT_TOKEN + ADMIN_ID"] --> R2["systemctl mailbydate-bot"]
  R2 --> R3["👑 Пользователи\nтолько admin"]
  R3 --> R4["Правка расписания\nи слотов в коде / env"]
```

---

## Стек

| Слой | Технология |
|------|------------|
| Бот | aiogram 3 |
| БД | aiosqlite |
| Расписание | APScheduler |
| Секреты | .env TOKEN, ADMIN_ID |

---

## Структура репозитория

```
README.md
LICENSE
.gitignore
bot/mailbydate_bot.py
docs/                     — DIAGRAMS.md (3× mermaid)
examples/.env.example
requirements.txt
```

---

## Быстрый старт

```bash
export TOKEN="..."
export ADMIN_ID="..."
python3 mailbydate_bot.py
```

Перед git: вынести токен из тела файла в `.env`.
