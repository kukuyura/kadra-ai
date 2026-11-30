#!/usr/bin/env python3
"""Сопоставление частотностей Wordstat с критерием K3 (SEO-потенциал).

    python3 tools/wordstat_k3.py            # таблица: спрос по идее, K3 предв. → K3 по данным
    python3 tools/wordstat_k3.py --apply    # записать K3 по данным в scores.yaml (k[2])

Спрос идеи = сумма total_count (широкое соответствие, Россия, 30 дней) по её seed-запросам,
приведённая к среднемесячному за год: × avg_month / total_30d главного запроса (если есть динамика).
Иначе сезонные ниши (Дед Мороз, свадьбы) недо- или переоцениваются в зависимости от даты сбора.
Seed-запросы разных формулировок почти не пересекаются, но сумма — оценка сверху.
Шкала K3: < 1k → 1; 1–5k → 2; 5–20k → 3; 20–100k → 4; ≥ 100k → 5.
"""
import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SUMMARY = ROOT / "data/wordstat/summary.csv"
SCORES = ROOT / "docs/01-backlog/scores.yaml"
BANDS = [(100_000, 5), (20_000, 4), (5_000, 3), (1_000, 2), (0, 1)]


def k3_for(volume):
    return next(score for floor, score in BANDS if volume >= floor)


def load():
    demand = defaultdict(lambda: {"total": 0, "top": ("", 0), "peak": "", "peak_to_avg": 0.0, "yoy": [],
                                  "avg_main": None, "main_30d": 0})
    with SUMMARY.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = demand[r["id"]]
            v = int(r["total_30d"] or 0)
            d["total"] += v
            if v > d["top"][1]:
                d["top"] = (r["phrase"], v)
            if r.get("avg_month"):  # динамика есть только у главного запроса идеи
                d["avg_main"], d["main_30d"] = float(r["avg_month"]), v
                d["peak"] = r.get("peak", "")
                d["peak_to_avg"] = float(r.get("peak_to_avg") or 0)
            if r.get("yoy"):
                d["yoy"].append(float(r["yoy"]))
    for d in demand.values():
        factor = d["avg_main"] / d["main_30d"] if d["avg_main"] and d["main_30d"] else 1.0
        d["annualized"] = round(d["total"] * factor)
        d["factor"] = factor
    return demand


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    demand = load()
    text = SCORES.read_text(encoding="utf-8")
    items = {it["id"]: it for it in yaml.safe_load(text)["items"]}
    print("| ID | Σ seeds, 30 дн. | Среднемес. за год | Главный запрос | Пик сезона | Пик/среднее | YoY | K3 предв. | K3 данные |")
    print("|---|---|---|---|---|---|---|---|---|")
    rows = sorted(demand.items(), key=lambda kv: -kv[1]["annualized"])
    for iid, d in rows:
        if iid not in items:
            continue
        old = items[iid]["k"][2]
        new = k3_for(d["annualized"])
        yoy = sorted(d["yoy"])[len(d["yoy"]) // 2] if d["yoy"] else None
        mark = "" if new == old else (" ▲" if new > old else " ▼")
        print(f"| {iid} | {d['total']:,} | {d['annualized']:,} | {d['top'][0]} ({d['top'][1]:,}) | {d['peak'] or '—'} | "
              f"{d['peak_to_avg']:.1f} | "
              f"{'—' if yoy is None else f'{yoy:+.0%}'} | {old} | **{new}**{mark} |".replace(",", " "))
        if a.apply and new != old:
            # точечная замена k: [...] в строке идеи, чтобы сохранить комментарии и форматирование файла
            pat = re.compile(r"(\{id: " + re.escape(iid) + r",.*?k: \[)(\d), (\d), (\d)")
            text = pat.sub(lambda m: f"{m.group(1)}{m.group(2)}, {m.group(3)}, {new}", text, count=1)
    if a.apply:
        SCORES.write_text(text, encoding="utf-8")
        print("\nscores.yaml обновлён (K3).")


if __name__ == "__main__":
    main()
