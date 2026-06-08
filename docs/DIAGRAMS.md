# Диаграммы

Три вида схемы — как в [dataroom-cms](https://github.com/sikuykus-lab/dataroom-cms):
**данные**, **взаимодействие пользователя**, **процессы администратора**.

Рендер: скопировать блок в [mermaid.live](https://mermaid.live).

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

## Процессы администратора

```mermaid
flowchart TD
  R1["BOT_TOKEN + ADMIN_ID"] --> R2["systemctl mailbydate-bot"]
  R2 --> R3["👑 Пользователи\nтолько admin"]
  R3 --> R4["Правка расписания\nи слотов в коде / env"]
```
