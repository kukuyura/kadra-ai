"""P23: разбор интента в топ-50 Wordstat по сидам P23.

Запуск из корня репозитория:
    python3 -I docs/02-research/P23-ai-presentations/scripts/intent_split.py [data/wordstat/raw/P23.json]

Классы (фраза может попасть в несколько; доля считается от суммы частот топ-50
без головной фразы, т.к. в Wordstat подфразы вложены в голову):
- free: «бесплатн», «без регистрации»
- brand: названия сервисов-конкурентов (gamma/гамма, slidy, kimi, сократик, ...)
- paid: явный платный/коммерческий маркер (купить, цена, подписка, заказать, pro, тариф)
- no_ai: «без нейросети» (люди хотят сделать сами)
- tool: конвертация/перевод/сжатие/открытие файла (утилиты, не генерация)
- niche: сегментные маркеры (диплом, вкр, урок, школ, инвестор, отчет, тендер ...)
"""
import json
import sys
from pathlib import Path

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else "data/wordstat/raw/P23.json")

CLASSES = {
    "free": ["бесплатн", "без регистрац"],
    "brand": ["gamma", "гамма", "slidy", "slides", "kimi", "сократик", "wepik", "slidepoint",
              "tome", "canva", "prezo", "гугл", "powerpoint", "повер", "поинт", "нейрослайд"],
    "paid": ["купить", "цена", "стоимост", "подписк", "заказ", "тариф", " pro", "оплат"],
    "no_ai": ["без нейросет"],
    "tool": ["перевести", "конверт", "в пдф", "пдф в", "сжать", "открыть", "открыт"],
    "niche": ["диплом", "вкр", "курсов", "урок", "школ", "класс", "инвестор", "питч", "отчет",
              "отчёт", "тендер", "компании", "доклад", "по тексту", "по файлу", "по ворду", "из текста"],
}


def main() -> None:
    data = json.loads(SRC.read_text(encoding="utf-8"))
    grand = {k: 0 for k in CLASSES}
    grand_total = 0
    for seed, block in data["phrases"].items():
        res = block["top"]["results"]
        head = res[0]["count"]
        sub = res[1:]
        total = sum(r["count"] for r in sub)
        grand_total += total
        print(f"\n== {seed}: голова {head}, сумма подфраз топ-50 {total}")
        for cls, keys in CLASSES.items():
            s = sum(r["count"] for r in sub if any(k in r["phrase"] for k in keys))
            grand[cls] += s
            print(f"  {cls:6s} {s:8d}  {s / total:6.1%}")
    print(f"\n== ИТОГО по 3 сидам: сумма подфраз {grand_total}")
    for cls, s in grand.items():
        print(f"  {cls:6s} {s:8d}  {s / grand_total:6.1%}")

    dyn = data["phrases"]["презентация онлайн"].get("dynamics", [])
    if dyn:
        print("\n== Сезонность «презентация онлайн» (Wordstat, месяц: запросы, индекс к среднему 12 мес.)")
        last12 = dyn[-12:]
        avg = sum(d["count"] for d in last12) / len(last12)
        for d in dyn:
            print(f"  {d['date'][:7]}  {d['count']:7d}  {d['count'] / avg:5.2f}")


if __name__ == "__main__":
    main()
