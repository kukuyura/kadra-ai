#!/usr/bin/env python3
"""R07 — расчёты раздела 07-quant.md (quant-analyst, 2026-09-30).

Запуск из любой папки:
    python3 docs/02-research/R07-sanpin/scripts/r07_quant.py            # всё
    python3 docs/02-research/R07-sanpin/scripts/r07_quant.py --n 20000 --seed 42

Только стандартная библиотека + PyYAML (numpy/scipy в окружении нет).
Опирается на tools/unit_economics.py (та же логика P&L) и assumptions.yaml.

Секции вывода:
  A. Аудит воронки 04-marketing §4.2 (пересчёт по кампаниям, чувствительность к CPC A/B)
  B. Монте-Карло: независимый сэмплинг (как в tools), коррелированный (копула), ранговая чувствительность
  C. Сценарии финансиста с исправленной SEO-конверсией + MC «комбо» (lean + 8 900 + только A+B)
  D. Дизайн smoke-теста: Пуассон/биномиальные OC-кривые, мощность, нужный бюджет, Beta-Binomial апостериор
  E. Прокси-метрики и контрольная точка КТ-2
"""
import argparse
import copy
import math
import random
import statistics
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import unit_economics as ue  # noqa: E402

YAML = HERE.parent / "assumptions.yaml"
CFG = yaml.safe_load(YAML.read_text(encoding="utf-8"))
NORM = statistics.NormalDist()
BUDGET = 50000.0
VAT = 1.22
VAR_RUB = 2225 + 300 + 50           # санврач + резерв обновления + прочее, ₽ на заказ (06-finance §2.2)


def margin_for(check):
    """Маржа как функция чека: 1 − (эквайринг 2 % + УСН 6 %) − фиксированные рубли / чек."""
    return 1 - 0.08 - VAR_RUB / check


def fmt(x, nd=0):
    if x is None:
        return "—"
    if x == float("inf"):
        return "∞"
    return f"{x:,.{nd}f}".replace(",", " ")


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


# ---------------------------------------------------------------------------
# Распределения (без scipy)
# ---------------------------------------------------------------------------
def pois_cdf(k, lam):
    """P(X <= k), X ~ Poisson(lam)."""
    if k < 0:
        return 0.0
    term = math.exp(-lam)
    s = term
    for i in range(1, int(k) + 1):
        term *= lam / i
        s += term
    return min(1.0, s)


def pois_sf(k, lam):
    """P(X >= k)."""
    return 1.0 - pois_cdf(k - 1, lam)


def binom_cdf(k, n, p):
    if k < 0:
        return 0.0
    s = 0.0
    lp, lq = math.log(p), math.log1p(-p)
    for i in range(0, int(k) + 1):
        s += math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq)
    return min(1.0, s)


def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 300, 3e-14, 1e-300
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > FPMIN else FPMIN)
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > FPMIN else FPMIN)
        c = 1 + aa / c
        c = c if abs(c) > FPMIN else FPMIN
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > FPMIN else FPMIN)
        c = 1 + aa / c
        c = c if abs(c) > FPMIN else FPMIN
        de = d * c
        h *= de
        if abs(de - 1) < EPS:
            break
    return h


def beta_cdf(x, a, b):
    """Регуляризованная неполная бета-функция I_x(a, b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbt = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x)
    if x < (a + 1) / (a + b + 2):
        return math.exp(lbt) * _betacf(a, b, x) / a
    return 1 - math.exp(lbt) * _betacf(b, a, 1 - x) / b


def beta_ppf(q, a, b):
    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if beta_cdf(mid, a, b) < q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def pois_ci(k, conf=0.90):
    """Точный (Гарвуд) ДИ для λ при наблюдении k."""
    a = (1 - conf) / 2

    def solve(f, target):
        lo, hi = 0.0, 200.0
        for _ in range(200):
            mid = (lo + hi) / 2
            if f(mid) > target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2
    lo = 0.0 if k == 0 else solve(lambda l: pois_sf(k, l) * -1, -a)  # P(X>=k|l)=a
    hi = solve(lambda l: pois_cdf(k, l), a)                             # P(X<=k|l)=a
    return lo, hi


def tri_ppf(u, lo, mode, hi):
    if hi <= lo:
        return mode
    c = (mode - lo) / (hi - lo)
    if u < c:
        return lo + math.sqrt(u * (hi - lo) * (mode - lo))
    return hi - math.sqrt((1 - u) * (hi - lo) * (hi - mode))


def tri_of(raw, u):
    if not isinstance(raw, dict):
        return float(raw)
    return tri_ppf(u, float(raw["low"]), float(raw["base"]), float(raw["high"]))


# ---------------------------------------------------------------------------
# P&L с раздельными CAC теста и масштаба и собственной SEO-конверсией
# (логика та же, что ue.metrics; при cac_scale = cac_test и seo_cr = cr_lead_to_paid совпадает до рубля)
# ---------------------------------------------------------------------------
def pnl2(check, margin, cac_test, cac_scale, seo_cr, repeat, opex, capex, budget, seo_m1, seo_g,
         seo_start=4, months=12, test_budget=BUDGET, seo_cap=None):
    cohorts, cash, cum, be, pb = [], -capex, [], None, None
    rpm = repeat / 11 if repeat else 0
    for m in range(1, months + 1):
        b = test_budget if m == 1 else budget
        cac = cac_test if m == 1 else cac_scale
        new = b / cac if cac not in (0, float("inf")) else 0
        if m >= seo_start:
            mm = m if seo_cap is None else min(m, seo_cap)   # seo_cap: после этого месяца SEO-лиды на плато
            new += seo_m1 * seo_g ** (mm - seo_start) * seo_cr
        cohorts.append(new)
        rep = sum(c for i, c in enumerate(cohorts[:-1]) if m - (i + 1) <= 11) * rpm
        op = (new + rep) * check * margin - b - opex
        cash += op
        cum.append(cash)
        if be is None and op > 0:
            be = m
        if pb is None and cash >= 0:
            pb = m
    return {"cash_end": cash, "breakeven_op": be, "payback_full": pb, "min_cash": min(cum), "cum": cum}


def base_point(cfg=CFG):
    return ue.point(cfg, lambda raw, s, k: ue.val(raw))


# ---------------------------------------------------------------------------
# A. Аудит воронки маркетолога
# ---------------------------------------------------------------------------
CAMP = {  # 04-marketing §4.1–4.2, база: бюджет с НДС, CPC без НДС, CR клик→лид, CR лид→оплата
    "A": (16000, 60, 0.06, 0.30),
    "B": (16000, 19, 0.07, 0.07),
    "C": (8000, 11, 0.10, 0.015),
    "D": (3000, 18, 0.03, 0.05),
    "E": (7000, 32, 0.07, 0.03),
}


def funnel(camp):
    rows, tc, tl, tp = [], 0, 0, 0
    for k, (b, cpc, c1, c2) in camp.items():
        cl = b / (cpc * VAT)
        ld = cl * c1
        pd = ld * c2
        rows.append((k, b, cpc, cl, ld, pd, c1 * c2))
        tc, tl, tp = tc + cl, tl + ld, tp + pd
    return rows, tc, tl, tp


def section_a():
    print("## A. Аудит воронки 04-marketing §4.2\n")
    rows, tc, tl, tp = funnel(CAMP)
    print("| Кампания | Бюджет | CPC без НДС | Клики | Лиды | Оплаты | Клик→оплата |\n|---|---|---|---|---|---|---|")
    for k, b, cpc, cl, ld, pd, cr in rows:
        print(f"| {k} | {fmt(b)} | {cpc} | {fmt(cl)} | {fmt(ld, 1)} | {fmt(pd, 2)} | {cr*100:.2f} % |")
    print(f"| Итого | 50 000 | {BUDGET/tc:.1f} (с НДС) | {fmt(tc)} | {fmt(tl, 1)} | {fmt(tp, 2)} | {tp/tc*100:.2f} % |")
    print(f"\nCAC = {fmt(BUDGET/tp)} ₽; CR клик→лид {tl/tc*100:.2f} %, лид→оплата {tp/tl*100:.2f} %; "
          f"доля оплат A+B {(rows[0][5]+rows[1][5])/tp*100:.0f} %")

    print("\n### Чувствительность к CPC, взятому по аналогии\n")
    print("| Вариант | Оплаты | CAC, ₽ | Клик→оплата (смешанная) |\n|---|---|---|---|")
    variants = [
        ("База маркетолога", {}),
        ("A по взвешенному прогнозу Директа 72 ₽ (вместо 60)", {"A": 72}),
        ("B = 27 ₽ (пессимистичный CPC маркетолога)", {"B": 27}),
        ("B = 31 ₽ (как «ППК хассп» cpc_100 30,8)", {"B": 31}),
        ("A = 72 и B = 27", {"A": 72, "B": 27}),
        ("A = 72 и B = 31", {"A": 72, "B": 31}),
    ]
    for name, over in variants:
        c = {k: (v[0], over.get(k, v[1]), v[2], v[3]) for k, v in CAMP.items()}
        _, tc2, _, tp2 = funnel(c)
        print(f"| {name} | {tp2:.1f} | {fmt(BUDGET/tp2)} | {tp2/tc2*100:.2f} % |")

    # A+B после теста: CAC и ёмкость
    a, b = CAMP["A"], CAMP["B"]
    cla, clb = a[0] / (a[1] * VAT), b[0] / (b[1] * VAT)
    pa, pb = cla * a[2] * a[3], clb * b[2] * b[3]
    print(f"\nA+B: CPC с НДС {(a[0]+b[0])/(cla+clb):.1f}, CR к→л {(cla*a[2]+clb*b[2])/(cla+clb)*100:.2f} %, "
          f"л→о {(pa+pb)/(cla*a[2]+clb*b[2])*100:.1f} %, CAC {fmt((a[0]+b[0])/(pa+pb))} ₽")
    for ca, cb in [(72, 19), (60, 27), (72, 27), (72, 31)]:
        pa2 = a[0] / (ca * VAT) * a[2] * a[3]
        pb2 = b[0] / (cb * VAT) * b[2] * b[3]
        print(f"  A+B при CPC A {ca} / B {cb}: CAC {fmt((a[0]+b[0])/(pa2+pb2))} ₽ (маржа 1-й покупки 4 350 при 6 900; 6 260 при 8 900)")
    cap_a = [n * a[1] * VAT for n in (180, 220)]
    cap_a72 = [n * 72 * VAT for n in (180, 220)]
    cap_b = [n * b[1] * VAT for n in (600, 1000)]
    print(f"Ёмкость поиска, ₽/мес с НДС: A {fmt(cap_a[0])}–{fmt(cap_a[1])} (при 72 ₽: {fmt(cap_a72[0])}–{fmt(cap_a72[1])}); "
          f"B {fmt(cap_b[0])}–{fmt(cap_b[1])} [B — по аналогии, прогноза нет]; "
          f"подтверждённая прогнозом коммерция: 7 201 × 1,22 = {fmt(7201*VAT)}")
    # SEO: конверсия в эквиваленте смешанного лида
    print("\nSEO-лиды в модели: seo_leads_month1 = 20 «смешанных лидов» × cr_lead_to_paid (0,064) → "
          f"мес. 4: {20*0.064:.2f}, мес. 6: {20*1.2**2*0.064:.2f}, мес. 9: {20*1.2**5*0.064:.2f}, мес. 12: {20*1.2**8*0.064:.2f} оплат "
          "(маркетолог §2.3: мес. 6 — 2–5, мес. 9 — 4–10)")


# ---------------------------------------------------------------------------
# B. Монте-Карло
# ---------------------------------------------------------------------------
KEYS = ["cpc", "cr_click_to_lead", "cr_lead_to_paid", "avg_check", "gross_margin", "repeat_purchases_12m", "seo_leads_growth"]
RAW = {k: CFG.get(s, {}).get(k) for s, k in ue.RANGED}


def draw(rng, rho=0.0):
    """Сэмпл параметров. rho > 0 — гауссова копула: «качество рынка» Z двигает CR вверх, CPC вниз, чек и SEO вверх."""
    if rho <= 0:
        u = {k: rng.random() for k in KEYS}
    else:
        z = rng.gauss(0, 1)
        sign = {"cpc": -1, "cr_click_to_lead": 1, "cr_lead_to_paid": 1, "avg_check": 1, "seo_leads_growth": 1}
        u = {}
        for k in KEYS:
            if k in sign:
                x = math.sqrt(rho) * sign[k] * z + math.sqrt(1 - rho) * rng.gauss(0, 1)
                u[k] = NORM.cdf(x)
            else:
                u[k] = rng.random()
    return {k: tri_of(RAW[k], u[k]) for k in KEYS}


def point_from(vals, **over):
    p = base_point()
    p.update(vals)
    p.update(over)
    return p


def spearman(x, y):
    def ranks(v):
        idx = sorted(range(len(v)), key=lambda i: v[i])
        r = [0] * len(v)
        for pos, i in enumerate(idx):
            r[i] = pos
        return r
    rx, ry = ranks(x), ranks(y)
    return statistics.correlation(rx, ry)


def mc_summary(res, label):
    n = len(res)
    share = lambda f: sum(1 for r in res if f(r)) / n
    cac = [r["cac"] for r in res]
    paid = [r["paid"] for r in res]
    cash = [r["cash_end"] for r in res]
    print(f"| {label} | {fmt(pct(paid,.1),1)} / {fmt(pct(paid,.5),1)} / {fmt(pct(paid,.9),1)} | "
          f"{fmt(pct(cac,.1))} / {fmt(pct(cac,.5))} / {fmt(pct(cac,.9))} | "
          f"{share(lambda r: r['check_gt_cac']):.0%} | {share(lambda r: r['first_margin_gt_cac']):.0%} | "
          f"{share(lambda r: r['paid'] >= 15):.0%} | {share(lambda r: r['paid'] < 8):.0%} | "
          f"{fmt(pct(cash,.1)/1000)} / {fmt(pct(cash,.5)/1000)} / {fmt(pct(cash,.9)/1000)} | "
          f"{share(lambda r: r['payback_full'] is not None and r['payback_full'] <= 12):.1%} |")


def section_b(n, seed):
    print("\n## B. Монте-Карло\n")
    print("| Прогон | Оплат в тесте P10/P50/P90 | CAC P10/P50/P90, ₽ | P(чек>CAC) | P(маржа>CAC) | P(≥15 оплат) | P(<8 оплат) | Кэш мес.12 P10/P50/P90, тыс. ₽ | P(окуп. ≤12) |")
    print("|---|---|---|---|---|---|---|---|---|")
    runs = {}
    for label, rho, over in [
        ("Независимый (как tools, YAML-база)", 0.0, {}),
        ("Копула ρ = 0,5 (YAML-база)", 0.5, {}),
        ("Копула ρ = 0,8 (≈ сценарии маркетолога)", 0.8, {}),
        ("Независимый, lean (opex 13 000, capex 100 000)", 0.0, {"opex_month": 13000, "capex": 100000}),
        ("Копула ρ = 0,5, lean", 0.5, {"opex_month": 13000, "capex": 100000}),
    ]:
        rng = random.Random(seed)
        vals = [draw(rng, rho) for _ in range(n)]
        res = [ue.metrics(point_from(v, **over)) for v in vals]
        runs[label] = (vals, res)
        mc_summary(res, label)

    # ранговая чувствительность (независимый прогон)
    vals, res = runs["Независимый (как tools, YAML-база)"]
    print("\n### Ранговая чувствительность (Спирмен, независимый прогон), доля объяснённой дисперсии рангов ≈ ρ²/Σρ²\n")
    print("| Параметр | ρ с кэшем мес. 12 | доля | ρ с оплатами в тесте | доля |\n|---|---|---|---|---|")
    cash = [r["cash_end"] for r in res]
    paid = [r["paid"] for r in res]
    rows = []
    for k in KEYS:
        x = [v[k] for v in vals]
        rows.append((k, spearman(x, cash), spearman(x, paid)))
    s1 = sum(r[1] ** 2 for r in rows)
    s2 = sum(r[2] ** 2 for r in rows)
    for k, a, b in sorted(rows, key=lambda r: -abs(r[1])):
        print(f"| {k} | {a:+.2f} | {a*a/s1:.0%} | {b:+.2f} | {b*b/s2:.0%} |")

    print("\nTornado в абсолютных Δ кэша не зависит от opex/capex (они входят аддитивно): для lean-структуры размахи те же, что у tools.")


# ---------------------------------------------------------------------------
# C. Сценарии финансиста: исправление SEO-конверсии и MC «комбо»
# ---------------------------------------------------------------------------
def section_c(n, seed):
    print("\n## C. Проверка управленческих вариантов 06-finance §6.2\n")
    p = base_point()
    cac_mix = BUDGET / (BUDGET / p["cpc"] * p["cr_click_to_lead"] * p["cr_lead_to_paid"])
    cac_ab = 35.2 / (0.0671 * 0.12)
    cac_ab85 = 35.2 / (0.0671 * 0.12 * 0.85)
    ch, m96 = 9600, margin_for(9600)
    common = dict(repeat=p["repeat_purchases_12m"], seo_m1=20, seo_g=1.20)
    print("| Вариант | Как у финансиста (SEO × CR A+B) | Исправлено (тест — все 5 кампаний, SEO × 0,064) |\n|---|---|---|")
    cases = [
        ("База (контроль: должно совпасть с −534 959)", dict(check=7500, margin=0.58, cac_test=cac_mix, cac_scale=cac_mix, opex=33000, capex=180000),
         dict(check=7500, margin=0.58, cac_test=cac_mix, cac_scale=cac_mix, opex=33000, capex=180000), 0.064, 0.064),
        ("Только A+B после теста", dict(check=7500, margin=0.58, cac_test=cac_ab, cac_scale=cac_ab, opex=33000, capex=180000),
         dict(check=7500, margin=0.58, cac_test=cac_mix, cac_scale=cac_ab, opex=33000, capex=180000), 0.12, 0.064),
        ("Цена 6 900, lean, только A+B", dict(check=7500, margin=0.58, cac_test=cac_ab, cac_scale=cac_ab, opex=13000, capex=100000),
         dict(check=7500, margin=0.58, cac_test=cac_mix, cac_scale=cac_ab, opex=13000, capex=100000), 0.12, 0.064),
        ("Комбо, исправлена только SEO-конверсия (тест тоже на CAC A+B, как у финансиста)",
         dict(check=ch, margin=m96, cac_test=cac_ab85, cac_scale=cac_ab85, opex=13000, capex=100000),
         dict(check=ch, margin=m96, cac_test=cac_ab85, cac_scale=cac_ab85, opex=13000, capex=100000), 0.12 * 0.85, 0.064 * 0.85),
        ("Комбо: цена 8 900 (CR −15 %), lean, только A+B", dict(check=ch, margin=m96, cac_test=cac_ab85, cac_scale=cac_ab85, opex=13000, capex=100000),
         dict(check=ch, margin=m96, cac_test=cac_mix / 0.85, cac_scale=cac_ab85, opex=13000, capex=100000), 0.12 * 0.85, 0.064 * 0.85),
    ]
    for name, fin, fix, seo_fin, seo_fix in cases:
        a = pnl2(seo_cr=seo_fin, budget=30000, **fin, **common)
        b = pnl2(seo_cr=seo_fix, budget=30000, **fix, **common)
        print(f"| {name} | кэш {fmt(a['cash_end'])}, окуп. {fmt(a['payback_full'])}, опер.+ {fmt(a['breakeven_op'])} | "
              f"кэш {fmt(b['cash_end'])}, окуп. {fmt(b['payback_full'])}, опер.+ {fmt(b['breakeven_op'])}, мин. кэш {fmt(b['min_cash'])} |")

    # Горизонт 24 мес для комбо (исправленного)
    for cap, lab in [(None, "SEO растёт ×1,2/мес все 24 мес (как в 06-finance)"), (12, "SEO на плато после мес. 12")]:
        b24 = pnl2(check=ch, margin=m96, cac_test=cac_mix / 0.85, cac_scale=cac_ab85, opex=13000, capex=100000,
                   seo_cr=0.064 * 0.85, budget=30000, months=24, seo_cap=cap, **common)
        print(f"\nКомбо (исправленное) на 24 мес, {lab}: окупаемость {fmt(b24['payback_full'])} мес, кэш мес. 24 {fmt(b24['cash_end'])}")
    for cap, lab in [(None, "рост все 24 мес"), (12, "плато после мес. 12")]:
        b = pnl2(check=7500, margin=0.58, cac_test=cac_mix, cac_scale=cac_mix, opex=33000, capex=180000, seo_cr=0.064,
                 budget=30000, months=24, seo_cap=cap, **common)
        print(f"База YAML на 24 мес, SEO {lab}: окупаемость {fmt(b['payback_full'])} мес, опер. плюс с мес. {fmt(b['breakeven_op'])}, кэш мес. 24 {fmt(b['cash_end'])}")

    # MC комбо: те же квантили для смешанной воронки теста и для A+B (комонотонно), эластичность цены — tri(0; 0,15; 0,30)
    print("\n### MC «комбо» (lean + цена 8 900 + масштаб только A+B), исправленная SEO-конверсия\n")
    print("| Прогон | Оплат в тесте P10/P50/P90 | CAC масштаба P50, ₽ | P(маржа>CAC масшт.) | Кэш мес.12 P10/P50/P90, тыс. ₽ | P(окуп. ≤12) | P(окуп. ≤24)* |")
    print("|---|---|---|---|---|---|---|")
    rel = {k: (float(RAW[k]["low"]) / float(RAW[k]["base"]), float(RAW[k]["high"]) / float(RAW[k]["base"])) for k in ("cpc", "cr_click_to_lead", "cr_lead_to_paid")}
    for label, rho in [("Независимый", 0.0), ("Копула ρ = 0,5", 0.5)]:
        rng = random.Random(seed)
        out = []
        for _ in range(n):
            v = draw(rng, rho)
            el = tri_ppf(rng.random(), 0.0, 0.15, 0.30)
            # квантиль относительно базы переносим на A+B
            f_cpc = v["cpc"] / 27.5
            f_c1 = v["cr_click_to_lead"] / 0.076
            f_c2 = v["cr_lead_to_paid"] / 0.064
            chk = v["avg_check"] * 9600 / 7500
            mg = margin_for(chk) + (v["gross_margin"] - 0.58)
            paid_test = BUDGET / v["cpc"] * v["cr_click_to_lead"] * v["cr_lead_to_paid"] * (1 - el)
            cac_t = BUDGET / paid_test
            cac_s = (35.2 * f_cpc) / (0.0671 * f_c1 * 0.12 * f_c2 * (1 - el))
            r12 = pnl2(check=chk, margin=mg, cac_test=cac_t, cac_scale=cac_s, seo_cr=v["cr_lead_to_paid"] * (1 - el),
                       repeat=v["repeat_purchases_12m"], opex=13000, capex=100000, budget=30000, seo_m1=20, seo_g=v["seo_leads_growth"])
            r24 = pnl2(check=chk, margin=mg, cac_test=cac_t, cac_scale=cac_s, seo_cr=v["cr_lead_to_paid"] * (1 - el),
                       repeat=v["repeat_purchases_12m"], opex=13000, capex=100000, budget=30000, seo_m1=20, seo_g=v["seo_leads_growth"], months=24, seo_cap=12)
            out.append((paid_test, cac_s, chk * mg > cac_s, r12, r24))
        pt = [o[0] for o in out]
        cs = [o[3]["cash_end"] for o in out]
        sh = lambda f: sum(1 for o in out if f(o)) / n
        print(f"| {label} | {pct(pt,.1):.1f} / {pct(pt,.5):.1f} / {pct(pt,.9):.1f} | {fmt(pct([o[1] for o in out],.5))} | "
              f"{sh(lambda o: o[2]):.0%} | {fmt(pct(cs,.1)/1000)} / {fmt(pct(cs,.5)/1000)} / {fmt(pct(cs,.9)/1000)} | "
              f"{sh(lambda o: o[3]['payback_full'] is not None and o[3]['payback_full'] <= 12):.0%} | "
              f"{sh(lambda o: o[4]['payback_full'] is not None and o[4]['payback_full'] <= 24):.0%} |")
    print("\n* 24 мес: после мес. 12 SEO-лиды на плато (волна 4282-26 затухает).")


# ---------------------------------------------------------------------------
# D. Дизайн smoke-теста
# ---------------------------------------------------------------------------
LAM_C3 = BUDGET / 7500          # 6,67 оплаты: CAC = чек 7 500 (граница C3), клик→оплата 0,37 % при 1 818 кликах
LAM_MARGIN = BUDGET / 4350      # 11,5: CAC = маржа 1-й покупки
LAM_PAYBACK = 15.3              # 06-finance §7.2, lean, чек 7 500: окупаемость ≤ 12 мес (клик→оплата 0,84 %)
N_CLICKS = 1818


def section_d():
    print("\n## D. Дизайн smoke-теста\n")
    print(f"Опорные интенсивности (оплат на 50 000 ₽): C3 λ0 = {LAM_C3:.2f} (CAC 7 500, {LAM_C3/N_CLICKS*100:.3f} %); "
          f"маржа = CAC λm = {LAM_MARGIN:.1f} ({LAM_MARGIN/N_CLICKS*100:.2f} %); окупаемость ≤ 12 мес (lean) λ1 = {LAM_PAYBACK} "
          f"({LAM_PAYBACK/N_CLICKS*100:.2f} %). Счёт оплат на фиксированный бюджет ~ Пуассон(50 000 / CAC).")

    print("\n### D1. OC-кривая: вероятность попасть в зону при истинном CAC\n")
    print("| Истинное: оплат на 50 000 (CAC; клик→оплата) | P(KILL: ≤ 7) | P(PIVOT: 8–14) | P(GO: ≥ 15) | P(≥ 12) | P(≥ 14) |")
    print("|---|---|---|---|---|---|")
    for lam in [3, 5, LAM_C3, 8.8, 10, LAM_MARGIN, 13, LAM_PAYBACK, 18, 20, 25, 29]:
        k7 = pois_cdf(7, lam)
        g15 = pois_sf(15, lam)
        print(f"| {lam:.1f} ({fmt(BUDGET/lam)} ₽; {lam/N_CLICKS*100:.2f} %) | {k7:.0%} | {1-k7-g15:.0%} | {g15:.0%} | {pois_sf(12, lam):.0%} | {pois_sf(14, lam):.0%} |")

    print("\n### D2. Критическое значение для H0: CAC ≥ чек (λ0 = 6,67) против H1 (λ1)\n")
    print("| H1 | k* (отвергаем H0 при X ≥ k*) | α = P(X ≥ k* | H0) | мощность P(X ≥ k* | H1) | биномиально (1 818 кликов): α / мощность |")
    print("|---|---|---|---|---|")
    for lam1, lab in [(LAM_PAYBACK, "окупаемость ≤ 12 мес (0,84 %)"), (LAM_MARGIN, "маржа = CAC (0,64 %)"), (8.8, "база (0,49 %)")]:
        for k in range(8, 16):
            a = pois_sf(k, LAM_C3)
            if a <= 0.05:
                pw = pois_sf(k, lam1)
                ab = 1 - binom_cdf(k - 1, N_CLICKS, LAM_C3 / N_CLICKS)
                pb = 1 - binom_cdf(k - 1, N_CLICKS, lam1 / N_CLICKS)
                print(f"| {lab} | {k} | {a:.3f} | {pw:.2f} | {ab:.3f} / {pb:.2f} |")
                break
    for k in (10, 11, 12, 13, 14, 15):
        print(f"| справочно, порог {k} | {k} | {pois_sf(k, LAM_C3):.3f} | {pois_sf(k, LAM_PAYBACK):.2f} (vs 0,84 %) | — |")

    print("\n### D3. Какой бюджет нужен для α ≤ 5 %, мощность ≥ 80 % (односторонний тест, Пуассон)\n")
    print("| Различаем | Бюджет, тыс. ₽ | Критическое число оплат | Клики при CPC 27,5 |\n|---|---|---|---|")
    pairs = [("0,37 % (C3) vs 0,84 % (окупаемость)", LAM_C3, LAM_PAYBACK),
             ("0,37 % vs 0,64 % (маржа = CAC)", LAM_C3, LAM_MARGIN),
             ("0,49 % (база) vs 0,84 %", 8.8, LAM_PAYBACK),
             ("0,64 % vs 0,84 %", LAM_MARGIN, LAM_PAYBACK),
             ("0,37 % vs 0,49 % (база)", LAM_C3, 8.8)]
    for lab, l0, l1 in pairs:
        found = None
        for m10 in range(2, 400):
            m = m10 / 10
            for k in range(1, 2000):
                if pois_sf(k, l0 * m) <= 0.05:
                    if pois_sf(k, l1 * m) >= 0.80:
                        found = (m, k)
                    break
            if found:
                break
        m, k = found
        print(f"| {lab} | {fmt(50*m)} | {k} | {fmt(N_CLICKS*m)} |")

    print("\n### D4. Beta-Binomial: апостериор конверсии клик→оплата после теста (1 818 кликов)\n")
    # информативный априор: моменты произведения двух треугольных CR из YAML
    rng = random.Random(7)
    s = [tri_of(RAW["cr_click_to_lead"], rng.random()) * tri_of(RAW["cr_lead_to_paid"], rng.random()) for _ in range(200000)]
    mu, var = statistics.fmean(s), statistics.pvariance(s)
    k_ = mu * (1 - mu) / var - 1
    a0, b0 = mu * k_, (1 - mu) * k_
    print(f"Априор из допущений 04/assumptions (CR1 × CR2): среднее {mu*100:.3f} %, sd {math.sqrt(var)*100:.3f} % → Beta({a0:.2f}; {b0:.0f}) "
          f"(эквивалент ≈ {a0:.1f} оплаты на {a0+b0:.0f} кликов). Нейтральный априор — Jeffreys Beta(0,5; 0,5).")
    rng = random.Random(8)
    s2 = []
    for _ in range(200000):
        z = rng.gauss(0, 1)
        u1 = NORM.cdf(math.sqrt(0.8) * z + math.sqrt(0.2) * rng.gauss(0, 1))
        u2 = NORM.cdf(math.sqrt(0.8) * z + math.sqrt(0.2) * rng.gauss(0, 1))
        s2.append(tri_of(RAW["cr_click_to_lead"], u1) * tri_of(RAW["cr_lead_to_paid"], u2))
    mu2, var2 = statistics.fmean(s2), statistics.pvariance(s2)
    print(f"Для сравнения, CR1 и CR2 скоррелированы (копула ρ = 0,8): среднее {mu2*100:.3f} %, sd {math.sqrt(var2)*100:.3f} %, "
          f"P10–P90 {pct(s2,.1)*100:.2f}–{pct(s2,.9)*100:.2f} % (независимо: {pct(s,.1)*100:.2f}–{pct(s,.9)*100:.2f} %)")
    print(f"Априорно: P(p < 0,37 %) = {beta_cdf(LAM_C3/N_CLICKS, a0, b0):.0%}, P(p > 0,64 %) = {1-beta_cdf(LAM_MARGIN/N_CLICKS, a0, b0):.0%}, "
          f"P(p > 0,84 %) = {1-beta_cdf(LAM_PAYBACK/N_CLICKS, a0, b0):.0%}")
    print("\n| Оплат из 1 818 кликов | CAC (точечно) | Jeffreys: медиана и 90 % ДИ клик→оплата | 90 % ДИ CAC, ₽ | P(p<0,37 %) | P(p>0,64 %) | P(p>0,84 %) | Информ. априор: P(p<0,37 %) / P(p>0,84 %) |")
    print("|---|---|---|---|---|---|---|---|")
    for k in [3, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 17, 20, 25]:
        a, b = k + 0.5, N_CLICKS - k + 0.5
        lo, med, hi = beta_ppf(0.05, a, b), beta_ppf(0.5, a, b), beta_ppf(0.95, a, b)
        ai, bi = a0 + k, b0 + N_CLICKS - k
        print(f"| {k} | {fmt(BUDGET/k)} | {med*100:.2f} % ({lo*100:.2f}–{hi*100:.2f} %) | {fmt(BUDGET/(hi*N_CLICKS))}–{fmt(BUDGET/(lo*N_CLICKS))} | "
              f"{beta_cdf(LAM_C3/N_CLICKS, a, b):.0%} | {1-beta_cdf(LAM_MARGIN/N_CLICKS, a, b):.0%} | {1-beta_cdf(LAM_PAYBACK/N_CLICKS, a, b):.0%} | "
              f"{beta_cdf(LAM_C3/N_CLICKS, ai, bi):.0%} / {1-beta_cdf(LAM_PAYBACK/N_CLICKS, ai, bi):.0%} |")

    print("\n### D5. Пороги при цене 8 900 (средний чек ≈ 9 600, маржа ≈ 65 %)\n")
    m96 = margin_for(9600)
    lam_c3_96 = BUDGET / 9600
    lam_m_96 = BUDGET / (9600 * m96)
    # порог окупаемости ≤ 12 мес lean при чеке 9 600: перебор числа оплат в тесте (масштаб на том же CAC, SEO как в базе)
    need = None
    for t10 in range(30, 400):
        t = t10 / 10
        cac = BUDGET / t
        r = pnl2(check=9600, margin=m96, cac_test=cac, cac_scale=cac, seo_cr=0.064, repeat=0.07, opex=13000, capex=100000,
                 budget=30000, seo_m1=20, seo_g=1.2)
        if r["payback_full"] and r["payback_full"] <= 12:
            need = t
            break
    need95 = None
    for t10 in range(30, 400):
        t = t10 / 10
        cac = BUDGET / t
        r = pnl2(check=9500, margin=margin_for(9500), cac_test=cac, cac_scale=cac, seo_cr=0.064, repeat=0.07, opex=13000, capex=100000,
                 budget=30000, seo_m1=20, seo_g=1.2)
        if r["payback_full"] and r["payback_full"] <= 12:
            need95 = t
            break
    print(f"C3: λ0 = {lam_c3_96:.2f} оплаты; маржа = CAC: {lam_m_96:.1f}; окупаемость ≤ 12 мес (lean, SEO как в базе): "
          f"≥ {need} оплат при чеке 9 600, ≥ {need95} при чеке 9 500.")
    for k in (9, 10, 11):
        print(f"  Порог GO {k}: α против C3 (λ0 {lam_c3_96:.2f}) = {pois_sf(k, lam_c3_96):.3f}; "
              f"мощность при базе с CR −15 % (λ = {8.8*0.85:.1f}) = {pois_sf(k, 8.8*0.85):.2f}; при λ = {need} — {pois_sf(k, need):.2f}")

    print("\n  OC при цене 8 900 (зоны KILL ≤ 5 / PIVOT 6–9 / GO ≥ 10):")
    for lam in [3, lam_c3_96, 6.5, 7.5, lam_m_96, need, 12, 15]:
        k5 = pois_cdf(5, lam)
        g10 = pois_sf(10, lam)
        print(f"  истинно {lam:.1f} оплат (CAC {fmt(BUDGET/lam)}): KILL {k5:.0%} / PIVOT {1-k5-g10:.0%} / GO {g10:.0%}")
    for lab, l0, l1 in [("C3 (5,21) vs окупаемость (9,5) при 8 900", lam_c3_96, need)]:
        for m10 in range(2, 400):
            m = m10 / 10
            ok = False
            for k in range(1, 2000):
                if pois_sf(k, l0 * m) <= 0.05:
                    ok = pois_sf(k, l1 * m) >= 0.80
                    break
            if ok:
                print(f"  Бюджет для α ≤ 5 %, мощность ≥ 80 %: {lab} — {50*m:.0f} тыс. ₽ (критическое {k} оплат)")
                break

    print("\n### D5b. Точность вторичных порогов продукта при ~15 покупателях\n")
    for lab, k, n in [("attach 25 % (4 из 15)", 4, 15), ("доля «Под ключ» 20 % (3 из 15)", 3, 15), ("возвраты 1 из 15", 1, 15)]:
        a, b = k + 0.5, n - k + 0.5
        print(f"  {lab}: 90 % ДИ {beta_ppf(0.05, a, b)*100:.0f}–{beta_ppf(0.95, a, b)*100:.0f} %")

    print("\n### D6. A/B-тест цены 6 900 vs 8 900 на этом бюджете\n")
    # 50/50 трафика: оплаты ~ Пуассон; различить падение CR на 15 % (Z-тест для отношения Пуассона, приближённо)
    for drop in (0.15, 0.30):
        # нужное число оплат в контроле для alpha=0,05 (двуст.), power 0,8: n ≈ (z_a+z_b)^2 (1 + 1/r)/ (ln r)^2 при лог-отношении
        r = 1 - drop
        za, zb = 1.96, 0.8416
        need_c = (za + zb) ** 2 * (1 + 1 / r) / (math.log(r) ** 2)
        print(f"  Падение CR на {drop:.0%}: нужно ≈ {need_c:.0f} оплат в контрольной группе (≈ {need_c*2:.0f} всего) "
              f"= ≈ {fmt(need_c*2*5654/1000)} тыс. ₽ рекламы при базовом CAC — против 8,8 оплат в тесте")


# ---------------------------------------------------------------------------
# E. Прокси-метрики и КТ-2
# ---------------------------------------------------------------------------
def section_e():
    print("\n## E. Прокси-метрики и контрольная точка КТ-2\n")
    # точность CR клик→лид и доли горячих лидов
    for lab, k, n in [("Клик→лид, все кампании (138 из 1 818)", 138, 1818),
                      ("Клик→лид A+B (61 из 909)", 61, 909),
                      ("Лид→оплата смешанная (8,8 из 138)", 9, 138),
                      ("Лид→оплата A (3,9 из 13)", 4, 13)]:
        a, b = k + 0.5, n - k + 0.5
        lo, hi = beta_ppf(0.05, a, b), beta_ppf(0.95, a, b)
        print(f"- {lab}: 90 % ДИ {lo*100:.1f}–{hi*100:.1f} % (относительная ширина ±{(hi-lo)/2/(k/n)*100:.0f} %)")
    # КТ-2: к 36 000 ₽ в A+B потрачено 22 500 ₽ (§4.1: A 11 000 + B 11 500)
    share = 22500 / 32000
    lam = {"оптимистичный": (29 + 94) * share, "базовый": (13 + 48) * share, "пессимистичный": (5 + 19) * share}
    print("\nКТ-2 (нед. 4, в A+B потрачено 22 500 ₽). Ожидаемые горячие+тёплые лиды A+B: " +
          ", ".join(f"{k} {v:.0f}" for k, v in lam.items()))
    print("\n| Правило СТОП на КТ-2 | P(стоп | опт.) | P(стоп | база) | P(стоп | пессим.) |\n|---|---|---|---|")
    for thr in (12, 18, 20, 25):
        print(f"| лиды A+B < {thr} | {pois_cdf(thr-1, lam['оптимистичный']):.1%} | {pois_cdf(thr-1, lam['базовый']):.1%} | {pois_cdf(thr-1, lam['пессимистичный']):.0%} |")
    # оплаты к КТ-2 с учётом лага: доля оплат, пришедших к нед. 4, ≈ 0,5 [оценка: окно тест + 30 дней]
    lag = 0.5
    paid_b = {"оптимистичный": 22.9 * share * lag, "базовый": 7.3 * share * lag, "пессимистичный": 1.4 * share * lag}
    print("| 0 оплат к КТ-2 (лаг: к нед. 4 пришло ≈ 50 % оплат) | " + " | ".join(f"{math.exp(-v):.0%}" for v in paid_b.values()) + " |")
    print("| лиды A+B < 20 ИЛИ 0 оплат | " + " | ".join(
        f"{1-(1-pois_cdf(19, lam[k]))*(1-math.exp(-paid_b[k])):.0%}" for k in lam) + " |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--only", default="ABCDE")
    a = ap.parse_args()
    if "A" in a.only:
        section_a()
    if "B" in a.only:
        section_b(a.n, a.seed)
    if "C" in a.only:
        section_c(a.n, a.seed)
    if "D" in a.only:
        section_d()
    if "E" in a.only:
        section_e()


if __name__ == "__main__":
    main()
