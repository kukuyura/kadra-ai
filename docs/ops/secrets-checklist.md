# Секреты GitHub Actions (имена)

Значения владелец кладёт сам. В чат и репозиторий не писать.

## Обязательны для E0 stage

| Secret | Зачем |
|---|---|
| `DATABASE_URL` | PostgreSQL |
| `AUTH_SECRET` | сессии |
| `YUKASSA_SHOP_ID` / `YUKASSA_SECRET_KEY` | платежи + чеки (0.5) |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | сводки (как у «Резюмейка») |
| `METRIKA_COUNTER_ID` | счётчик P23 |
| `S3_ENDPOINT` / `S3_BUCKET` / `S3_ACCESS_KEY` / `S3_SECRET_KEY` | файлы и бэкапы |
| `AI_CLOUDRU_BASE_URL` / `AI_CLOUDRU_API_KEY` | адаптер ИИ |
| `AI_YANDEX_BASE_URL` / `AI_YANDEX_API_KEY` / `AI_YANDEX_FOLDER` | failover |
| `SMTP_*` или Postbox | письма auth |
| `YANDEX_CLIENT_ID` / `YANDEX_CLIENT_SECRET` | OAuth |
| `VK_CLIENT_ID` / `VK_CLIENT_SECRET` | OAuth |
| `DEPLOY_SSH_KEY` / `DEPLOY_HOST` | выкатка (после 0.1) |

Опционально позже: `METRIKA_OAUTH_TOKEN`, Figma client OAuth для E16.
