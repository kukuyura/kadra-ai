#!/usr/bin/env python3
"""Сводка «Прогноза бюджета» Яндекс Директа по идеям.

    python3 tools/direct_forecast.py            # читает data/direct/raw/*.xls → data/direct/forecast.csv + таблица по идеям

Фразы сопоставляются с идеями по блокам `## <ID> — …` в data/direct/phrases.md
(Директ дописывает к фразам минус-слова вида « -взять -строительный» — они отбрасываются).
Цена клика по идее = средневзвешенная по переходам «списываемая цена» при объёме трафика 62 / 85 / 100
→ в assumptions.yaml это low / base / high для funnel.cpc (цены без НДС; к бюджету добавить 22% НДС).
"""
import csv
import re
from collections import defaultdict
from pathlib import Path

import xlrd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data/direct/raw"
PHRASES = ROOT / "data/direct/phrases.md"
OUT = ROOT / "data/direct/forecast.csv"
# Общие блоки в phrases.md разносим по идеям по ключевым словам
SPLIT = [(r"визитк", "P02b"), (r"табличк|qr", "S01"), (r"стоматолог|клиник", "S04b")]
VOLUMES = {"100": (10, 18, 28), "85": (11, 20, 29), "62": (12, 22, 30)}  # (переходы, цена клика, бюджет)


def norm(p):
    return re.sub(r"\s+-\S+", "", str(p)).strip().lower()


def phrase_map():
    ids, cur, cur_title = {}, None, ""
    for line in PHRASES.read_text(encoding="utf-8").splitlines():
        m = re.match(r"## (\S+)(.*)", line)
        if m:
            cur, cur_title = m.group(1), m.group(0)
            continue
        if cur and line.strip() and not line.startswith(("```", "#")):
            key = norm(line)
            iid = next((i for pat, i in SPLIT if re.search(pat, key)), cur) if "+" in cur_title else cur
            ids.setdefault(key, iid)
    return ids


def read_rows():
    rows = {}
    for f in sorted(RAW.glob("*.xls")):
        sh = xlrd.open_workbook(f).sheet_by_name("Фразы")
        for r in range(8, sh.nrows):
            v = [c.value for c in sh.row(r)]
            if not v[0] or not isinstance(v[1], float) or str(v[0]).startswith("Итого"):  # служебные строки
                continue
            key = norm(v[0])
            num = lambda i: float(v[i] or 0)
            rows[key] = {"phrase": key, "raw_phrase": v[0], "requests": num(1),
                         **{f"clicks_{k}": num(c) for k, (c, _, _) in VOLUMES.items()},
                         **{f"cpc_{k}": num(p) for k, (_, p, _) in VOLUMES.items()},
                         **{f"budget_{k}": num(b) for k, (_, _, b) in VOLUMES.items()}}
    return rows


def main():
    ids = phrase_map()
    rows = read_rows()
    fields = ["id", "phrase", "requests"] + [f"{m}_{k}" for m in ("clicks", "cpc", "budget") for k in VOLUMES]
    agg = defaultdict(lambda: defaultdict(float))
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for key, r in sorted(rows.items()):
            iid = ids.get(key, "?")
            w.writerow({"id": iid, **r})
            a = agg[iid]
            a["phrases"] += 1
            for k in VOLUMES:
                a[f"clicks_{k}"] += r[f"clicks_{k}"]
                a[f"spend_{k}"] += r[f"clicks_{k}"] * r[f"cpc_{k}"]
    print("| ID | Фраз | Переходов/мес (объём 85) | CPC low (62), ₽ | CPC base (85), ₽ | CPC high (100), ₽ | Бюджет/мес (85), ₽ |")
    print("|---|---|---|---|---|---|---|")
    for iid, a in sorted(agg.items(), key=lambda kv: -(kv[1]["spend_85"] / kv[1]["clicks_85"] if kv[1]["clicks_85"] else 0)):
        cpc = {k: (a[f"spend_{k}"] / a[f"clicks_{k}"] if a[f"clicks_{k}"] else 0) for k in VOLUMES}
        print(f"| {iid} | {int(a['phrases'])} | {a['clicks_85']:,.0f} | {cpc['62']:.0f} | {cpc['85']:.0f} | {cpc['100']:.0f} | "
              f"{a['spend_85']:,.0f} |".replace(",", " "))
    unmatched = [r["raw_phrase"] for k, r in rows.items() if k not in ids]
    if unmatched:
        print(f"\nНе сопоставлены с идеями ({len(unmatched)}): " + "; ".join(unmatched[:20]))


if __name__ == "__main__":
    main()
