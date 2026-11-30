#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M01a: оценка спроса по новым сидам (M01ax) через бесплатный API Букварикса до съёма Wordstat.

Букварикс: архивная база, регион «Весь мир» -> калибруем по якорям с известной
частотностью Wordstat РФ (data/wordstat/summary.csv, 30 дней, сбор 29.09–06.10.2026).
Для каждой фразы берём строку, где ключевое слово == сид (широкая частотность «Весь мир»
и «!точная»). Если такой строки нет — берём максимум среди строк, содержащих все слова сида
(помечается flag=approx). k = геометрическое среднее (Wordstat / Букварикс) по якорям.

Запуск из любого места:  python3 -I scripts/m01a_bukvarix.py
Выход: data/bukvarix/m01ax_bukvarix.csv (рядом с папкой scripts).
"""
import csv, io, math, sys, time, urllib.parse, urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix" / "m01ax_bukvarix.csv"

ANCHORS = {  # фраза -> Wordstat РФ, 30 дней (data/wordstat/summary.csv)
    "платежный календарь в 1с": 1190,
    "распознавание документов в 1с": 1439,
    "1с для автосервиса": 563,
    "проверка учета в 1с": 663,
    "оплата по qr коду в 1с": 260,
    "загрузка упд в 1с": 452,
    "доработка 1с": 3415,
    "отправка счетов из 1с": 144,
}

SEEDS = {
    "etrn": ["этрн 1с", "этрн ут 10.3", "этрн 1с 7.7", "этрн упп", "этрн 1с бухгалтерия", "этрн в 1с унф", "обработка этрн 1с"],
    "legacy": ["ут 10.3 ндс 22", "ндс 22 упп", "ндс 22 1с 7.7", "обновление ут 10.3", "доработка ут 10.3", "1с 7.7 онлайн касса", "упп 1.3 доработка", "бухгалтерия 2.0 ндс 22"],
    "ai": ["нейросеть 1с", "gigachat 1с", "yandexgpt 1с", "ии в 1с", "искусственный интеллект 1с", "chatgpt 1с", "нейросеть для 1с бухгалтерии"],
    "max": ["1с max", "max 1с интеграция", "whatsapp 1с", "отправка сообщений из 1с", "рассылка из 1с"],
    "paycal": ["платежный календарь 1с бухгалтерия", "бюджетирование в 1с бухгалтерия", "казначейство 1с", "управленческий учет в 1с бухгалтерия"],
    "mp_acc": ["загрузка отчетов маркетплейсов в 1с", "отчет комиссионера wildberries 1с", "учет маркетплейсов в 1с", "загрузка отчета озон в 1с", "отчет яндекс маркет в 1с"],
    "bank": ["озон банк 1с", "выписка озон банк в 1с", "вб банк 1с", "загрузка выписки из excel в 1с", "загрузка выписки в 1с"],
    "market": ["купить расширение 1с", "обработка 1с купить", "расширение для унф", "готовые обработки 1с", "инфостарт"],
    "goz": ["раздельный учет гоз 1с", "гособоронзаказ 1с"],
}

def fetch(q):
    url = API + "?" + urllib.parse.urlencode({"q": q, "api_key": "free", "format": "csv", "num": 1000})
    for a in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read().decode("utf-8-sig")
        except Exception as e:
            time.sleep(5 * (a + 1))
    return ""

def lookup(q):
    txt = fetch(q); time.sleep(2.5)
    rows = list(csv.reader(io.StringIO(txt), delimiter=";"))[1:]
    words = set(q.split())
    best, flag, n = None, "none", len(rows)
    for r in rows:
        if len(r) < 5: continue
        kw, broad, exact = r[0], int(r[3] or 0), int(r[4] or 0)
        if kw == q: return broad, exact, "exact_row", n
        if words <= set(kw.split()) and (best is None or broad > best[0]):
            best = (broad, exact)
    if best: return best[0], best[1], "approx", n
    return 0, 0, flag, n

def main():
    ratios, res = [], []
    for q, ws in ANCHORS.items():
        b, e, f, n = lookup(q)
        res.append(("anchor", q, b, e, f, n, ws))
        if b > 0: ratios.append(ws / b)
    k = math.exp(sum(math.log(x) for x in ratios) / len(ratios)) if ratios else float("nan")
    print(f"k = {k:.3f}; ratios = {[round(x,2) for x in ratios]}", file=sys.stderr)
    for cl, qs in SEEDS.items():
        for q in qs:
            b, e, f, n = lookup(q)
            res.append((cl, q, b, e, f, n, ""))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["cluster", "phrase", "bukvarix_broad_world", "bukvarix_exact_world", "flag", "rows", "wordstat_ru_30d", "est_ru_broad", "est_ru_exact", "k"])
        for cl, q, b, e, f, n, ws in res:
            w.writerow([cl, q, b, e, f, n, ws, round(b * k), round(e * k), round(k, 3)])
    print(f"written {OUT}", file=sys.stderr)

if __name__ == "__main__":
    main()
