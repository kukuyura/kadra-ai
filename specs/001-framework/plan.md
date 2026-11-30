# Plan 001 — Общий каркас (E0)

Статус: черновик к `spec.md` (код — после утверждения спецификации)

## 1. Стек и обоснование

| Слой | Выбор | Почему |
|---|---|---|
| SSR / app | **Next.js (App Router) + TypeScript** | SSR/SSG из коробки, знакомый агентам стек, один язык с API-роутами; Nuxt отвергнут: меньше пересечения с экосистемой воркера на Python |
| БД | **PostgreSQL 16** | очередь на той же БД (стандарты §1), изоляция схемой `kadra` / отдельной БД |
| Очередь | **SKIP LOCKED** + таблица `jobs` | без Redis/Bull на старте; достаточно 1–3 заказов/сутки (PRD §4) |
| Auth | **Auth.js (NextAuth)** + credentials (argon2) + Яндекс ID / VK ID | почта+пароль и OAuth из стандартов §10 |
| Платежи | **ЮKassa** (API + виджет), «Чеки ЮKassa» | ADR-0021/0029; Робокасса/Яндекс Пэй — сравнение комиссий в задаче, не блокер старта |
| Файлы | **Yandex Object Storage** (S3 API) | lifecycle 30/14/90 дней — продуктово; в E0 — бакет stage |
| Почта | **Yandex Cloud Postbox** (предпочтительно) или Unisender | РФ, выбор фиксируем после проверки квот на машине |
| Worker | **Python 3.12** сервис в Compose | тот же рантайм, что python-pptx позже; в E0 — только stub PDF/TXT |
| AI adapter | **OpenAI-compatible HTTP client** (TS + Python) | Cloud.ru default, Yandex AI Studio fallback; модель из конфига |
| Прокси / TLS | существующий reverse proxy + Let's Encrypt | виртуальный хост `stage.kadraai.com` / `kadraai.com`, не трогать «Резюмейк» |
| CI/CD | **GitHub Actions** → SSH deploy | секреты только в Actions (owner-requirements) |

Монорепо layout:

```
apps/web/          # Next.js
apps/worker/       # Python queue consumer
packages/config/   # zod-схемы конфига проекта
packages/ai/       # адаптер ИИ
infra/compose/     # docker-compose stage/prod
docs/ops/          # deploy + reuse инструкции
config/examples/   # пример конфига «чужого» проекта
```

## 2. Данные (черновик схемы)

`users`, `accounts` (OAuth), `sessions`, `orders`, `payments`, `refunds`, `jobs`, `documents`, `blog_posts`, `audit_log`.  
ПДн: минимизация; в промпты AI — только после обезличивания (в E0 AI-stub без клиентских файлов).

## 3. Нагрузка на общую машину `[оценка]`

| Ресурс | E0 stage | Комментарий |
|---|---|---|
| RAM | +512–768 МБ (web) + 256 МБ (worker) + shared PG | LibreOffice в E0 нет |
| CPU | низкий | очередь serial |
| Диск | +5 ГБ образы + логи | бэкапы в Object Storage |
| Порты | web 3100, worker health 3101 (внутренние) | снаружи только через proxy |

**Блокер:** инвентаризация 0.1 (свободные RAM/диск/порты рядом с «Резюмейком») — до выкладки на машину владельца.

## 4. Секреты (имена, не значения)

`DATABASE_URL`, `AUTH_SECRET`, `YANDEX_CLIENT_ID/SECRET`, `VK_CLIENT_ID/SECRET`, `YUKASSA_SHOP_ID`, `YUKASSA_SECRET_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `METRIKA_COUNTER_ID`, `METRIKA_OAUTH_TOKEN`, `S3_*`, `AI_CLOUDRU_*`, `AI_YANDEX_*`, `SMTP_*` / Postbox.

## 5. Риски плана

| Риск | Митигация |
|---|---|
| Мало RAM на общей ВМ | отчёт 0.1 → вопрос владельцу, не ужимать «Резюмейк» |
| OAuth Яндекс/VK модерация приложений | завести приложения сразу после утверждения spec |
| ЮKassa тестовый магазин не готов | 0.5 — действие владельца |
| Конфиг-переиспользование сломается скрытыми хардкодами | контрактный тест: подъём с `config/examples/other-project.yaml` в CI |

## 6. Порядок реализации

См. `tasks.md`. Код — только после статуса «утверждено» у `spec.md`.
