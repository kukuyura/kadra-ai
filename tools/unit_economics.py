#!/usr/bin/env python3
"""Модель unit-экономики, теста на 50 000 ₽, P&L на 12 мес, Монте-Карло и tornado.

Использование:
    python3 tools/unit_economics.py docs/02-research/<ID>/assumptions.yaml
    python3 tools/unit_economics.py <yaml> --mc 20000 --seed 42

Формат YAML — docs/templates/assumptions-template.yaml.
Любой числовой параметр можно задать числом или диапазоном {low, base, high}
(в Монте-Карло используется треугольное распределение).
"""
import argparse
import random
import statistics
import sys

import yaml

RANGED = [
    ("funnel", "cpc"),
    ("funnel", "cr_click_to_lead"),
    ("funnel", "cr_lead_to_paid"),
    ("economics", "avg_check"),
    ("economics", "gross_margin"),
    ("economics", "repeat_purchases_12m"),
    ("growth", "seo_leads_growth"),
]


def val(x, mode="base"):
    if isinstance(x, dict):
        return float(x[mode])
    return float(x)


def tri(x, rng):
    if not isinstance(x, dict):
        return float(x)
    lo, mode, hi = float(x["low"]), float(x["base"]), float(x["high"])
    if hi <= lo:
        return mode
    return rng.triangular(lo, hi, mode)


def point(cfg, sampler):
    """Собирает плоский словарь параметров, прогоняя ranged-поля через sampler."""
    p = {}
    for sec, key in RANGED:
        raw = cfg.get(sec, {}).get(key)
        if raw is None:
            continue
        p[key] = sampler(raw, sec, key)
    p["test_budget"] = float(cfg.get("test_budget", 50000))
    fx = cfg.get("fixed", {})
    p["capex"] = float(fx.get("capex", 0))
    p["opex_month"] = float(fx.get("opex_month", 0))
    gr = cfg.get("growth", {})
    p["monthly_paid_budget"] = float(gr.get("monthly_paid_budget", p["test_budget"]))
    p["seo_start_month"] = int(gr.get("seo_start_month", 4))
    p["seo_leads_month1"] = float(gr.get("seo_leads_month1", 0))
    p.setdefault("seo_leads_growth", 1.0)
    p.setdefault("repeat_purchases_12m", 0.0)
    p["months"] = int(cfg.get("horizon_months", 12))
    return p


def metrics(p):
    clicks = p["test_budget"] / p["cpc"]
    leads = clicks * p["cr_click_to_lead"]
    paid = leads * p["cr_lead_to_paid"]
    cpl = p["test_budget"] / leads if leads else float("inf")
    cac = p["test_budget"] / paid if paid else float("inf")
    first_margin = p["avg_check"] * p["gross_margin"]
    ltv12 = first_margin * (1 + p["repeat_purchases_12m"])
    # P&L: месяц 1 = тест, далее monthly_paid_budget; SEO-лиды с seo_start_month
    months = p["months"]
    cohorts = []
    cash = -p["capex"]
    cum = []
    breakeven_op = None
    payback_full = None
    repeat_per_month = p["repeat_purchases_12m"] / 11 if p["repeat_purchases_12m"] else 0
    for m in range(1, months + 1):
        budget = p["test_budget"] if m == 1 else p["monthly_paid_budget"]
        paid_new = budget / cac if cac != float("inf") else 0
        seo_leads = 0.0
        if m >= p["seo_start_month"]:
            seo_leads = p["seo_leads_month1"] * (p["seo_leads_growth"] ** (m - p["seo_start_month"]))
        paid_new += seo_leads * p["cr_lead_to_paid"]
        cohorts.append(paid_new)
        repeat_buyers = sum(c for i, c in enumerate(cohorts[:-1]) if m - (i + 1) <= 11) * repeat_per_month
        revenue = (paid_new + repeat_buyers) * p["avg_check"]
        gross = revenue * p["gross_margin"]
        op = gross - budget - p["opex_month"]
        cash += op
        cum.append(cash)
        if breakeven_op is None and op > 0:
            breakeven_op = m
        if payback_full is None and cash >= 0:
            payback_full = m
    return {
        "clicks": clicks, "leads": leads, "paid": paid, "cpl": cpl, "cac": cac,
        "avg_check": p["avg_check"], "first_margin": first_margin, "ltv12": ltv12,
        "ltv_cac": ltv12 / cac if cac else float("inf"),
        "check_gt_cac": p["avg_check"] > cac,
        "first_margin_gt_cac": first_margin > cac,
        "test_gross_profit": paid * first_margin - p["test_budget"],
        "breakeven_op": breakeven_op, "payback_full": payback_full,
        "cash_end": cum[-1], "cum": cum,
    }


def fmt(x, nd=0):
    if x is None:
        return "—"
    if x == float("inf"):
        return "∞"
    return f"{x:,.{nd}f}".replace(",", " ")


def report_base(cfg):
    p = point(cfg, lambda raw, s, k: val(raw))
    r = metrics(p)
    print(f"# {cfg.get('idea', '?')} — {cfg.get('name', '')}\n")
    print("## Базовый сценарий\n")
    print("| Метрика | Значение |\n|---|---|")
    rows = [
        ("Тестовый бюджет, ₽", fmt(p["test_budget"])),
        ("Клики", fmt(r["clicks"])),
        ("Лиды", fmt(r["leads"], 1)),
        ("Оплаты", fmt(r["paid"], 1)),
        ("CPL, ₽", fmt(r["cpl"])),
        ("CAC, ₽", fmt(r["cac"])),
        ("Средний чек, ₽", fmt(r["avg_check"])),
        ("Маржа с первой покупки, ₽", fmt(r["first_margin"])),
        ("LTV 12 мес (маржинальный), ₽", fmt(r["ltv12"])),
        ("LTV/CAC", fmt(r["ltv_cac"], 2)),
        ("Чек > CAC", "да" if r["check_gt_cac"] else "**НЕТ**"),
        ("Маржа 1-й покупки > CAC", "да" if r["first_margin_gt_cac"] else "нет"),
        ("Валовая прибыль теста минус бюджет, ₽", fmt(r["test_gross_profit"])),
        ("Месяц операционной безубыточности", fmt(r["breakeven_op"])),
        ("Месяц полной окупаемости (вкл. capex)", fmt(r["payback_full"])),
        (f"Денежная позиция на мес. {p['months']}, ₽", fmt(r["cash_end"])),
    ]
    for a, b in rows:
        print(f"| {a} | {b} |")
    print("\nНакопленный кэш по месяцам, ₽: " + ", ".join(fmt(c) for c in r["cum"]))
    return p, r


def monte_carlo(cfg, n, seed):
    rng = random.Random(seed)
    res = [metrics(point(cfg, lambda raw, s, k: tri(raw, rng))) for _ in range(n)]

    def pct(xs, q):
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(q * len(xs)))]

    cac = [r["cac"] for r in res]
    paid = [r["paid"] for r in res]
    pb = [r["payback_full"] for r in res]
    print(f"\n## Монте-Карло (n={n})\n")
    print("| Метрика | P10 | P50 | P90 |\n|---|---|---|---|")
    for name, xs in [("CAC, ₽", cac), ("Оплат в тесте", paid), ("LTV/CAC", [r["ltv_cac"] for r in res]),
                     ("Кэш на конец горизонта, ₽", [r["cash_end"] for r in res])]:
        print(f"| {name} | {fmt(pct(xs, .1), 1)} | {fmt(pct(xs, .5), 1)} | {fmt(pct(xs, .9), 1)} |")
    share = lambda f: sum(1 for r in res if f(r)) / n
    print("\n| Вероятность | Значение |\n|---|---|")
    print(f"| P(чек > CAC) | {share(lambda r: r['check_gt_cac']):.0%} |")
    print(f"| P(маржа 1-й покупки > CAC) | {share(lambda r: r['first_margin_gt_cac']):.0%} |")
    print(f"| P(≥ 5 оплат в тесте) | {share(lambda r: r['paid'] >= 5):.0%} |")
    for m in (3, 6, 12):
        print(f"| P(полная окупаемость ≤ {m} мес) | {sum(1 for x in pb if x is not None and x <= m) / n:.0%} |")


def tornado(cfg):
    base_p = point(cfg, lambda raw, s, k: val(raw))
    base = metrics(base_p)["cash_end"]
    rows = []
    for sec, key in RANGED:
        raw = cfg.get(sec, {}).get(key)
        if not isinstance(raw, dict):
            continue
        out = []
        for mode in ("low", "high"):
            p = point(cfg, lambda r_, s, k, mode=mode, key=key: val(r_, mode) if k == key else val(r_))
            out.append(metrics(p)["cash_end"] - base)
        rows.append((key, out[0], out[1], abs(out[1] - out[0])))
    rows.sort(key=lambda x: -x[3])
    print("\n## Чувствительность (tornado): Δ кэша на конец горизонта vs базовый, ₽\n")
    print("| Параметр | при low | при high | размах |\n|---|---|---|---|")
    for k, lo, hi, sp in rows:
        print(f"| {k} | {fmt(lo)} | {fmt(hi)} | {fmt(sp)} |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("yaml_path")
    ap.add_argument("--mc", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    with open(a.yaml_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    report_base(cfg)
    if a.mc:
        monte_carlo(cfg, a.mc, a.seed)
    tornado(cfg)


if __name__ == "__main__":
    sys.exit(main())
