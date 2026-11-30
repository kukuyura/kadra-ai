# Отчёт 0.3 — Figma MCP / API (E16)

Дата: 2026-11-30 (Europe/Moscow). Аккаунт: Yury Kulev (`kulevyury@gmail.com`), план Starter, seat Full, `code_layers_enabled: true`.

## Вопросы из PRD / KICKOFF

| Вопрос | Ответ |
|---|---|
| Доступна ли Figma MCP из РФ / без desktop-приложения? | **Да.** Remote MCP `https://mcp.figma.com/mcp` работает в этой сессии после OAuth; desktop не требуется. |
| Создаёт ли MCP файлы? | **Да.** `create_new_file` → Design / FigJam / **Slides** / figspec / figmake. |
| Можно ли писать слайды (сценарий «б» E16)? | **Да.** Создан файл Slides: https://www.figma.com/slides/4z2bSjTUGhgAN6A49Wtn8R. Проверено: `figma.createSlide()` + текст на холсте (`slideId=2:2`). |
| Чтение стиля клиента (сценарий «а»)? | **Да:** `get_design_context`, `get_variable_defs`, `download_assets`, `use_figma` (read). Нужен доступ клиента к файлу (share / OAuth). |
| Условия по данным клиента | ToS Figma (effective 2026-03-11): Customer Content остаётся у клиента; Figma обрабатывает для оказания сервиса + DPA. Контент уходит **за рубеж** (Figma, Inc.) → для E16(б) нужно **отдельное согласие** и не выгружать ПДн (PRD §4). |
| Платный тариф | Write вне Drafts: Full seat (есть). MCP write сейчас в beta (позже usage-based). Оплата Figma из РФ — `[проверить]` владельцем (карта/посредник). |
| OAuth клиента в продукт | Отдельный продуктовый контур (не MCP агента). Минимальные права, шифрование токена, отзыв из кабинета — в спецификации E16. |

## Вывод для этапа 0

Технически E16 **возможен** через remote MCP + Figma Slides. В прод на этапах 0–1 **не делаем** (KICKOFF). Перед спецификацией E16 закрыть: оплата подписки Figma из РФ, текст согласия 152-ФЗ, продуктовый OAuth клиента.

## Артефакт проверки

Тестовый Slides-файл можно удалить после ознакомления.
