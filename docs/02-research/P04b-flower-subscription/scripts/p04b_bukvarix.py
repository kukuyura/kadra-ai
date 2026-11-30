#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
P04b: замер спроса по кластерам (B2C-подписка на цветы, напоминания о датах,
B2B-ПО для флористов) через бесплатный API Букварикса.

База Букварикса — архивный снимок частотностей Wordstat, регион «Весь мир»,
поэтому цифры калибруются по якорям с известной частотностью Wordstat РФ
(data/wordstat/summary.csv, строки P04, P04b, X02x).

На каждый сид:
  broad_seed — широкая частотность самой сид-фразы (из строки с q == сид, если есть);
  exact_sum  — сумма «!точных» частотностей уникальных фраз выдачи (нижняя граница);
  rows       — число фраз в выдаче.

Запуск:  python3 -I scripts/p04b_bukvarix.py
Выход:   data/bukvarix/<cluster>.csv, data/bukvarix/summary.csv
Только stdlib, пути — относительно Path(__file__).
"""

import csv
import io
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
NUM = 1000
PAUSE = 2.5
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"

ANCHORS = {  # Wordstat РФ, 30 дней, широкое (data/wordstat/summary.csv)
    "подписка на цветы": 1281,
    "какие цветы подарить девушке": 2957,
    "любимые цветы девушки": 3462,
    "доставка цветов по подписке": 23,
    "crm для цветочного магазина": 19,
    "напоминание о днях рождения приложение": 74,
}

CLUSTERS = {
    "A_b2c_subscription": [
        "подписка на цветы", "цветы по подписке", "доставка цветов по подписке",
        "цветочная подписка", "букеты по подписке", "подписка на букеты",
        "цветы для офиса по подписке", "подарочная подписка на цветы",
    ],
    "B_reminders": [
        "напоминание о днях рождения", "напоминалка дни рождения",
        "напоминание о днях рождения приложение", "календарь дней рождения",
        "не забыть день рождения", "напоминание о важных датах",
    ],
    "C_b2b_software": [
        "crm для цветочного магазина", "программа для цветочного магазина",
        "crm для флористов", "программа для флориста", "учет в цветочном магазине",
        "автоматизация цветочного магазина", "касса для цветочного магазина",
        "сайт для цветочного магазина", "posiflora", "посифлора", "флористум",
        "florist ru для флористов",
    ],
    "D_b2b_marketing": [
        "продвижение цветочного магазина", "реклама цветочного магазина",
        "как привлечь клиентов в цветочный магазин", "маркетинг цветочного магазина",
        "рассылка цветочного магазина", "программа лояльности цветочного магазина",
        "открыть цветочный магазин", "бизнес цветочный магазин",
    ],
    "E_market_heads": [
        "доставка цветов", "купить букет", "flowwow", "цветы на 8 марта",
        "цветы на 14 февраля", "цветы на 1 сентября",
    ],
}


def fetch(q):
    params = urllib.parse.urlencode({"q": q, "api_key": "free", "format": "csv", "num": NUM})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(f"{API}?{params}", timeout=60) as r:
                raw = r.read().decode("utf-8-sig", errors="replace")
            rows = list(csv.reader(io.StringIO(raw), delimiter=";"))
            return rows[1:]
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"  retry {attempt + 1}: {e}", file=sys.stderr)
            time.sleep(5 * (attempt + 1))
    return []


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    summary = []
    for cl, seeds in CLUSTERS.items():
        seen = {}
        for s in seeds:
            rows = fetch(s)
            broad = next((int(r[3]) for r in rows if len(r) >= 5 and r[0] == s), None)
            ex = 0
            for r in rows:
                if len(r) < 5:
                    continue
                kw, fb, fe = r[0], int(r[3] or 0), int(r[4] or 0)
                if kw not in seen:
                    seen[kw] = (fb, fe, s)
                    ex += fe
            summary.append([cl, s, broad if broad is not None else "", ex, len(rows),
                            ANCHORS.get(s, "")])
            print(cl, s, broad, ex, len(rows), flush=True)
            time.sleep(PAUSE)
        with open(OUT / f"{cl}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["phrase", "broad_world", "exact_world", "seed"])
            for kw, (fb, fe, s) in sorted(seen.items(), key=lambda x: -x[1][1]):
                w.writerow([kw, fb, fe, s])
    with open(OUT / "summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["cluster", "seed", "broad_world", "exact_sum_cluster_unique", "rows", "wordstat_rf_anchor"])
        w.writerows(summary)
    # калибровка по якорям
    ks = [(s, a, b) for (_, s, b, _, _, a) in summary if a != "" and b not in ("", 0)]
    for s, a, b in ks:
        print(f"anchor {s}: wordstat {a} / bukvarix {b} = k {a / b:.2f}")


if __name__ == "__main__":
    main()
