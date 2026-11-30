#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""«День 0» для группы A RegTech: R08, R16, R03, R06, R10.

Считает:
  1) долю коммерческих подфраз в топ-50 каждого сида (урок 27);
  2) ёмкость кластеров в Яндекс.Директе (клики/мес, CPC, бюджет) при охвате 62/85/100;
  3) воронку на тестовом бюджете 50 000 ₽ и CAC против чека (C2/C3).

Запуск:
    python3 -I docs/02-research/R-block-screen/scripts/day0_group_a.py
Данные берутся относительно корня репозитория (Path(__file__).resolve().parents[4]).
Только stdlib.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]  # docs/02-research/R-block-screen/scripts/ -> корень репозитория
WS_RAW = ROOT / "data" / "wordstat" / "raw"
DIRECT = ROOT / "data" / "direct" / "forecast.csv"

IDS = ["R08", "R16", "R03", "R06", "R10"]

TEST_BUDGET = 50_000.0

# Коммерческий маркер (как в day0_r18.py): намерение купить/заказать/узнать цену.
COMMERCIAL = re.compile(
    r"аутсорс|услуг|стоимост|цена|цены|заказ|под ключ|прайс|купить|куплю|"
    r"сопровожден|тариф|разработк|оформлен|подготовк|изготов|сделать|"
    r"консультац|юрист|адвокат|фирм|компани|агентств|сервис|подписк",
    re.I,
)
# Антимаркер: «вакансия/должность/обучение» — не покупка продукта (урок R18 §1.1).
NOT_BUY = re.compile(r"вакансии|вакансия|резюме|работа\b|зарплат|курсы|обучение|учебн", re.I)


def load_core(idea_id: str) -> dict:
    path = WS_RAW / f"{idea_id}.json"
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def analyse_core(idea_id: str) -> list[dict]:
    """Доля коммерческих подфраз в топ-50 по каждому сиду."""
    data = load_core(idea_id)
    rows = []
    for seed, payload in data.get("phrases", {}).items():
        top = payload.get("top") or {}
        results = top.get("results") or []
        head = top.get("total_count")
        total = sum(r["count"] for r in results)
        comm, comm_rows = 0, []
        for r in results:
            ph, cnt = r["phrase"], r["count"]
            if COMMERCIAL.search(ph) and not NOT_BUY.search(ph):
                comm += cnt
                comm_rows.append((ph, cnt))
        rows.append(
            {
                "seed": seed,
                "head": head,
                "sum_top": total,
                "commercial": comm,
                "share": (comm / total * 100) if total else 0.0,
                "top_commercial": sorted(comm_rows, key=lambda x: -x[1])[:6],
            }
        )
    return sorted(rows, key=lambda r: -(r["head"] or 0))


def load_direct() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {i: [] for i in IDS}
    with DIRECT.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["id"] in out:
                out[row["id"]].append(row)
    return out


def num(x: str) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def cluster(rows: list[dict], phrases: set[str]) -> dict:
    """Суммарные клики/бюджет/CPC кластера при охвате 62 и 85."""
    sel = [r for r in rows if r["phrase"] in phrases]
    res = {"n": len(sel), "requests": sum(num(r["requests"]) for r in sel)}
    for cov in ("62", "85"):
        clicks = sum(num(r[f"clicks_{cov}"]) for r in sel)
        budget = sum(num(r[f"budget_{cov}"]) for r in sel)
        res[f"clicks_{cov}"] = clicks
        res[f"budget_{cov}"] = budget
        res[f"cpc_{cov}"] = budget / clicks if clicks else 0.0
    return res


def funnel(cpc: float, check: float, cr_lead: tuple[float, ...] = (0.02, 0.05),
           cr_sale: tuple[float, ...] = (0.15, 0.30), budget: float = TEST_BUDGET) -> list[dict]:
    """CAC на тестовом бюджете при разных конверсиях."""
    out = []
    if cpc <= 0:
        return out
    clicks = budget / cpc
    for cl in cr_lead:
        for cs in cr_sale:
            sales = clicks * cl * cs
            cac = budget / sales if sales else float("inf")
            out.append(
                {
                    "cr_lead": cl, "cr_sale": cs, "clicks": clicks, "sales": sales,
                    "cac": cac, "verdict": "PASS" if cac < check else "FAIL",
                }
            )
    return out


# Коммерческие кластеры по каждой идее (фразы из forecast.csv)
CLUSTERS = {
    "R08": {
        "commercial": {"разработка документов по пожарной безопасности", "заказать план эвакуации",
                       "пожарный аудит"},
        "mixed": {"документы по пожарной безопасности", "документы по пожарной безопасности организации",
                  "план эвакуации"},
        "info": {"инструкция по пожарной безопасности", "журнал инструктажа по пожарной безопасности",
                 "приказы по пожарной безопасности", "какие документы должны быть по пожарной безопасности",
                 "перечень документов по пожарной безопасности",
                 "инструкция по пожарной безопасности в организации"},
    },
    "R16": {
        "commercial": {"регистрация опо под ключ"},
        "mixed": {"регистрация опо", "регистрация опо в ростехнадзоре", "документы для регистрации опо"},
        "info": {"декларация промышленной безопасности", "промышленная безопасность документы",
                 "документы промышленной безопасности ростехнадзора",
                 "перечень документов промышленной безопасности"},
    },
    "R06": {
        "commercial": {"тендерное сопровождение", "тендерное сопровождение под ключ",
                       "тендерное сопровождение цена", "услуги тендерного сопровождения",
                       "сервис для поиска тендеров"},
        "mixed": {"поиск тендеров", "поиск тендеров по всем площадкам", "система поиска тендеров"},
        "info": set(),
    },
    "R03": {"commercial": set(), "mixed": set(), "info": set()},  # нет данных Директа
    "R10": {"commercial": set(), "mixed": set(), "info": set()},  # нет данных Директа
}

CHECKS = {  # маржинальная база первой продажи / LTV90, ₽
    "R08": 7_000.0,
    "R16": 30_000.0,
    "R03": 100_000.0,
    "R06": 15_000.0,
    "R10": 3_000.0,   # цена лида юрфирме
}


def main() -> None:
    direct = load_direct()
    for idea in IDS:
        print("=" * 78)
        print(f"### {idea}")
        print("--- 1. Доля коммерческих подфраз в топ-50 ядра ---")
        for r in analyse_core(idea):
            print(f"  {r['seed'][:58]:58} head={r['head']:>7} Σtop50={r['sum_top']:>8} "
                  f"comm={r['commercial']:>6} share={r['share']:.2f}%")
            for ph, cnt in r["top_commercial"]:
                print(f"      · {ph[:62]:62} {cnt}")
        print("--- 4. Ёмкость в Директе по кластерам (охват 62 / 85) ---")
        rows = direct[idea]
        if not rows:
            print("  НЕТ ДАННЫХ Директа по этому ID (пробел, см. §Пробелы)")
        for name, phrases in CLUSTERS[idea].items():
            if not phrases:
                continue
            c = cluster(rows, phrases)
            print(f"  {name:11} фраз={c['n']:2} показы={c['requests']:>9.0f} "
                  f"clicks62={c['clicks_62']:>7.0f} cpc62={c['cpc_62']:>7.1f} ₽ "
                  f"бюджет62={c['budget_62']:>10.0f} ₽ | clicks85={c['clicks_85']:>7.0f} "
                  f"cpc85={c['cpc_85']:>7.1f} ₽")
        # воронка по коммерческому кластеру
        comm = cluster(rows, CLUSTERS[idea]["commercial"]) if rows else None
        if comm and comm["clicks_85"]:
            check = CHECKS[idea]
            print(f"--- Воронка на 50 000 ₽ по коммерческому кластеру "
                  f"(CPC85={comm['cpc_85']:.1f} ₽, чек/база {check:.0f} ₽) ---")
            for f in funnel(comm["cpc_85"], check):
                print(f"  CR {f['cr_lead']*100:>4.1f}% × {f['cr_sale']*100:>4.1f}% → "
                      f"клики {f['clicks']:>6.0f}, продаж {f['sales']:>6.2f}, "
                      f"CAC {f['cac']:>9.0f} ₽  {f['verdict']}")
            months = TEST_BUDGET / comm["budget_85"] if comm["budget_85"] else float("inf")
            print(f"  Ёмкость: {comm['clicks_85']:.0f} кликов/мес, "
                  f"бюджет {comm['budget_85']:.0f} ₽/мес → 50 000 ₽ тратятся {months:.1f} мес.")
        print()


if __name__ == "__main__":
    main()
