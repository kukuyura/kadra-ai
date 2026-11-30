#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
P04 «вишлист цветов»: замер спроса по кластерам через бесплатный API Букварикса
(архив Wordstat, регион «Весь мир») с калибровкой по якорям Wordstat РФ
(data/wordstat/summary.csv: строки P04, P04b, P04bx). Урок §38–39.

Кластеры: A вишлист (сервис/инфо), B «какие цветы любит» (предпочтения),
C напоминания о датах, D B2B «клиентская база флориста», E коммерция «цветы + вишлист».
Запуск: python3 -I scripts/p04_bukvarix.py  → data/bukvarix/*.csv, data/bukvarix/summary.csv
"""
import csv, io, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"
ANCHORS = {  # Wordstat РФ, широкое, 30 дней
    "любимые цветы девушки": 3462, "какие цветы подарить девушке": 2957,
    "напоминание о днях рождения": 1631, "календарь дней рождения": 11429,
    "программа для цветочного магазина": 159, "подписка на цветы": 1281,
}
CLUSTERS = {
    "A_wishlist": ["вишлист", "создать вишлист", "вишлист приложение", "список желаний",
                   "вишлист цветы", "вишлист подарков", "вишлист на день рождения"],
    "B_preferences": ["любимые цветы девушки", "какие цветы подарить девушке",
                      "какие цветы любит", "любимые цветы жены", "какие цветы подарить маме",
                      "как узнать какие цветы любит девушка", "любимые цветы"],
    "C_reminders": ["напоминание о днях рождения", "календарь дней рождения",
                    "напоминание о важных датах", "напоминание о годовщине",
                    "не забыть подарить цветы"],
    "D_b2b": ["программа для цветочного магазина", "crm для цветочного магазина",
              "база клиентов цветочного магазина", "напоминание клиентам о датах",
              "crm с напоминаниями о днях рождения клиентов"],
    "E_commercial": ["подписка на цветы", "заказать любимые цветы", "цветы по предпочтениям",
                     "персональный флорист", "букет на заказ по пожеланиям"],
}


def fetch(q):
    p = urllib.parse.urlencode({"q": q, "api_key": "free", "format": "csv", "num": 1000})
    for a in range(4):
        try:
            with urllib.request.urlopen(f"{API}?{p}", timeout=60) as r:
                raw = r.read().decode("utf-8-sig", errors="replace")
            return list(csv.reader(io.StringIO(raw), delimiter=";"))[1:]
        except (urllib.error.URLError, TimeoutError) as e:
            print("retry", a + 1, e, file=sys.stderr); time.sleep(5 * (a + 1))
    return []


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    summ = []
    for cl, seeds in CLUSTERS.items():
        seen = {}
        for s in seeds:
            rows = [r for r in fetch(s) if len(r) >= 5]
            broad = next((int(r[3]) for r in rows if r[0] == s), "")
            ex = 0
            for r in rows:
                if r[0] not in seen:
                    seen[r[0]] = (int(r[3] or 0), int(r[4] or 0), s); ex += int(r[4] or 0)
            summ.append([cl, s, broad, ex, len(rows), ANCHORS.get(s, "")])
            print(cl, s, broad, ex, len(rows), flush=True); time.sleep(2.5)
        with open(OUT / f"{cl}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["phrase", "broad_world", "exact_world", "seed"])
            for kw, v in sorted(seen.items(), key=lambda x: -x[1][1]):
                w.writerow([kw, *v])
    with open(OUT / "summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["cluster", "seed", "broad_world", "exact_sum_unique", "rows", "wordstat_rf"])
        w.writerows(summ)
    ks = [a / b for (_, s, b, _, _, a) in summ if a != "" and b not in ("", 0)]
    for (_, s, b, _, _, a) in summ:
        if a != "" and b not in ("", 0):
            print(f"anchor {s}: {a}/{b} = {a / b:.2f}")
    if ks:
        g = 1.0
        for k in ks: g *= k
        print("k geo mean", round(g ** (1 / len(ks)), 2))


if __name__ == "__main__":
    main()
