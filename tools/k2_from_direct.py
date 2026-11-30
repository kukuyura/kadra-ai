#!/usr/bin/env python3
"""K2 (экономика платного канала) по прогнозу Директа и допущениям docs/01-backlog/k2-inputs.yaml.

    python3 tools/k2_from_direct.py            # таблица K2 предв. → K2 данные
    python3 tools/k2_from_direct.py --apply    # записать K2 в scores.yaml (k[1])
"""
import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FORECAST = ROOT / "data/direct/forecast.csv"
INPUTS = ROOT / "docs/01-backlog/k2-inputs.yaml"
SCORES = ROOT / "docs/01-backlog/scores.yaml"
VAT = 1.22
BANDS = [(6, 5), (3, 4), (1.5, 3), (1, 2), (0, 1)]
# Ограничение по ёмкости поиска: сколько ₽/мес (с НДС) можно потратить на поиске при объёме трафика 85.
# Тест 50 000 ₽ должен расходоваться в поиске за 2–5 мес., иначе канал не проверить и не масштабировать.
CAPACITY_CAPS = [(10_000, 2), (25_000, 3)]  # < 10k → K2 ≤ 2; < 25k → K2 ≤ 3


def cpc_by_idea():
    """Средневзвешенный CPC (объём 85, без НДС) и ёмкость поиска (₽/мес с НДС) по идеям."""
    agg = defaultdict(lambda: [0.0, 0.0, 0.0])
    with FORECAST.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            clicks = float(r["clicks_85"])
            agg[r["id"]][0] += clicks
            agg[r["id"]][1] += clicks * float(r["cpc_85"])
            agg[r["id"]][2] += float(r["budget_85"]) * VAT
    return {i: (s / c, cap) for i, (c, s, cap) in agg.items() if c}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    cpc = cpc_by_idea()
    inputs = yaml.safe_load(INPUTS.read_text(encoding="utf-8"))["ideas"]
    text = SCORES.read_text(encoding="utf-8")
    items = {it["id"]: it for it in yaml.safe_load(text)["items"]}
    print("| ID | CPC с НДС, ₽ | Конверсия клик→оплата | CAC, ₽ | Чек / LTV90, ₽ | Чек/CAC | Ёмкость поиска, ₽/мес | K2 предв. | K2 данные |")
    print("|---|---|---|---|---|---|---|---|---|")
    rows = []
    for iid, inp in inputs.items():
        if iid not in cpc or iid not in items:
            continue
        base_cpc, cap = cpc[iid]
        c = base_cpc * VAT
        cac = c / inp["conv"]
        ratio = inp["value"] / cac
        new = next(s for floor, s in BANDS if ratio >= floor)
        new = min([new] + [lim for floor, lim in CAPACITY_CAPS if cap < floor])
        rows.append((ratio, iid, c, inp, cac, new, cap))
    for ratio, iid, c, inp, cac, new, cap in sorted(rows, reverse=True):
        old = items[iid]["k"][1]
        mark = "" if new == old else (" ▲" if new > old else " ▼")
        print(f"| {iid} | {c:.0f} | {inp['conv']:.1%} | {cac:,.0f} | {inp['value']:,} | {ratio:.1f} | {cap:,.0f} | {old} | **{new}**{mark} |"
              .replace(",", " "))
        if a.apply and new != old:
            pat = re.compile(r"(\{id: " + re.escape(iid) + r",.*?k: \[)(\d), (\d)")
            text = pat.sub(lambda m: f"{m.group(1)}{m.group(2)}, {new}", text, count=1)
    if a.apply:
        SCORES.write_text(text, encoding="utf-8")
        print("\nscores.yaml обновлён (K2).")


if __name__ == "__main__":
    main()
