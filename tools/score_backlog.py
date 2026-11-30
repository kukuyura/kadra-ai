#!/usr/bin/env python3
"""Пересчёт приоритетов бэклога по docs/methodology/scoring.md.

    python3 tools/score_backlog.py                 # таблица в stdout (markdown)
    python3 tools/score_backlog.py --write         # перезаписать блок в prioritization.md
"""
import argparse
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SCORES = ROOT / "docs/01-backlog/scores.yaml"
PRIO = ROOT / "docs/01-backlog/prioritization.md"
WEIGHTS = [20, 20, 15, 15, 10, 10, 10]
OWNER_BONUS = 5
STAR_PENALTY = 10  # «*»: нужны сотрудники (агентства, эксперты) или ощутимый capex (аренды, инвентарь) — ADR-0015
BEGIN, END = "<!-- SCORES:BEGIN -->", "<!-- SCORES:END -->"


def score(k):
    return sum(w * s for w, s in zip(WEIGHTS, k)) / 5


def build():
    items = yaml.safe_load(SCORES.read_text(encoding="utf-8"))["items"]
    for it in items:
        it["base"] = score(it["k"])
        it["total"] = it["base"] + (OWNER_BONUS if it.get("owner") else 0) - (STAR_PENALTY if it.get("star") else 0)
    # kill-флаги — в конец, внутри групп по убыванию балла
    items.sort(key=lambda it: (bool(it.get("kill")), -it["total"]))
    lines = [
        "| # | ID | Идея / ниша | K1 | K2 | K3 | K4 | K5 | K6 | K7 | Балл | «!» | «*» | Итог | Флаги | Статус |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for n, it in enumerate(items, 1):
        k = it["k"]
        lines.append(
            f"| {n} | {it['id']} | {it['name']} | " + " | ".join(str(x) for x in k)
            + f" | {it['base']:.0f} | {'+5' if it.get('owner') else ''} | {'−10' if it.get('star') else ''} | **{it['total']:.0f}** | "
            f"{it.get('kill', '')} | {it.get('status', 'triaged')} |"
        )
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    table = build()
    if a.write:
        text = PRIO.read_text(encoding="utf-8")
        new = re.sub(re.escape(BEGIN) + ".*?" + re.escape(END), f"{BEGIN}\n{table}\n{END}", text, flags=re.S)
        PRIO.write_text(new, encoding="utf-8")
    else:
        print(table)


if __name__ == "__main__":
    main()
