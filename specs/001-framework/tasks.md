# Tasks 001 — Общий каркас (E0)

Каждая задача ≤ 0,5 дня. Старт кода — после утверждения `spec.md`.

| ID | Задача | Проверка |
|---|---|---|
| T01 | Монорепо: `apps/web`, `apps/worker`, `packages/*`, Compose, `.env.example` | `docker compose config` валиден |
| T02 | Zod-конфиг проекта + пример «чужого» проекта | тест: два конфига парсятся, хардкода бренда нет |
| T03 | PostgreSQL схема: users/accounts/sessions/orders/payments/jobs/documents/blog_posts | миграция применяется на чистой БД |
| T04 | Auth: регистрация почта+пароль (argon2), подтверждение, сессии | e2e: регистрация → письмо (мок) → вход |
| T05 | Auth: восстановление пароля по ссылке TTL | e2e: старый пароль отвергается |
| T06 | OAuth Яндекс ID + VK ID (stage-приложения) | e2e на stage или contract-тест с моком |
| T07 | ЮKassa: создание платежа, webhook, чек прихода | тестовый платёж + запись в `payments` |
| T08 | ЮKassa: возврат + чек возврата | статус заказа «возвращён» |
| T09 | Очередь jobs (SKIP LOCKED) + Python worker health | job `generate_document` → stub-файл в S3 |
| T10 | Кабинет: список заказов, скачивание stub | авторизованный GET файла |
| T11 | Блог-движок: модель поста, SSR страница, sitemap | контент в «View Source» без JS |
| T12 | Telegram: ежедневная сводка-заглушка, префикс «Презентации», cron `# p23-task` 06:45 UTC | сообщение в чат stage |
| T13 | Метрика: counter + цель «тест-оплата» | событие видно в отчёте/API |
| T14 | Бэкап БД в Object Storage + runbook восстановления | один успешный restore на копию |
| T15 | AI adapter: Cloud.ru + failover Yandex; задача `stub` | unit + integration с моком/ключом |
| T16 | `docs/ops/deploy-framework.md` + `reuse-for-next-projects.md` | сухой прогон по инструкции |
| T17 | CI: lint, unit, контракт «чужой конфиг», e2e smoke | зелёный GitHub Actions |
| T18 | Приёмка stage по spec A–J → `acceptance.md` | отчёт приёмщика |

## Параллельно этапу 0 (не код продукта)

| ID | Задача | Проверка |
|---|---|---|
| Z01 | Инвентаризация ВМ (0.1) — нужен доступ владельца | отчёт в `docs/ops/inventory-yc.md` |
| Z02 | Замер моделей 20 задач (0.2) | таблица цена/качество в `docs/ops/model-bench.md` |
| Z03 | Отчёт Figma MCP (0.3) | `docs/ops/figma-mcp-check.md` |
| Z04 | DNS-инструкция kadraai.com (0.4) | список A/AAAA/SPF/DKIM владельцу |
| Z05 | Поиск ФИПС «Kadra AI» (0.7) | `docs/ops/fips-name-check.md` + решение владельца |
