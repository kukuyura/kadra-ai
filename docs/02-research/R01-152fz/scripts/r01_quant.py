#!/usr/bin/env python3
"""R01 «152-ФЗ под ключ» — расчёты раздела 07-quant.md (quant-analyst, 2026-09-30).

Запуск из любой директории (только stdlib; numpy/scipy в окружении нет):
    python3 docs/02-research/R01-152fz/scripts/r01_quant.py                 # всё, n = 10 000
    python3 docs/02-research/R01-152fz/scripts/r01_quant.py --n 20000 --seed 42
    python3 docs/02-research/R01-152fz/scripts/r01_quant.py --only AD       # отдельные секции

Модель P&L НЕ дублируется: используется simulate() из r01_finance.py (финансист), воронка — из
r01_marketing_scen.py (маркетолог). Здесь добавлено:
  A. Аудит допущений: воронка по кампаниям, CPC и ёмкость против прогноза Директа, чек и доля «Экстренно»,
     доля заказов с годом «Защиты», согласованность SEO-прогноза.
  B. Монте-Карло с коррелированными параметрами (гауссова копула: фактор «рынок» и фактор «исполнение»),
     варианты: наёмное исполнение (lean / full) и «основатель-исполнитель» (F1: цены ×1,0; F2: цены ×1,3 +
     квартальный рескан, с эластичностью конверсии к цене).
  C. Tornado по группам параметров + ранговая доля дисперсии (Спирмен²).
  D. Дизайн smoke-теста: опорные точки λ, мощность и нужный бюджет, OC-кривые зон, Beta-Binomial апостериор,
     кампания C, attach/апгрейд, контрольная точка КТ-2.
"""
import argparse
import csv
import math
import random
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))

import r01_finance as F  # noqa: E402
from r01_marketing_scen import CAMPAIGNS, VAT  # noqa: E402

NORM = statistics.NormalDist()
BUDGET = 50_000.0
FORECAST = ROOT / "data/direct/forecast.csv"
BASE_P = F.pick("base")
BASE_CAMP = {n: CAMPAIGNS[n][2]["base"] for n in CAMPAIGNS}
Z_QUARTER = 125          # ₽ на сайт-мес. при квартальном рескане (06-finance §6.5)
LABOR_K = (1.4, 1.0, 0.8)  # множитель времени на заказ (pess, base, opt) [оценка: STOP продукта «> 3 ч» = ×1,36 к 2,2 ч]
ELAST = (0.70, 0.85, 1.00)  # множитель конверсии при ценах ×1,3 (pess, base, opt) [оценка, как в R07]


def fmt(x, nd=0):
    if x is None:
        return "—"
    return f"{x:,.{nd}f}".replace(",", " ")


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


# ---------------------------------------------------------------------------
# Распределения
# ---------------------------------------------------------------------------
def pois_cdf(k, lam):
    if k < 0:
        return 0.0
    term = math.exp(-lam)
    s = term
    for i in range(1, int(k) + 1):
        term *= lam / i
        s += term
    return min(1.0, s)


def pois_sf(k, lam):  # P(X >= k)
    return 1.0 - pois_cdf(k - 1, lam)


def _betacf(a, b, x):
    FPMIN = 1e-300
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > FPMIN else FPMIN)
    h = d
    for m in range(1, 400):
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
        if abs(de - 1) < 3e-14:
            break
    return h


def beta_cdf(x, a, b):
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
    for _ in range(100):
        mid = (lo + hi) / 2
        if beta_cdf(mid, a, b) < q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def jeffreys(k, n, conf=0.90):
    a, b = k + 0.5, n - k + 0.5
    return beta_ppf((1 - conf) / 2, a, b), beta_ppf((1 + conf) / 2, a, b)


def tri_ppf(u, lo, mode, hi):
    if hi <= lo:
        return mode
    mode = min(max(mode, lo), hi)
    c = (mode - lo) / (hi - lo)
    if u < c:
        return lo + math.sqrt(u * (hi - lo) * (mode - lo))
    return hi - math.sqrt((1 - u) * (hi - lo) * (hi - mode))


def tri_good(u_good, pess, base, opt):
    """u_good → значение; u_good = 1 — «хороший» край (opt)."""
    lo, hi = min(pess, opt), max(pess, opt)
    u = u_good if opt >= pess else 1 - u_good
    return tri_ppf(u, lo, base, hi)


# ---------------------------------------------------------------------------
# Тест на 50 000 ₽ при произвольных параметрах
# ---------------------------------------------------------------------------
def test_eval(p=None, camp=None, conv_k=1.0, pm=1.0):
    p = p or BASE_P
    camp = camp or BASE_CAMP
    t = dict(clicks=0.0, leads=0.0, paid=0.0, rev=0.0, labor=0.0, pre=0.0, v=0.0, e=0.0)
    per = {}
    for n in CAMPAIGNS:
        cpc, crl, crp = camp[n]
        clicks = CAMPAIGNS[n][0] / (cpc * VAT)
        leads = clicks * crl
        paid = leads * crp * conv_k
        o = F.order(F.mix_of(n, p), p, pm)
        per[n] = dict(clicks=clicks, leads=leads, paid=paid, check=o["rev"])
        t["clicks"] += clicks
        t["leads"] += leads
        t["paid"] += paid
        t["rev"] += paid * o["rev"]
        t["labor"] += paid * o["labor"]
        t["pre"] += paid * o["prepaid"]
        t["v"] += paid * o["vhod"]
        t["e"] += paid * o["ekstr"]
    paid = max(t["paid"], 1e-9)
    chk = t["rev"] / paid
    fc = t["leads"] * F.FC_SHARE_PAID * p["fc_min"] / 60 * p["web_h"] / paid
    obl = t["pre"] / paid * 12 * p["z_manual"]
    mar1 = chk * (1 - p["acq"] - F.USN) - t["labor"] / paid - p["other"] - fc - obl
    ab_b = ab_p = 0.0
    for n, cap in (("A", F.CAP_A), ("B", F.CAP_B)):
        cpc, crl, crp = camp[n]
        ab_b += cap * cpc * VAT
        ab_p += cap * crl * crp * conv_k
    return dict(t, check=chk, cac=BUDGET / paid, mar1=mar1, fc=fc, obl=obl, share_pre=t["pre"] / paid,
                share_v=t["v"] / paid, share_e=t["e"] / paid, cac_ab=ab_b / max(ab_p, 1e-9), ab_paid=ab_p, per=per)


# ---------------------------------------------------------------------------
# Варианты P&L (все — через r01_finance.simulate)
# ---------------------------------------------------------------------------
def founder(p, quarterly=False):
    q = dict(p, lawyer_h=0, web_h=0)
    if quarterly:
        q["z_manual"] = p["z_manual"] * Z_QUARTER / 370
    return q


def variants(p, camp, elast=0.85):
    return {
        "H-lean": F.simulate("base", "lean", "AB", 24, p=p, camp=camp),
        "H-full": F.simulate("base", "full", "AB", 24, p=p, camp=camp),
        "F1": F.simulate("base", "lean", "AB", 24, p=founder(p), camp=camp),
        "F2": F.simulate("base", "lean", "AB", 24, p=founder(p, True), camp=camp, pm=1.3, conv_k=elast),
        "H13": F.simulate("base", "lean", "AB", 24, p=dict(p, z_manual=p["z_manual"] * Z_QUARTER / 370), camp=camp,
                          pm=1.3, conv_k=elast),
    }


VLABEL = {
    "H-lean": "наёмное исполнение · lean · A+B + SEO",
    "H-full": "наёмное исполнение · full · A+B + SEO",
    "F1": "основатель-исполнитель · lean · цены ×1,0",
    "F2": "основатель-исполнитель · lean · цены ×1,3 + квартальный рескан (эластичность конверсии)",
    "H13": "наёмное исполнение · lean · цены ×1,3 + квартальный рескан (эластичность конверсии)",
}


# ---------------------------------------------------------------------------
# A. Аудит
# ---------------------------------------------------------------------------
GROUPS = {
    "A": ["политика обработки персональных данных для сайта", "согласие на обработку персональных данных для сайта",
          "cookie баннер", "согласие на использование файлов cookie", "согласие на обработку cookie",
          "документы по персональным данным для сайта", "штраф за отсутствие политики персональных данных",
          "tilda политика конфиденциальности", "конструктор политики конфиденциальности tilda", "плагин cookie wordpress"],
    "B": ["аудит сайта 152 фз", "приведение сайта в соответствие 152 фз", "документы 152 фз для организации"],
    "C": ["уведомление роскомнадзора об обработке персональных данных",
          "подать уведомление роскомнадзора об обработке персональных данных"],
    "R03 (вне теста)": ["оценка вреда субъектам персональных данных", "акт оценки вреда субъектам персональных данных"],
}


def forecast_rows():
    seen, rows = set(), []
    with FORECAST.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["id"] not in ("R01", "M01f"):
                continue
            key = (r["id"], r["phrase"])
            if key in seen:          # дубль «cookie баннер» в forecast.csv
                continue
            seen.add(key)
            rows.append(r)
    return rows


def sec_audit():
    print("## A. Аудит допущений\n")
    # A1 — воронка
    t = test_eval()
    print("### A1. Воронка теста по кампаниям (база 04-marketing §4.2, чеки — по миксу 06-finance §2.2)\n")
    print("| Кампания | Клики | Лиды | Оплаты | Клик → оплата | Чек, ₽ | Доля оплат |")
    print("|---|---|---|---|---|---|---|")
    for n, r in t["per"].items():
        print(f"| {n} | {r['clicks']:.0f} | {r['leads']:.1f} | {r['paid']:.2f} | {r['paid']/r['clicks']:.2%} | {fmt(r['check'])} | {r['paid']/t['paid']:.0%} |")
    print(f"| Итого | {t['clicks']:.0f} | {t['leads']:.1f} | {t['paid']:.2f} | {t['paid']/t['clicks']:.2%} | {fmt(t['check'])} | 100 % |")
    print(f"\nCAC теста {fmt(t['cac'])} ₽; маржа 1-й покупки {fmt(t['mar1'])} ₽ ({t['mar1']/t['check']:.2f}); "
          f"микс вход/пакет/экстренно {t['share_v']:.1%}/{1-t['share_v']-t['share_e']:.1%}/{t['share_e']:.1%}; "
          f"доля заказов с годом «Защиты» {t['share_pre']:.1%} (обязательство {fmt(t['obl'])} ₽ = {t['share_pre']:.3f} × 12 × 370); "
          f"CAC A+B {fmt(t['cac_ab'])} ₽ при {t['ab_paid']:.2f} опл./мес.")

    # A2 — прогноз Директа
    print("\n### A2. CPC и ёмкость против прогноза Директа (forecast.csv, объём 85 %, дубль «cookie баннер» снят)\n")
    rows = forecast_rows()
    print("| Группа | Фраз | Клики/мес | CPC без НДС, взвеш. | Бюджет, ₽/мес с НДС | Допущение 04 (CPC / клики/мес) |")
    print("|---|---|---|---|---|---|")
    assume = {"A": "32 / 220–260", "B": "80 / 55–60", "C": "40 / 700–750", "R03 (вне теста)": "—"}
    cap = {}
    for g, phrases in GROUPS.items():
        rs = [r for r in rows if r["phrase"] in phrases]
        cl = sum(float(r["clicks_85"]) for r in rs)
        bud = sum(float(r["budget_85"]) for r in rs)
        cap[g] = (cl, bud / cl if cl else 0, bud * VAT)
        print(f"| {g} | {len(rs)} | {cl:.0f} | {bud/cl:.1f} | {fmt(bud*VAT)} | {assume[g]} |")
    tot_b = sum(float(r["budget_85"]) for r in rows) * VAT
    print(f"| Всего R01+M01f | {len(rows)} | {sum(float(r['clicks_85']) for r in rows):.0f} | — | {fmt(tot_b)} | — |")
    a_cl, a_cpc, a_b = cap["A"]
    b_cl, b_cpc, b_b = cap["B"]
    print(f"\nПодтверждённая прогнозом ёмкость A+B: {a_cl + b_cl:.0f} кликов, {fmt(a_b + b_b)} ₽/мес с НДС. "
          f"Модель финансиста для A+B: {F.CAP_A + F.CAP_B} кликов, "
          f"{fmt(F.CAP_A * 32 * VAT + F.CAP_B * 80 * VAT)} ₽/мес. Доля кликов A+B без прогноза: "
          f"{1 - (a_cl + b_cl) / (F.CAP_A + F.CAP_B):.0%}. Доля C в ёмкости всего кластера: {cap['C'][2] / tot_b:.0%}.")

    print("\nЧувствительность к CPC фраз без прогноза (R01x и триггер в B):\n")
    print("| Вариант | Оплат в тесте | CAC теста | CAC A+B | Бюджет A+B, ₽/мес |")
    print("|---|---|---|---|---|")
    fa = a_cl / F.CAP_A  # доля кликов A с прогнозом
    for lab, ka, kb in (("база 04 (A 32, B 80)", None, None),
                        ("A: прогнозные фразы по факту, R01x-фразы +30 %", 1.3, None),
                        ("A: R01x-фразы +60 %", 1.6, None),
                        ("B: триггер 100 ₽ вместо 60", None, 100),
                        ("A R01x +30 % и B триггер 100 ₽", 1.3, 100)):
        camp = dict(BASE_CAMP)
        if ka:
            # прогнозные клики A — по факту прогноза, остальные — по 32–45 ₽ × ka (средняя оценка 04 — 36 ₽)
            cpc_a = fa * a_cpc + (1 - fa) * 36 * ka
            camp["A"] = (cpc_a,) + camp["A"][1:]
        if kb:
            # B: 30 кликов коммерции с прогнозом, ≈ 25 кликов триггера по kb (04 §3.1)
            cpc_b = (b_cl * b_cpc + 25 * kb) / (b_cl + 25)
            camp["B"] = (cpc_b,) + camp["B"][1:]
        r = test_eval(camp=camp)
        print(f"| {lab} (CPC A {camp['A'][0]:.1f}, B {camp['B'][0]:.1f}) | {r['paid']:.2f} | {fmt(r['cac'])} | {fmt(r['cac_ab'])} | "
              f"{fmt(F.CAP_A * camp['A'][0] * VAT + F.CAP_B * camp['B'][0] * VAT)} |")

    # A3 — чек и доля «Экстренно»
    print("\n### A3. Чек, доля «Экстренно» и C3 (база воронки: 7,70 оплаты, CAC 6 496 ₽)\n")
    print("| Вариант | Микс вход/пакет/экстр. | Чек, ₽ | Мин. оплат для C3 | C3 в базе | Маржа 1-й покупки, ₽ (ручн. «Защита») | то же, если «Защита» в «Экстренно» — 3 мес. |")
    print("|---|---|---|---|---|---|---|")

    def with_mix(fn):
        p = dict(BASE_P)
        for k in ("mix_A", "mix_B", "mix_C", "mix_DE"):
            p[k] = fn(k, p[k])
        return p

    def half_e(k, m):
        return (m[0], m[1] / 2)

    def zero_e_nonB(k, m):
        return m if k == "mix_B" else (m[0], 0.0)

    def mk_mix(k, m):
        return {"mix_A": (0.10, 0.10), "mix_B": (0.0, 0.50), "mix_C": (0.70, 0.05), "mix_DE": (0.30, 0.10)}[k]

    var = [("финансист (база YAML)", dict(BASE_P)),
           ("без бандла «+ Защита на год»", dict(BASE_P, bundle=0.0)),
           ("маркетолог: B 50 % «Экстренно», без бандла", dict(with_mix(mk_mix), bundle=0.0)),
           ("«Экстренно» ×0,5 во всех кампаниях", with_mix(half_e)),
           ("«Экстренно» только в B", with_mix(zero_e_nonB)),
           ("«Экстренно» только в B, без бандла", dict(with_mix(zero_e_nonB), bundle=0.0))]
    for lab, p in var:
        r = test_eval(p=p)
        # «Защита» в «Экстренно» на 3 мес. вместо 12: обязательство экстренных заказов ×0,25
        obl3 = (r["share_pre"] - r["share_e"] * 0.75) * 12 * p["z_manual"]
        m3 = r["mar1"] + r["obl"] - obl3
        need = BUDGET / r["check"]
        print(f"| {lab} | {r['share_v']:.0%}/{1-r['share_v']-r['share_e']:.0%}/{r['share_e']:.0%} | {fmt(r['check'])} | {need:.2f} | "
              f"{'да' if r['paid'] >= need else 'нет'} | {fmt(r['mar1'])} | {fmt(m3)} |")
    for chk in (6000, 5886):
        print(f"| фиксированный чек {fmt(chk)} ₽ ({'маркетолог' if chk == 6000 else 'продакт 40/45/15'}) | — | {fmt(chk)} | {BUDGET/chk:.2f} | "
              f"{'да' if test_eval()['paid'] >= BUDGET/chk else 'нет'} | — | — |")
    # предельный эффект доли «Экстренно»: +5 п. п. из пакета в экстренно во всех кампаниях
    p5 = with_mix(lambda k, m: (m[0], min(1 - m[0], m[1] + 0.05)))
    r0, r5 = test_eval(), test_eval(p=p5)
    print(f"\n+5 п. п. «Экстренно» (из пакета) во всех кампаниях: чек {fmt(r5['check'] - r0['check'], 0)} ₽, "
          f"маржа 1-й покупки {fmt(r5['mar1'] - r0['mar1'], 0)} ₽ на оплату.")

    # A4 — SEO
    print("\n### A4. Согласованность SEO-прогноза (04-marketing §2.3 → 06-finance)\n")
    lo = 13_000 * 0.08 * 0.05
    hi = 15_000 * 0.15 * 0.15
    print(f"Логика 04 буквально: 13–15 тыс. показов × доля показов 8–15 % × CTR 5–15 % = {lo:.0f}–{hi:.0f} визитов/мес "
          f"против заявленных 1 500–3 000. Модель финансиста на 12-й мес.: "
          f"{min(BASE_P['seo_cap'], BASE_P['seo_m1'] * BASE_P['seo_g'] ** 8):.0f} контактов ≈ 1,8–2,7 тыс. визитов при 4–6 %.\n")
    print("| Вариант SEO | H-lean кэш 12 / 24 | F1 кэш 12 / 24 (окуп.) | F2 кэш 12 / 24 (окуп.) |")
    print("|---|---|---|---|")
    for lab, ov in (("база (25 → 150 контактов, 4 %)", {}),
                    ("SEO-контакт → оплата 2,5 %", {"seo_cr": 0.025}),
                    ("трафик ×0,3 (старт 8, плато 45)", {"seo_m1": 7.5, "seo_cap": 45}),
                    ("трафик ×0,3 и конверсия 2,5 %", {"seo_m1": 7.5, "seo_cap": 45, "seo_cr": 0.025}),
                    ("без SEO", {"seo_m1": 0.0})):
        p = dict(BASE_P, **ov)
        v = variants(p, BASE_CAMP)
        cells = []
        for key in ("H-lean", "F1", "F2"):
            r = v[key]
            s = f"{fmt(r['cum'][11] / 1000)} / {fmt(r['cum'][23] / 1000)} тыс."
            if key != "H-lean":
                s += f" ({fmt(r['pb'])})"
            cells.append(s)
        print(f"| {lab} | " + " | ".join(cells) + " |")


# ---------------------------------------------------------------------------
# B. Монте-Карло с копулой
# ---------------------------------------------------------------------------
MARKET = {"mix_A", "mix_B", "mix_C", "mix_DE", "mix_SEO", "bundle", "m_attach", "churn", "renew_b", "renew_e",
          "izm_y", "site2_y", "seo_m1", "seo_g", "seo_cr", "seo_cap"}
# остальное из P (ставки, эквайринг, возвраты, прочее, себестоимость «Защиты», разбор) — фактор «исполнение»


def draw(rng, rho):
    zm, zo = rng.gauss(0, 1), rng.gauss(0, 1)
    sr, se = math.sqrt(rho), math.sqrt(1 - rho)
    us = {}

    def u(factor):
        return NORM.cdf(sr * factor + se * rng.gauss(0, 1))

    p = {}
    for k, (pe, ba, op) in F.P.items():
        fac = zm if k in MARKET else zo
        if isinstance(ba, tuple):
            uu = u(fac)
            p[k] = tuple(tri_good(uu, pe[i], ba[i], op[i]) for i in range(2))
            us[k] = uu
        else:
            uu = u(fac)
            p[k] = tri_good(uu, pe, ba, op)
            us[k] = uu
    ul = u(zo)
    lk = tri_good(ul, *LABOR_K)
    us["labor_k"] = ul
    p["lawyer_h"] *= lk
    p["web_h"] *= lk
    camp = {}
    for n, (_b, _c, sc) in CAMPAIGNS.items():
        vals = []
        for i, nm in enumerate(("cpc", "crl", "crp")):
            uu = u(zm)
            us[f"{n}.{nm}"] = uu
            vals.append(tri_good(uu, sc["pess"][i], sc["base"][i], sc["opt"][i]))
        camp[n] = tuple(vals)
    ue_ = rng.random()
    us["elast"] = ue_
    el = tri_good(ue_, *ELAST)
    return p, camp, el, us


def run_mc(n, seed, rho, seo_k=1.0):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        p, camp, el, us = draw(rng, rho)
        p["seo_m1"] *= seo_k
        p["seo_cap"] *= seo_k
        t = test_eval(p, camp)
        v = variants(p, camp, el)
        out.append(dict(us=us, el=el, paid=t["paid"], cac=t["cac"], check=t["check"], mar1=t["mar1"], cac_ab=t["cac_ab"],
                        v={k: (r["cum"][11], r["cum"][23], r["pb"]) for k, r in v.items()}))
    return out


def sec_mc(n, seed):
    print(f"\n## B. Монте-Карло: коррелированные параметры (n = {n}, seed {seed})\n")
    print("Копула: фактор «рынок» (CPC, CR, миксы, бандл, подписка, SEO) и фактор «исполнение» (ставки, время на заказ, "
          "себестоимость «Защиты», разбор, эквайринг, возвраты), корреляция ρ внутри фактора. "
          "Время на заказ ×(0,8–1,0–1,4) добавлено к модели финансиста [оценка].\n")
    res = {}
    for rho in (0.0, 0.5, 0.8):
        res[rho] = run_mc(n, seed, rho)
    print("| ρ | Оплат в тесте P10 / P50 / P90 | CAC теста P10 / P50 / P90 | CAC A+B P50 | P(чек > CAC) | P(маржа 1-й > CAC) | P(≤ 7 опл.) | P(≥ 12) | P(≥ 16) |")
    print("|---|---|---|---|---|---|---|---|---|")
    for rho, rs in res.items():
        pd_ = [r["paid"] for r in rs]
        cac = [r["cac"] for r in rs]
        print(f"| {rho} | {pct(pd_,.1):.1f} / {pct(pd_,.5):.1f} / {pct(pd_,.9):.1f} | {fmt(pct(cac,.1))} / {fmt(pct(cac,.5))} / {fmt(pct(cac,.9))} | "
              f"{fmt(pct([r['cac_ab'] for r in rs], .5))} | {sum(r['check'] > r['cac'] for r in rs)/n:.0%} | "
              f"{sum(r['mar1'] > r['cac'] for r in rs)/n:.1%} | {sum(r['paid'] < 7.5 for r in rs)/n:.0%} | "
              f"{sum(r['paid'] >= 11.5 for r in rs)/n:.0%} | {sum(r['paid'] >= 15.5 for r in rs)/n:.0%} |")
    print("\n(«≤ 7» = ожидаемое число оплат λ < 7,5; наблюдаемое X ещё и пуассоновски шумит — см. D.)\n")
    print("| Вариант | ρ | Кэш мес. 12 P10 / P50 / P90, тыс. | Кэш мес. 24 P10 / P50 / P90, тыс. | P(окуп. ≤ 3) | ≤ 6 | ≤ 12 | ≤ 18 | ≤ 24 |")
    print("|---|---|---|---|---|---|---|---|---|")
    for key in ("H-lean", "H-full", "H13", "F1", "F2"):
        for rho, rs in res.items():
            c12 = [r["v"][key][0] / 1000 for r in rs]
            c24 = [r["v"][key][1] / 1000 for r in rs]
            pbs = [r["v"][key][2] for r in rs]
            pp = [sum(1 for b in pbs if b and b <= m) / n for m in (3, 6, 12, 18, 24)]
            print(f"| {VLABEL[key]} | {rho} | {fmt(pct(c12,.1))} / {fmt(pct(c12,.5))} / {fmt(pct(c12,.9))} | "
                  f"{fmt(pct(c24,.1))} / {fmt(pct(c24,.5))} / {fmt(pct(c24,.9))} | " + " | ".join(f"{x:.1%}" for x in pp) + " |")
    # априорная (предсказательная) вероятность зон теста: X ~ Пуассон(λ), λ из MC
    print("\nАприорная вероятность исхода теста (смесь Пуассона по λ из MC):\n")
    print("| ρ | Цена ×1,0: KILL ≤ 7 / PIVOT 8–12 / GO ≥ 13 | Цена ×1,3 (λ × эластичность): KILL ≤ 5 / PIVOT 6–9 / GO ≥ 10 | P(λ ≥ 14 при ×1,3) — наёмная окуп. ≤ 24 |")
    print("|---|---|---|---|")
    for rho, rs in res.items():
        z1 = [0.0, 0.0, 0.0]
        z3 = [0.0, 0.0, 0.0]
        for r in rs:
            l1 = r["paid"]
            l3 = r["paid"] * r["el"]
            k1, g1 = pois_cdf(7, l1), pois_sf(13, l1)
            k3, g3 = pois_cdf(5, l3), pois_sf(10, l3)
            z1 = [z1[0] + k1, z1[1] + 1 - k1 - g1, z1[2] + g1]
            z3 = [z3[0] + k3, z3[1] + 1 - k3 - g3, z3[2] + g3]
        print(f"| {rho} | " + " / ".join(f"{x/n:.0%}" for x in z1) + " | " + " / ".join(f"{x/n:.0%}" for x in z3) +
              f" | {sum(r['paid'] * r['el'] >= 14 for r in rs)/n:.1%} |")
    # стресс SEO: трафик ×0,3 (A4) — для вариантов, где SEO несёт окупаемость
    rs = run_mc(n, seed, 0.5, seo_k=0.3)
    print("\nСтресс SEO (ρ = 0,5; SEO-контакты и плато ×0,3, см. A4):\n")
    print("| Вариант | Кэш мес. 24 P10 / P50 / P90, тыс. | P(окуп. ≤ 12) | ≤ 18 | ≤ 24 |")
    print("|---|---|---|---|---|")
    for key in ("H13", "F1", "F2"):
        c24 = [r["v"][key][1] / 1000 for r in rs]
        pbs = [r["v"][key][2] for r in rs]
        pp = [sum(1 for b in pbs if b and b <= m) / n for m in (12, 18, 24)]
        print(f"| {VLABEL[key]} | {fmt(pct(c24,.1))} / {fmt(pct(c24,.5))} / {fmt(pct(c24,.9))} | " + " | ".join(f"{x:.1%}" for x in pp) + " |")
    return res


# ---------------------------------------------------------------------------
# C. Чувствительность
# ---------------------------------------------------------------------------
TGROUPS = [
    ("CPC (все кампании)", [("camp", 0)]),
    ("CR клик → лид", [("camp", 1)]),
    ("CR лид → оплата", [("camp", 2)]),
    ("Время и ставки исполнения", ["lawyer_h", "web_h", "labor_k"]),
    ("Микс: доля входа / «Экстренно»", ["mix_A", "mix_B", "mix_C", "mix_DE", "mix_SEO"]),
    ("Attach бандла", ["bundle"]),
    ("Себестоимость «Защиты»", ["z_manual"]),
    ("Бесплатный разбор, мин", ["fc_min"]),
    ("SEO (старт, рост, конверсия, плато)", ["seo_m1", "seo_g", "seo_cr", "seo_cap"]),
    ("Подписка (attach, отток, продления) и допы", ["m_attach", "churn", "renew_b", "renew_e", "izm_y", "site2_y"]),
    ("Эквайринг, возвраты, прочее", ["acq", "returns", "other"]),
    ("Эластичность при ценах ×1,3", ["elast"]),
]


def set_group(items, side):
    """side: 0 — pess, 2 — opt."""
    p = dict(BASE_P)
    camp = dict(BASE_CAMP)
    lk, el = 1.0, ELAST[1]
    key = "pess" if side == 0 else "opt"
    for it in items:
        if isinstance(it, tuple):
            i = it[1]
            for n in camp:
                v = list(camp[n])
                v[i] = CAMPAIGNS[n][2][key][i]
                camp[n] = tuple(v)
        elif it == "labor_k":
            lk = LABOR_K[side]
        elif it == "elast":
            el = ELAST[side]
        else:
            p[it] = F.P[it][side]
    p["lawyer_h"] *= lk
    p["web_h"] *= lk
    return p, camp, el


def sec_tornado(res):
    print("\n## C. Чувствительность\n")
    b = variants(BASE_P, BASE_CAMP)
    bt = test_eval()
    print(f"База: оплат в тесте {bt['paid']:.2f}; H-lean кэш 24 = {fmt(b['H-lean']['cum'][23])}; "
          f"F1 кэш 12 = {fmt(b['F1']['cum'][11])} (окуп. {fmt(b['F1']['pb'])}); F2 кэш 12 = {fmt(b['F2']['cum'][11])} (окуп. {fmt(b['F2']['pb'])})\n")
    print("| Группа (pess → opt) | Оплат в тесте | H-lean: Δ кэша 24, тыс. | F1: Δ кэша 12, тыс. | F2: Δ кэша 12, тыс. | Размах H-lean | Размах F2 |")
    print("|---|---|---|---|---|---|---|")
    rows = []
    for lab, items in TGROUPS:
        r = []
        for side in (0, 2):
            p, camp, el = set_group(items, side)
            v = variants(p, camp, el)
            t = test_eval(p, camp)
            r.append((t["paid"], v["H-lean"]["cum"][23] - b["H-lean"]["cum"][23],
                      v["F1"]["cum"][11] - b["F1"]["cum"][11], v["F2"]["cum"][11] - b["F2"]["cum"][11]))
        rows.append((abs(r[1][1] - r[0][1]), lab, r))
    for sp, lab, r in sorted(rows, reverse=True):
        print(f"| {lab} | {r[0][0]:.1f} → {r[1][0]:.1f} | {fmt(r[0][1]/1000)} → {fmt(r[1][1]/1000)} | {fmt(r[0][2]/1000)} → {fmt(r[1][2]/1000)} | "
              f"{fmt(r[0][3]/1000)} → {fmt(r[1][3]/1000)} | {fmt(sp/1000)} | {fmt(abs(r[1][3]-r[0][3])/1000)} |")

    # ранговая доля дисперсии по MC ρ = 0
    rs = res[0.0]
    n = len(rs)

    def ranks(xs):
        order = sorted(range(len(xs)), key=lambda i: xs[i])
        rk = [0.0] * len(xs)
        for r_, i in enumerate(order):
            rk[i] = r_
        return rk

    def spearman(a, b_):
        ra, rb = ranks(a), ranks(b_)
        ma, mb = sum(ra) / n, sum(rb) / n
        cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
        va = sum((x - ma) ** 2 for x in ra)
        vb = sum((y - mb) ** 2 for y in rb)
        return cov / math.sqrt(va * vb)

    outs = {"оплаты в тесте": [r["paid"] for r in rs], "H-lean кэш 24": [r["v"]["H-lean"][1] for r in rs],
            "F2 кэш 12": [r["v"]["F2"][0] for r in rs]}
    keys = list(rs[0]["us"].keys())
    gmap = {}
    for lab, items in TGROUPS:
        for it in items:
            if isinstance(it, tuple):
                nm = ("cpc", "crl", "crp")[it[1]]
                for c in CAMPAIGNS:
                    gmap[f"{c}.{nm}"] = lab
            else:
                gmap[it] = lab
    print("\nРанговая доля дисперсии (Σ Спирмен² по параметрам группы, нормировано; MC ρ = 0):\n")
    print("| Группа | " + " | ".join(outs) + " |")
    print("|---|" + "---|" * len(outs))
    shares = {}
    for on, ys in outs.items():
        acc = {}
        for k in keys:
            s = spearman([r["us"][k] for r in rs], ys) ** 2
            acc[gmap.get(k, k)] = acc.get(gmap.get(k, k), 0) + s
        tot = sum(acc.values())
        shares[on] = {g: v / tot for g, v in acc.items()}
    for lab, _ in TGROUPS:
        print(f"| {lab} | " + " | ".join(f"{shares[o].get(lab, 0):.0%}" for o in outs) + " |")
    # CR по кампаниям — кто несёт дисперсию оплат
    print("\nДоля дисперсии оплат в тесте по кампаниям (CR1 + CR2 + CPC кампании):\n")
    ys = outs["оплаты в тесте"]
    acc = {}
    for c in CAMPAIGNS:
        acc[c] = sum(spearman([r["us"][f"{c}.{nm}"] for r in rs], ys) ** 2 for nm in ("cpc", "crl", "crp"))
    tot = sum(acc.values())
    print(" · ".join(f"{c}: {v/tot:.0%}" for c, v in acc.items()))


# ---------------------------------------------------------------------------
# D. Дизайн теста
# ---------------------------------------------------------------------------
def lam_needed(pp, pm, cond, cfg="lean"):
    """Минимальное ожидаемое число оплат в тесте (при цене pm), при котором выполняется cond(res)."""
    base_paid = test_eval()["paid"]

    def ok(k):
        return cond(F.simulate("base", cfg, "AB", 24, p=pp, pm=pm, conv_k=k))
    lo, hi = 0.2, 10.0
    if not ok(hi):
        return None
    for _ in range(40):
        mid = (lo + hi) / 2
        if ok(mid):
            hi = mid
        else:
            lo = mid
    return base_paid * hi


def pois_crit(lam, alpha=0.05):
    """Наименьшее c: P(X ≥ c | λ) ≤ α."""
    term = math.exp(-lam)
    cdf, k = term, 0
    while 1 - cdf > alpha:
        k += 1
        term *= lam / k
        cdf += term
    return k + 1


def budget_needed(l0, l1, alpha=0.05, power=0.80):
    """Минимальный бюджет (кратно 5 тыс.), при котором есть c: P(X≥c|λ0·s) ≤ α и P(X≥c|λ1·s) ≥ power."""
    for b in range(10_000, 2_000_001, 5_000):
        s = b / BUDGET
        a0, a1 = l0 * s, l1 * s
        c = pois_crit(a0, alpha)
        if pois_sf(c, a1) >= power:
            return b, c
    return None, None


def sec_test():
    print("\n## D. Дизайн smoke-теста\n")
    t = test_eval()
    t13 = test_eval(pm=1.3)
    n_cl = t["clicks"]
    pf = founder(BASE_P)
    pfq = founder(BASE_P, True)
    pts = []
    for pm, lab in ((1.0, "цены ×1,0 (пакет 6 900)"), (1.3, "цены ×1,3 (пакет 8 900)")):
        chk = t["check"] * pm
        l0 = BUDGET / chk
        row = dict(pm=pm, lab=lab, check=chk, c3=l0,
                   h12=lam_needed(BASE_P, pm, lambda r: r["cum"][11] >= 0),
                   h24=lam_needed(BASE_P, pm, lambda r: r["cum"][23] >= 0),
                   f12=lam_needed(pf if pm == 1.0 else pfq, pm, lambda r: r["cum"][11] >= 0),
                   f18=lam_needed(pf if pm == 1.0 else pfq, pm, lambda r: r["pb"] is not None and r["pb"] <= 18),
                   f24=lam_needed(pf if pm == 1.0 else pfq, pm, lambda r: r["cum"][23] >= 0),
                   fop=lam_needed(pf if pm == 1.0 else pfq, pm, lambda r: r["be"] is not None and r["be"] <= 3))
        pts.append(row)
    print("### D1. Опорные точки: ожидаемое число оплат λ на 50 000 ₽ (lean; после теста только A+B + SEO)\n")
    print("| Точка | " + " | ".join(r["lab"] for r in pts) + " |")
    print("|---|" + "---|" * len(pts))
    for key, lab in (("check", "смешанный чек, ₽"), ("c3", "C3: чек = CAC"),
                     ("h12", "наёмное исполнение: окупаемость ≤ 12 мес."), ("h24", "наёмное: окупаемость ≤ 24 мес."),
                     ("fop", "основатель: опер. плюс с мес. ≤ 3"),
                     ("f12", "основатель: окупаемость ≤ 12 мес."), ("f18", "основатель: окупаемость ≤ 18 мес."),
                     ("f24", "основатель: окупаемость ≤ 24 мес.")):
        cells = []
        for r in pts:
            v = r[key]
            if v is None:
                cells.append("недостижимо")
            elif key == "check":
                cells.append(fmt(v))
            else:
                cells.append(f"{v:.1f} (CAC {fmt(BUDGET/v)}; {v/n_cl:.2%})")
        print(f"| {lab} | " + " | ".join(cells) + " |")
    print(f"\n(при ×1,3 основатель — с квартальным ресканом; клики теста {n_cl:.0f}; база ожидания: ×1,0 — {t['paid']:.1f} опл., "
          f"×1,3 с эластичностью 0,85 — {t13['paid']*0.85:.1f} опл.)")

    # D2 мощность
    print("\n### D2. Что различимо на 50 000 ₽ (Пуассон, односторонний тест)\n")
    print("| Различаем λ0 против λ1 | Критич. c на 50 тыс. (α ≤ 5 %) | α | Мощность при λ1 | Нужный бюджет для α 5 % / мощн. 80 % | c при нём |")
    print("|---|---|---|---|---|---|")
    p1, p13 = pts
    base = t["paid"]
    pairs = [("C3 (7,5) против базы 04 (7,7)", p1["c3"], base),
             ("C3 (7,5) против «основатель окуп. ≤ 12» при ×1,0", p1["c3"], p1["f12"]),
             ("C3 (7,5) против «основатель окуп. ≤ 18» при ×1,0", p1["c3"], p1["f18"]),
             ("C3 при ×1,3 против «основатель ≤ 12» при ×1,3", p13["c3"], p13["f12"]),
             ("C3 при ×1,3 против «основатель ≤ 18» при ×1,3", p13["c3"], p13["f18"]),
             ("C3 (7,5) против продуктового GO (12)", p1["c3"], 12.0),
             ("KILL-гипотеза «≤ 4 оплат» против C3", 4.0, p1["c3"]),
             ("C3 (7,5) против «наёмное окуп. ≤ 24»", p1["c3"], p1["h24"] or 99)]
    for lab, l0, l1 in pairs:
        c = pois_crit(l0)
        b, cb = budget_needed(l0, l1)
        print(f"| {lab}: {l0:.1f} vs {l1:.1f} | {c} | {pois_sf(c, l0):.1%} | {pois_sf(c, l1):.0%} | "
              f"{fmt(b) if b else '> 2 млн'} ₽ | {cb if cb else '—'} |")
    # A/B цены
    for drop in (0.15, 0.30):
        # двусторонний тест разности двух Пуассонов (α 5 %, мощность 80 %): группа с бюджетом s·50 000 ₽,
        # μ_i = λ_i·s; нужно s ≥ (z_α/2 + z_β)² (λ1 + λ2) / (λ1 − λ2)²
        za, zb = NORM.inv_cdf(0.975), NORM.inv_cdf(0.80)
        l1, l2 = base, base * (1 - drop)
        s = (za + zb) ** 2 * (l1 + l2) / (l1 - l2) ** 2
        print(f"| A/B цены 6 900 vs 8 900 при падении конверсии на {drop:.0%} (двусторонний) | — | — | — | "
              f"≈ {fmt(2 * s * BUDGET)} ₽ на обе группы | ≈ {s*l1:.0f} опл. в группе 6 900 |")

    # D3 OC зон
    print("\n### D3. OC-кривые: вероятность попасть в зону при истинном λ\n")
    zones = {"×1,0": (7, 13), "×1,3": (5, 10)}   # KILL ≤ a; PIVOT a+1..b-1; GO ≥ b
    for key, (kill, go) in zones.items():
        r0 = p1 if key == "×1,0" else p13
        print(f"\n**Цены {key}: KILL ≤ {kill}, PIVOT {kill+1}–{go-1}, GO ≥ {go}**\n")
        print("| Истинно λ (CAC) | Что это | KILL | PIVOT | GO |")
        print("|---|---|---|---|---|")
        refs = [(3.0, "пессимизм"), (r0["c3"], "граница C3"), (base * (1.0 if key == "×1,0" else 0.85), "база 04"),
                (r0["f18"], "основатель окуп. ≤ 18"), (r0["f12"], "основатель окуп. ≤ 12"), (15.0, ""), (20.0, ""),
                (r0["h12"] or 99, "наёмное окуп. ≤ 12")]
        for lam, what in sorted(x for x in refs if x[0] is not None):
            if lam > 60:
                continue
            pk = pois_cdf(kill, lam)
            pg = pois_sf(go, lam)
            print(f"| {lam:.1f} ({fmt(BUDGET/lam)}) | {what} | {pk:.0%} | {1-pk-pg:.0%} | {pg:.0%} |")

    # D4 Beta-Binomial
    for pr in (p1, p13):
        print("\n### D4. Апостериор клик → оплата (Jeffreys Beta(0,5; 0,5)), n = %d кликов, %s\n" % (round(n_cl), pr["lab"]))
        q0 = pr["c3"] / n_cl
        q18 = pr["f18"] / n_cl
        q12 = pr["f12"] / n_cl
        qh = (pr["h24"] or 1e9) / n_cl
        print(f"| Оплат | CAC точечно | Клик → оплата, медиана (90 % ДИ) | 90 % ДИ CAC | P(C3 нарушено: p < {q0:.2%}) | P(основатель ≤ 18: p > {q18:.2%}) | P(основатель ≤ 12: p > {q12:.2%}) | P(наёмное ≤ 24: p > {min(qh,1):.2%}) |")
        print("|---|---|---|---|---|---|---|---|")
        for k in (2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 16, 20):
            a, b_ = k + 0.5, n_cl - k + 0.5
            lo, hi = jeffreys(k, n_cl)
            med = beta_ppf(0.5, a, b_)
            print(f"| {k} | {fmt(BUDGET/k)} | {med:.2%} ({lo:.2%}–{hi:.2%}) | {fmt(BUDGET/(hi*n_cl))}–{fmt(BUDGET/(lo*n_cl))} | "
                  f"{beta_cdf(q0, a, b_):.0%} | {1-beta_cdf(q18, a, b_):.0%} | {1-beta_cdf(q12, a, b_):.0%} | {1-beta_cdf(min(qh, 0.999), a, b_):.1%} |")

    # D5 кампания C
    print("\n### D5. Кампания C (уведомление РКН): что скажут ≈ 389 кликов\n")
    nc = t["per"]["C"]["clicks"]
    thr = CAMPAIGNS["C"][2]["base"][0] * VAT / t["per"]["C"]["check"]
    print(f"Порог C3 для C: клик → оплата ≥ {thr:.2%} (CPC с НДС / чек C {fmt(t['per']['C']['check'])}); база 04 — 0,56 %.\n")
    print("| Оплат в C | 90 % ДИ клик → оплата | P(p ≥ порога C3) | P(k | база 0,56 %) | P(k | порог) |")
    print("|---|---|---|---|---|")
    for k in range(0, 8):
        lo, hi = jeffreys(k, nc)
        a, b_ = k + 0.5, nc - k + 0.5
        lb = nc * 0.0056
        lt = nc * thr
        print(f"| {k} | {lo:.2%}–{hi:.2%} | {1-beta_cdf(thr, a, b_):.0%} | {math.exp(-lb)*lb**k/math.factorial(k):.0%} | {math.exp(-lt)*lt**k/math.factorial(k):.0%} |")
    print(f"\nВерхняя 95 % граница при 0 оплат (правило трёх): {3/nc:.2%}. Мощность «≥ 5 оплат» при истинном пороге: "
          f"{pois_sf(5, nc*thr):.0%}; ложная тревога при базе: {pois_sf(5, nc*0.0056):.0%}.")

    # D6 доли
    print("\n### D6. Точность долей на малых n (Jeffreys, 90 % ДИ)\n")
    print("| Метрика | Наблюдение (ожидание базы) | 90 % ДИ |")
    print("|---|---|---|")
    for lab, k, n in (("Attach «Защиты» (бандл + Экстренно + помесячно) из 8 оплат", 2, 8),
                      ("то же из 12 оплат", 3, 12),
                      ("Доля «Экстренно» из 8 оплат", 1, 8),
                      ("Апгрейд вход → пакет: 1 из 3 покупателей входа", 1, 3),
                      ("Доля оплат по счёту: 3 из 8", 3, 8),
                      ("Клик → лид: 64 из 1 095", 64, round(n_cl)),
                      ("Горячие лиды (анкета/заказ/счёт) → оплата: 8 из 26", 8, 26)):
        lo, hi = jeffreys(k, n)
        print(f"| {lab} | {k}/{n} = {k/n:.0%} | {lo:.0%}–{hi:.0%} |")

    # D7 КТ-2
    print("\n### D7. Контрольная точка КТ-2 (конец нед. 4, потрачено 35 100 ₽)\n")
    share_b = 35_100 / BUDGET
    hot_cr, arrived = 0.30, 0.5   # горячий лид → оплата [03-product §6.1]; доля оплат, пришедших к нед. 4 [оценка]
    print(f"Допущения: горячий лид (анкета / заказ / счёт) → оплата {hot_cr:.0%} (03-product §6.1); к нед. 4 пришло {arrived:.0%} оплат [оценка].\n")
    print("| Сценарий | Оплат за тест | Горячих лидов к КТ-2 (ожид.) | Оплат к КТ-2 (ожид.) | P(стоп): 0 оплат и горячих < 6 (04) | P(стоп): горячих < 10 | P(стоп): горячих < 12 |")
    print("|---|---|---|---|---|---|---|")
    for sc_lab, paid in (("пессим.", 1.8), ("граница C3", p1["c3"]), ("база", base), ("основатель окуп. ≤ 12", p1["f12"]), ("опт.", 21.6)):
        hot = paid / hot_cr * share_b
        pay = paid * share_b * arrived
        # P(0 оплат и hot < 6): оплаты — подмножество горячих; приближение независимостью Пуассонов
        p04 = math.exp(-pay) * pois_cdf(5, hot)
        print(f"| {sc_lab} | {paid:.1f} | {hot:.1f} | {pay:.1f} | {p04:.0%} | {pois_cdf(9, hot):.0%} | {pois_cdf(11, hot):.0%} |")


def sec_founder():
    print("\n## E. Труд основателя в вариантах F1/F2 (база)\n")
    print("Часы исполнения = разница кэша при ставках 1 ₽/ч и 0 ₽/ч (заказы + бесплатные разборы); рескан «Защиты» — "
          "по-прежнему деньгами. Маркетинг, продажи, SEO-тексты (lean) — 15–20 ч/нед ≈ 65–87 ч/мес (06-finance §3.3).\n")
    print("| Вариант | Часов исполнения за 24 мес. | в мес. 12 / 24 | Кэш 24, тыс. | Доход на час (исполнение + 65 ч/мес маркетинга), ₽ | то же при SEO ×0,3 |")
    print("|---|---|---|---|---|---|")
    for key, pm, k, quarterly in (("F1", 1.0, 1.0, False), ("F2", 1.3, 0.85, True)):
        cells = []
        for seo_k in (1.0, 0.3):
            p = dict(BASE_P, seo_m1=BASE_P["seo_m1"] * seo_k, seo_cap=BASE_P["seo_cap"] * seo_k)
            p0 = founder(p, quarterly)
            p1 = dict(p0, lawyer_h=1, web_h=1)
            r0 = F.simulate("base", "lean", "AB", 24, p=p0, pm=pm, conv_k=k)
            r1 = F.simulate("base", "lean", "AB", 24, p=p1, pm=pm, conv_k=k)
            hrs = [r0["cum"][i] - r1["cum"][i] for i in range(24)]
            h24 = hrs[23]
            h12m = hrs[11] - hrs[10]
            h24m = hrs[23] - hrs[22]
            wage = r0["cum"][23] / (h24 + 65 * 24)
            cells.append((h24, h12m, h24m, r0["cum"][23], wage))
        a, b = cells
        print(f"| {VLABEL[key]} | {a[0]:.0f} | {a[1]:.0f} / {a[2]:.0f} | {fmt(a[3]/1000)} | {fmt(a[4])} | {fmt(b[4])} (кэш {fmt(b[3]/1000)} тыс.) |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10_000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--only", default="ABCDE")
    a = ap.parse_args()
    print(f"# R01 — 07-quant (скрипт {Path(__file__).name})\n")
    if "A" in a.only:
        sec_audit()
    res = None
    if "B" in a.only or "C" in a.only:
        res = sec_mc(a.n, a.seed)
    if "C" in a.only:
        sec_tornado(res)
    if "D" in a.only:
        sec_test()
    if "E" in a.only:
        sec_founder()


if __name__ == "__main__":
    sys.exit(main())
