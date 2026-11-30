"""Разбор выдачи поиска Kwork (сохранённые HTML) -> заголовок кворка и стартовая цена.
Запуск: python3 -I docs/02-research/A09-mcp-ax/scripts/a09_kwork_parse.py <file.html> [...]
HTML скачивается curl'ом в отдельную папку (не в репозиторий). Пары title/price берутся
по порядку появления в встроенном JSON выдачи (первые 24 карточки)."""
import re, sys, statistics

for path in sys.argv[1:]:
    t = open(path, encoding="utf-8", errors="ignore").read()
    cards = re.findall(r'"gtitle":"([^"]{5,200})".{0,4000}?"price":"?(\d+)', t, flags=re.S)
    if not cards:  # запасной путь: независимые списки
        titles = [x for x in re.findall(r'"(?:gtitle|title|name)":"([^"]{10,140})"', t)
                  if re.search(r"(?i)mcp|llms|geo|нейро|ии|ai", x)]
        prices = [int(p) for p in re.findall(r'"price":"?(\d+)', t)]
        cards = list(zip(titles, prices))
    prices = [int(p) for _, p in cards]
    print(f"== {path}: карточек {len(cards)}")
    for ti, p in cards:
        print(f"  {int(p):>7} ₽  {ti}")
    if prices:
        print(f"  мин {min(prices)} / медиана {statistics.median(prices):.0f} / макс {max(prices)} ₽")
