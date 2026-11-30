#!/usr/bin/env python3
"""SMM-приоритизация (docs/methodology/scoring-smm.md).

    python3 tools/score_smm.py           # таблица в stdout
    python3 tools/score_smm.py --write   # записать в docs/01-backlog/prioritization-smm.md между маркерами
Колонки «Спрос/мес» и «Ёмкость поиска» — справочные (Wordstat, Директ), в балл не входят.
"""
import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WEIGHTS = [20, 20, 15, 20, 15, 10]
BEGIN, END = "<!-- SMM:BEGIN -->", "<!-- SMM:END -->"


def reference():
    demand, cap = defaultdict(int), defaultdict(float)
    s = ROOT / "data/wordstat/summary.csv"
    if s.exists():
        for r in csv.DictReader(s.open(encoding="utf-8")):
            demand[r["id"]] += int(r["total_30d"] or 0)
    f = ROOT / "data/direct/forecast.csv"
    if f.exists():
        for r in csv.DictReader(f.open(encoding="utf-8")):
            cap[r["id"]] += float(r["budget_85"]) * 1.22
    return demand, cap


def build():
    items = yaml.safe_load((ROOT / "docs/01-backlog/smm-scores.yaml").read_text(encoding="utf-8"))["items"]
    demand, cap = reference()
    for it in items:
        it["score"] = sum(w * x for w, x in zip(WEIGHTS, it["s"])) / 5
    items.sort(key=lambda it: -it["score"])
    rows = ["| # | ID | Идея | S1 | S2 | S3 | S4 | S5 | S6 | Балл SMM | Спрос/мес (Wordstat) | Ёмкость поиска, ₽/мес | Почему |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, it in enumerate(items, 1):
        d = demand.get(it["id"])
        c = cap.get(it["id"])
        rows.append(f"| {n} | {it['id']} | {it['name']} | " + " | ".join(map(str, it["s"])) +
                    f" | **{it['score']:.0f}** | {f'{d:,}'.replace(',', ' ') if d else '—'} | "
                    f"{f'{c:,.0f}'.replace(',', ' ') if c else '—'} | {it['why']} |")
    return "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    table = build()
    if a.write:
        p = ROOT / "docs/01-backlog/prioritization-smm.md"
        t = p.read_text(encoding="utf-8")
        p.write_text(re.sub(re.escape(BEGIN) + ".*?" + re.escape(END), f"{BEGIN}\n{table}\n{END}", t, flags=re.S),
                     encoding="utf-8")
    else:
        print(table)


if __name__ == "__main__":
    main()
