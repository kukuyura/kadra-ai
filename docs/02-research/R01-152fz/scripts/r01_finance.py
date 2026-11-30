#!/usr/bin/env python3
"""R01 «152-ФЗ под ключ» — финансовая модель для 06-finance.md (financier, 2026-09-30).

Запуск из любой директории:
    python3 docs/02-research/R01-152fz/scripts/r01_finance.py            # все разделы
    python3 docs/02-research/R01-152fz/scripts/r01_finance.py --mc 5000  # + Монте-Карло

Чем отличается от tools/unit_economics.py (ограничения — docs/TOOLS.md, урок R07 № 6):
  * CAC теста (5 кампаний, 50 000 ₽) и CAC масштаба (только A+B на ёмкости) — раздельно;
  * SEO-контакты конвертируются СО СВОЕЙ конверсией (seo_cr ≈ 4 %, 04-marketing §2.3),
    а не с конверсией горячих лидов Директа; у SEO есть плато (seo_cap);
  * чек и маржа — по миксу тарифов КАЖДОГО канала (A, B, C, D/E, SEO);
  * «Защита» — когорты: годовая предоплата (бандл 9 900 и «Экстренно») с продлением через 12 мес.,
    помесячная подписка с оттоком; себестоимость обслуживания — по активным сайтам в месяце
    (ручной рескан 370 ₽ до автоскана MVP-1, после — 150 ₽);
  * бесплатные разборы сайта (лид-магнит) — затраты на каждый лид;
  * налог ИП на УСН 6 % + доплата до фиксированных взносов ИП (ст. 430 НК), если 6 % меньше взносов.

Деньги: цены клиенту = выручка без НДС (ИП на УСН освобождён от НДС при доходе < 20 млн ₽,
425-ФЗ, 05-legal §10.2); реклама — с НДС 22 % (для УСН это расход без вычета).
Месяц 1 = октябрь 2026 (тест 12.10–22.11.2026).
"""
import argparse
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RDIR = HERE.parent
ROOT = HERE.parents[3]  # scripts → R01-152fz → 02-research → docs → корень репозитория
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools"))

from r01_marketing_scen import CAMPAIGNS, VAT  # noqa: E402  (воронка маркетолога, 04-marketing §4.2)

SC = ("pess", "base", "opt")
MK = {"pess": "pess", "base": "base", "opt": "opt"}  # ключи сценариев в CAMPAIGNS

PRICE = dict(vhod=2490, paket=6900, bundle=3000, ekstr=11900, zm=490, zy=4900, izm=1490, site2=3900)
USN = 0.06

# Параметры: (пессимистичный, базовый, оптимистичный). Источник — в комментарии.
P = {
    # ставки ГПХ, ₽/ч (03-product §3.3: юрист 1 500–2 500, веб-исполнитель 800–1 200) [оценка]
    "lawyer_h": (2500, 2000, 1500),
    "web_h": (1200, 1000, 800),
    # эквайринг, доля выручки: карта ≈ 3,5 %, СБП ≈ 0,7 %, счёт 0 %; счётом платят 30–50 % (03-product §3.2) [оценка]
    "acq": (0.025, 0.020, 0.015),
    "returns": (0.05, 0.03, 0.02),          # возвраты, доля выручки первой покупки [оценка]
    "other": (150, 100, 80),                # ₽ на заказ: ЭДО/УПД, Телемост, звонки [оценка]
    # микс первой покупки (доля «Уведомления», доля «Экстренно»; остальное — «Сайт под ключ»)
    # A, C — 04-marketing §3.3; B — у маркетолога 50/50, режем «Экстренно» до 40 %: «письмо РКН» в поиске 6 показов (R01x)
    "mix_A": ((0.20, 0.05), (0.10, 0.10), (0.10, 0.15)),
    "mix_B": ((0.00, 0.30), (0.00, 0.40), (0.00, 0.50)),
    "mix_C": ((0.80, 0.02), (0.70, 0.05), (0.60, 0.08)),
    "mix_DE": ((0.40, 0.05), (0.30, 0.10), (0.25, 0.15)),   # ретаргет/VK — как средний тест [оценка]
    "mix_SEO": ((0.55, 0.05), (0.45, 0.10), (0.35, 0.15)),  # ≈60 % SEO-контактов — хаб «уведомление» [оценка]
    "bundle": (0.15, 0.25, 0.40),    # attach бандла 9 900 среди покупателей пакета (03-product §5.3: 15/30/40; база срезана)
    "m_attach": (0.05, 0.08, 0.12),  # помесячная «Защита» среди купивших только «Уведомление» (03-product §5.3)
    "churn": (0.12, 0.08, 0.05),     # месячный отток помесячной «Защиты» (03-product §5.3)
    "renew_b": (0.35, 0.45, 0.55),   # продление годовой «Защиты» у бандла (03-product §5.3)
    "renew_e": (0.40, 0.50, 0.60),   # продление у «Экстренно» (03-product §5.3)
    "izm_y": (0.02, 0.03, 0.05),     # «Изменение уведомления» 1 490 ₽, покупок на клиента в год (03-product §5.2 R4)
    "site2_y": (0.02, 0.03, 0.05),   # «Второй сайт» 3 900 ₽, в год (03-product §5.2 R5)
    "z_manual": (450, 370, 300),     # ₽ на сайт-месяц «Защиты» вручную (03-product §3.3: 370)
    "z_auto": (200, 150, 110),       # после автоскана MVP-1 (03-product §3.3: 100–150 + правки) [оценка]
    "fc_min": (20, 15, 10),          # минут веб-исполнителя на бесплатный разбор сайта (03-product §3.3: ≈15)
    # SEO (04-marketing §2.3): контакт = e-mail через сканер / проверку реестра / бланк
    "seo_m1": (15, 25, 35),          # контактов в 1-й SEO-месяц (мес. 4); маркетолог: мес. 3 — 6–24, мес. 6 — 25–90
    "seo_g": (1.12, 1.20, 1.30),     # рост мес/мес (04-marketing §4.5)
    "seo_cr": (0.03, 0.04, 0.05),    # SEO-контакт → оплата (04-marketing §2.3: 3–5 %) — СВОЯ конверсия
    "seo_cap": (90, 150, 250),       # плато контактов/мес: 1,5–3 тыс. визитов × 4–6 % к 9–12 мес. (04-marketing §2.3)
}
FC_SHARE_PAID = 0.5   # доля лидов Директа/VK, которые приходят через бесплатный разбор [оценка: 04-marketing §3.3]
FC_SHARE_SEO = 0.3    # доля SEO-контактов, требующих ручного разбора сайта: ≈60 % идут через инструменты (04-marketing §2.3), из них ≈ половина — проверка реестра по ИНН (≈2 мин) [оценка]
FC_AUTO_MIN = 3       # минут на лид после автоскана (просмотр автоотчёта) [оценка]
CAP_A, CAP_B = 240, 57   # ёмкость кликов/мес после минусовки: A 220–260, B 55–60 (04-marketing §3.1)
C_GROUP = 5000           # ₽/мес на группу C «проверить / изменение» в плане маркетолога (04-marketing §4.5)

# Конфигурации затрат (06-finance §3)
CFG = {
    "lean": dict(capex=120_000, opex=16_000, mvp1=False),
    "full": dict(capex=255_000, opex=43_000, mvp1=False),
    "full+MVP-1": dict(capex=255_000, opex=43_000, mvp1=True),
}
MVP1_CAPEX, MVP1_MONTHS, MVP1_LIVE, MVP1_OPEX = 400_000, (2, 3, 4), 5, 8_000
# фиксированные взносы ИП «за себя»: 2026 — 57 390, 2027 — 61 154 (пп. 1 п. 1.2 ст. 430 НК); 2028 — +6 % [оценка]
IP_FIXED = {2026: 57_390, 2027: 61_154, 2028: 64_800}


def pick(scen):
    i = SC.index(scen)
    return {k: v[i] for k, v in P.items()}


def cal_year(m):  # месяц модели → календарный год (мес. 1 = октябрь 2026)
    return 2026 + (m + 8) // 12


# ---------------------------------------------------------------------------
# Экономика одного первого заказа по миксу
# ---------------------------------------------------------------------------
def order(mix, p, pm=1.0):
    v, e = mix
    k = 1 - v - e
    gross_rev = pm * (v * PRICE["vhod"] + k * PRICE["paket"] + e * PRICE["ekstr"] + k * p["bundle"] * PRICE["bundle"])
    rev = gross_rev * (1 - p["returns"])
    L, W = p["lawyer_h"], p["web_h"]
    labor = v * 0.5 * L + k * (0.7 * L + 1.5 * W) + e * (2 * L + 2 * W)
    return dict(rev=rev, labor=labor, other=p["other"], prepaid=k * p["bundle"] + e, prepaid_b=k * p["bundle"],
                prepaid_e=e, vhod=v, paket=k, ekstr=e)


def funnel_camp(name, scen, budget=None, clicks=None, conv_k=1.0):
    b0, _check, sc = CAMPAIGNS[name]
    cpc, crl, crp = sc[MK[scen]]
    cpc_v = cpc * VAT
    if clicks is None:
        budget = b0 if budget is None else budget
        clicks = budget / cpc_v
    else:
        budget = clicks * cpc_v
    leads = clicks * crl
    paid = leads * crp * conv_k
    return dict(budget=budget, clicks=clicks, leads=leads, paid=paid)


def mix_of(name, p):
    return {"A": p["mix_A"], "B": p["mix_B"], "C": p["mix_C"], "D": p["mix_DE"], "E": p["mix_DE"]}[name]


# ---------------------------------------------------------------------------
# Помесячная модель
# ---------------------------------------------------------------------------
def simulate(scen="base", cfg="full", after="AB", months=24, conv_k=1.0, pm=1.0, p=None, camp=None,
             ip_new=True, seo_on=True):
    """after: 'AB' — только A+B на ёмкости; 'ABC' — A+B + группа C 5 000 ₽ (план маркетолога); 'none' — стоп платного."""
    p = p or pick(scen)
    c = CFG[cfg]
    camp = camp or {n: CAMPAIGNS[n][2][MK[scen]] for n in CAMPAIGNS}  # (cpc, crl, crp) по кампаниям

    def f(name, budget=None, clicks=None):
        cpc, crl, crp = camp[name]
        cpc_v = cpc * VAT
        if clicks is None:
            clicks = budget / cpc_v
        else:
            budget = clicks * cpc_v
        leads = clicks * crl
        return budget, leads, leads * crp * conv_k

    n = months + 24
    prepaid_b_new = [0.0] * (n + 1)   # новые годовые (бандл) в месяце
    prepaid_e_new = [0.0] * (n + 1)
    renew_new = [0.0] * (n + 1)       # продления годовой в месяце
    monthly_new = [0.0] * (n + 1)
    cust_new = [0.0] * (n + 1)
    cash = -c["capex"]
    rows, cum = [], []
    rev_year, months_year = {}, {}
    be = pb = None
    for m in range(1, months + 1):
        auto = c["mvp1"] and m >= MVP1_LIVE
        # --- привлечение
        chans = []  # (mix, paid, leads, budget, fc_share)
        ads = 0.0
        if m == 1:
            for name in CAMPAIGNS:
                b, ld, pd = f(name, budget=CAMPAIGNS[name][0])
                chans.append((mix_of(name, p), pd, ld, FC_SHARE_PAID, name))
                ads += b
        elif after in ("AB", "ABC"):
            for name, cap in (("A", CAP_A), ("B", CAP_B)):
                b, ld, pd = f(name, clicks=cap)
                chans.append((mix_of(name, p), pd, ld, FC_SHARE_PAID, name))
                ads += b
            if after == "ABC":
                b, ld, pd = f("C", budget=C_GROUP)
                chans.append((p["mix_C"], pd, ld, FC_SHARE_PAID, "C"))
                ads += b
        if seo_on and m >= 4:
            contacts = min(p["seo_cap"], p["seo_m1"] * p["seo_g"] ** (m - 4))
            chans.append((p["mix_SEO"], contacts * p["seo_cr"], contacts, FC_SHARE_SEO, "SEO"))
        # --- первые заказы
        rev_first = labor = other = fc_cost = 0.0
        new_total = new_paid = new_seo = 0.0
        fc_rate = (FC_AUTO_MIN if auto else p["fc_min"]) / 60 * p["web_h"]
        for mix, paid, leads, fcs, name in chans:
            o = order(mix, p, pm)
            rev_first += paid * o["rev"]
            labor += paid * o["labor"]
            other += paid * o["other"]
            fc_cost += leads * fcs * fc_rate
            prepaid_b_new[m] += paid * o["prepaid_b"]
            prepaid_e_new[m] += paid * o["prepaid_e"]
            monthly_new[m] += paid * o["vhod"] * p["m_attach"]
            cust_new[m] += paid
            new_total += paid
            if name == "SEO":
                new_seo += paid
            else:
                new_paid += paid
        # --- «Защита»: продления годовой через 12 мес.
        if m > 12:
            renew_new[m] = prepaid_b_new[m - 12] * p["renew_b"] + prepaid_e_new[m - 12] * p["renew_e"]
        rev_renew = renew_new[m] * PRICE["zy"]
        # активные сайты под годовой защитой (первый год + продлённые)
        prepaid_active = sum(prepaid_b_new[j] + prepaid_e_new[j] + renew_new[j] for j in range(max(1, m - 11), m + 1))
        monthly_active = sum(monthly_new[j] * (1 - p["churn"]) ** (m - j) for j in range(1, m + 1))
        rev_monthly = monthly_active * PRICE["zm"]
        z_cost = (prepaid_active + monthly_active) * (p["z_auto"] if auto else p["z_manual"])
        # --- разовые допы (с 3-го мес. после покупки)
        base_cust = sum(cust_new[j] for j in range(1, m - 1))
        rev_extra = base_cust * (p["izm_y"] * PRICE["izm"] + p["site2_y"] * PRICE["site2"]) / 12
        labor_extra = base_cust * (p["izm_y"] * 0.4 * p["lawyer_h"] + p["site2_y"] * (0.3 * p["lawyer_h"] + 1.0 * p["web_h"])) / 12
        rev = rev_first + rev_renew + rev_monthly + rev_extra
        acq = rev * p["acq"]
        usn = rev * USN
        cogs = labor + labor_extra + other + fc_cost + z_cost + acq
        gross = rev - cogs - usn
        opex = c["opex"] + (MVP1_OPEX if auto else 0)
        capex_m = MVP1_CAPEX / len(MVP1_MONTHS) if (c["mvp1"] and m in MVP1_MONTHS) else 0
        # доплата взносов ИП сверх УСН 6 % — в последний месяц календарного года (или горизонта)
        y = cal_year(m)
        rev_year[y] = rev_year.get(y, 0) + rev
        months_year[y] = months_year.get(y, 0) + 1
        topup = 0.0
        if ip_new and (m == months or cal_year(m + 1) != y):
            contrib = IP_FIXED[y] * months_year[y] / 12 + 0.01 * max(0, rev_year[y] - 300_000)
            topup = max(0.0, contrib - USN * rev_year[y])
        op = gross - ads - opex - topup
        cash += op - capex_m
        cum.append(cash)
        if be is None and op > 0:
            be = m
        if pb is None and cash >= 0:
            pb = m
        rows.append(dict(m=m, new=new_total, new_paid=new_paid, new_seo=new_seo, rev=rev, rev_first=rev_first,
                         rev_sub=rev_renew + rev_monthly, rev_extra=rev_extra, cogs=cogs, usn=usn, gross=gross,
                         ads=ads, opex=opex, topup=topup, op=op, capex=capex_m, cash=cash,
                         prot=prepaid_active + monthly_active))
    return dict(rows=rows, cum=cum, be=be, pb=pb, cash12=cum[min(11, len(cum) - 1)], cash_end=cum[-1],
                min_cash=min(cum + [-c["capex"]]), cust=sum(r["new"] for r in rows),
                rev12=sum(r["rev"] for r in rows[:12]), rev_all=sum(r["rev"] for r in rows))


# ---------------------------------------------------------------------------
# Когорта одного клиента: LTV 90 дн / 12 / 24 мес
# ---------------------------------------------------------------------------
def ltv(mix, p, auto=False, pm=1.0):
    o = order(mix, p, pm)
    zc = p["z_auto"] if auto else p["z_manual"]
    out = {}
    rev = o["rev"]
    mar = o["rev"] * (1 - p["acq"] - USN) - o["labor"] - o["other"]
    for mm in range(1, 25):
        # годовая защита: обслуживание мес. 1–12; продление в мес. 13 → обслуживание мес. 13–24
        prep = o["prepaid"] if mm <= 12 else o["prepaid_b"] * p["renew_b"] + o["prepaid_e"] * p["renew_e"]
        if mm == 13:
            r = (o["prepaid_b"] * p["renew_b"] + o["prepaid_e"] * p["renew_e"]) * PRICE["zy"]
            rev += r
            mar += r * (1 - p["acq"] - USN)
        mon = o["vhod"] * p["m_attach"] * (1 - p["churn"]) ** (mm - 1)
        rm = mon * PRICE["zm"]
        rev += rm
        mar += rm * (1 - p["acq"] - USN) - (prep + mon) * zc
        if mm >= 3:
            re = (p["izm_y"] * PRICE["izm"] + p["site2_y"] * PRICE["site2"]) / 12
            le = (p["izm_y"] * 0.4 * p["lawyer_h"] + p["site2_y"] * (0.3 * p["lawyer_h"] + p["web_h"])) / 12
            rev += re
            mar += re * (1 - p["acq"] - USN) - le
        if mm in (3, 12, 24):
            out[mm] = (rev, mar)
    return o, out


def fmt(x, nd=0):
    if x is None:
        return "—"
    return f"{x:,.{nd}f}".replace(",", " ")


# ---------------------------------------------------------------------------
# Разделы вывода
# ---------------------------------------------------------------------------
def test_totals(scen, p, conv_k=1.0):
    tot = dict(budget=0, clicks=0, leads=0, paid=0, rev=0, labor=0, pre=0, v=0, e=0)
    for name in CAMPAIGNS:
        r = funnel_camp(name, scen, conv_k=conv_k)
        o = order(mix_of(name, p), p)
        for k in ("budget", "clicks", "leads", "paid"):
            tot[k] += r[k]
        tot["rev"] += r["paid"] * o["rev"]
        tot["labor"] += r["paid"] * o["labor"]
        tot["pre"] += r["paid"] * o["prepaid"]
        tot["v"] += r["paid"] * o["vhod"]
        tot["e"] += r["paid"] * o["ekstr"]
    return tot


def ab_totals(scen, p, conv_k=1.0):
    t = dict(budget=0, leads=0, paid=0, rev=0, labor=0, pre=0, v=0, e=0, clicks=0)
    for name, cap in (("A", CAP_A), ("B", CAP_B)):
        r = funnel_camp(name, scen, clicks=cap, conv_k=conv_k)
        o = order(mix_of(name, p), p)
        for k in ("budget", "clicks", "leads", "paid"):
            t[k] += r[k]
        t["rev"] += r["paid"] * o["rev"]
        t["labor"] += r["paid"] * o["labor"]
        t["pre"] += r["paid"] * o["prepaid"]
        t["v"] += r["paid"] * o["vhod"]
        t["e"] += r["paid"] * o["ekstr"]
    return t


def sec_units():
    print("## 1. Экономика SKU (база, ставки юрист 2 000 / веб 1 000 ₽/ч)\n")
    p = pick("base")
    L, W = p["lawyer_h"], p["web_h"]
    print("| SKU | Цена | Труд | Эквайринг 2 % | УСН 6 % | Прочее | Маржа до «Защиты» | Обязательство «Защиты» 12 мес (ручн. 370 / авто 150) | Маржа итого (ручн. / авто) |")
    print("|---|---|---|---|---|---|---|---|---|")
    skus = [("Уведомление", 2490, 0.5 * L, 0), ("Сайт под ключ", 6900, 0.7 * L + 1.5 * W, 0),
            ("Сайт + Защита на год", 9900, 0.7 * L + 1.5 * W, 12), ("Экстренно (год Защиты включён)", 11900, 2 * L + 2 * W, 12),
            ("Защита помесячно, за мес.", 490, 0, 1), ("Защита продление, год", 4900, 0, 12)]
    for nm, pr, lab, zm in skus:
        acq, usn = pr * p["acq"], pr * USN
        oth = p["other"] if lab else 0
        m0 = pr - lab - acq - usn - oth
        print(f"| {nm} | {fmt(pr)} | {fmt(lab)} | {fmt(acq)} | {fmt(usn)} | {fmt(oth)} | {fmt(m0)} | "
              f"{fmt(zm*p['z_manual'])} / {fmt(zm*p['z_auto'])} | {fmt(m0-zm*p['z_manual'])} / {fmt(m0-zm*p['z_auto'])} |")


def sec_checks():
    print("\n## 2. Средний чек и маржа по каналам (выручка без НДС, после возвратов)\n")
    print("| Сценарий | Канал | Микс вход/пакет/экстр. | Чек, ₽ | Труд, ₽ | Доля заказов с годом «Защиты» |")
    print("|---|---|---|---|---|---|")
    for scen in SC:
        p = pick(scen)
        for ch in ("A", "B", "C", "D", "SEO"):
            mix = p["mix_SEO"] if ch == "SEO" else mix_of(ch, p)
            o = order(mix, p)
            v, e = mix
            print(f"| {scen} | {ch if ch != 'D' else 'D/E'} | {v:.0%}/{1-v-e:.0%}/{e:.0%} | {fmt(o['rev'])} | {fmt(o['labor'])} | {o['prepaid']:.0%} |")
    print("\n### Смешанный первый чек теста и маржа для assumptions.yaml\n")
    print("| Сценарий | Оплат в тесте | Лидов | Микс вход/пакет/экстр. | Чек, ₽ | Труд/заказ | Разборы/оплату (ручн.) | Обязат. «Защиты»/заказ (ручн.) | Маржа 1-й покупки, ₽ | Маржа, доля | Повтор 12 мес., доля чека |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for scen in SC:
        p = pick(scen)
        t = test_totals(scen, p)
        chk = t["rev"] / t["paid"]
        lab = t["labor"] / t["paid"]
        fc = t["leads"] * FC_SHARE_PAID * p["fc_min"] / 60 * p["web_h"] / t["paid"]
        obl = t["pre"] / t["paid"] * 12 * p["z_manual"]
        mar = chk * (1 - p["acq"] - USN) - lab - p["other"] - fc - obl
        # повтор за мес. 2–12 (выручка): помесячная Защита + допы, на 1 клиента теста
        v = t["v"] / t["paid"]
        mon = sum(v * p["m_attach"] * (1 - p["churn"]) ** j for j in range(1, 12)) * PRICE["zm"]
        ext = 10 * (p["izm_y"] * PRICE["izm"] + p["site2_y"] * PRICE["site2"]) / 12
        print(f"| {scen} | {t['paid']:.1f} | {t['leads']:.0f} | {v:.0%}/{1-v-t['e']/t['paid']:.0%}/{t['e']/t['paid']:.0%} | {fmt(chk)} | {fmt(lab)} | {fmt(fc)} | {fmt(obl)} | "
              f"{fmt(mar)} | {mar/chk:.2f} | {(mon+ext)/chk:.3f} |")


def sec_cac():
    print("\n## 3. CAC: тест и масштаб раздельно (реклама с НДС)\n")
    print("| Сценарий | CAC теста (5 кампаний) | Оплат в тесте | A+B: бюджет/мес | A+B: оплат/мес | CAC A+B | Чек A+B | Группа C 5 000 ₽: оплат | CAC C | SEO: оплат мес. 4 / 12 | «Полный» CAC теста (+ разборы) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for scen in SC:
        p = pick(scen)
        t = test_totals(scen, p)
        ab = ab_totals(scen, p)
        c = funnel_camp("C", scen, budget=C_GROUP)
        s4 = p["seo_m1"] * p["seo_cr"]
        s12 = min(p["seo_cap"], p["seo_m1"] * p["seo_g"] ** 8) * p["seo_cr"]
        fc = t["leads"] * FC_SHARE_PAID * p["fc_min"] / 60 * p["web_h"]
        print(f"| {scen} | {fmt(50000/t['paid'])} | {t['paid']:.1f} | {fmt(ab['budget'])} | {ab['paid']:.2f} | {fmt(ab['budget']/ab['paid'])} | "
              f"{fmt(ab['rev']/ab['paid'])} | {c['paid']:.2f} | {fmt(C_GROUP/c['paid'])} | {s4:.1f} / {s12:.1f} | {fmt((50000+fc)/t['paid'])} |")


def sec_ltv():
    print("\n## 4. LTV на клиента (выручка / маржа после труда, эквайринга, УСН и обслуживания «Защиты»), ₽\n")
    print("| Сценарий | Канал | Режим «Защиты» | LTV90 выручка | LTV90 маржа | LTV12 выручка | LTV12 маржа | LTV24 выручка | LTV24 маржа |")
    print("|---|---|---|---|---|---|---|---|---|")
    for scen in SC:
        p = pick(scen)
        t = test_totals(scen, p)
        mix_t = (t["v"] / t["paid"], t["e"] / t["paid"])
        ab = ab_totals(scen, p)
        mix_ab = (ab["v"] / ab["paid"], ab["e"] / ab["paid"])
        for ch, mix in (("тест (смесь)", mix_t), ("A+B", mix_ab), ("SEO", p["mix_SEO"])):
            for auto in (False, True):
                _, o = ltv(mix, p, auto)
                print(f"| {scen} | {ch} | {'авто' if auto else 'ручн.'} | {fmt(o[3][0])} | {fmt(o[3][1])} | {fmt(o[12][0])} | {fmt(o[12][1])} | {fmt(o[24][0])} | {fmt(o[24][1])} |")


def pnl_table(res, months, title):
    print(f"\n### {title}\n")
    print("| Мес. | Новых клиентов (платн. + SEO) | Под «Защитой» | Выручка | в т.ч. «Защита» | Себестоимость | УСН 6 % | Валовая прибыль | Реклама | Opex | Доплата взносов | Опер. результат | Capex | Кэш накопл. |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in res["rows"][:months]:
        print(f"| {r['m']} | {r['new_paid']:.1f} + {r['new_seo']:.1f} | {r['prot']:.0f} | {fmt(r['rev'])} | {fmt(r['rev_sub'])} | {fmt(r['cogs'])} | {fmt(r['usn'])} | "
              f"{fmt(r['gross'])} | {fmt(r['ads'])} | {fmt(r['opex'])} | {fmt(r['topup'])} | {fmt(r['op'])} | {fmt(r['capex'])} | {fmt(r['cash'])} |")


def summary_row(label, res, months):
    rows = res["rows"][:months]
    cust = sum(r["new"] for r in rows)
    rev = sum(r["rev"] for r in rows)
    ads = sum(r["ads"] for r in rows)
    gross = sum(r["gross"] for r in rows)
    be = next((r["m"] for r in rows if r["op"] > 0), None)
    pb = next((r["m"] for r in rows if r["cash"] >= 0), None)
    cash = rows[-1]["cash"]
    mn = min([r["cash"] for r in rows])
    print(f"| {label} | {cust:.0f} | {fmt(rev)} | {fmt(gross)} | {fmt(ads)} | {fmt(be)} | {fmt(pb)} | {fmt(mn)} | {fmt(cash)} |")


def sec_pnl():
    print("\n## 5. P&L — сводка сценариев\n")
    hdr = "| Сценарий | Клиентов | Выручка | Валовая прибыль | Реклама | Мес. опер. плюса | Мес. окупаемости | Мин. кэш | Кэш на конец |\n|---|---|---|---|---|---|---|---|---|"
    for months in (12, 24):
        print(f"\n### Горизонт {months} мес.\n")
        print(hdr)
        for cfg in ("full", "lean", "full+MVP-1"):
            for after, lab in (("ABC", "план маркетолога: A+B + группа C 5 000 ₽ + SEO"), ("AB", "после теста только A+B + SEO")):
                for scen in SC:
                    aft = "none" if (scen == "pess" and after == "ABC") else after
                    lab2 = "стоп платного канала после теста (KILL) + SEO" if aft == "none" else lab
                    res = simulate(scen, cfg, aft, months=24)
                    summary_row(f"{cfg} · {scen} · {lab2}", res, months)
    pnl_table(simulate("base", "full", "ABC", 24), 12, "5.1. Помесячный P&L: база · full · план маркетолога (A+B + C 5 000 ₽ + SEO), мес. 1–12")
    pnl_table(simulate("base", "lean", "AB", 24), 24, "5.2. Помесячный P&L: база · lean · после теста только A+B + SEO, мес. 1–24")
    pnl_table(simulate("opt", "full", "ABC", 24), 12, "5.3. Помесячный P&L: оптимистичный · full · план маркетолога, мес. 1–12")
    print("\n### 5.4. Чувствительность базы (lean, A+B + SEO, 24 мес.)\n")
    print("| Вариант | Кэш мес. 12 | Кэш мес. 24 | Опер. плюс | Окупаемость |\n|---|---|---|---|---|")
    base = pick("base")
    variants = [
        ("база", {}),
        ("без доплаты взносов ИП (ИП уже есть)", {"_ip": False}),
        ("без SEO", {"_seo": False}),
        ("SEO-конверсия 3 %", {"seo_cr": 0.03}),
        ("SEO-конверсия 5 %", {"seo_cr": 0.05}),
        ("ошибка R07: SEO-контакт как горячий лид A+B (≈ 12 %)", {"seo_cr": 0.12}),
        ("attach бандла 40 %, продление 55/60 %", {"bundle": 0.40, "renew_b": 0.55, "renew_e": 0.60}),
        ("«Защита» без обслуживания (себестоимость 0)", {"z_manual": 0}),
        ("ставки ГПХ пессимистичные (2 500 / 1 200)", {"lawyer_h": 2500, "web_h": 1200}),
        ("разбор сайта 5 мин вместо 15", {"fc_min": 5}),
        ("«Защита»: ежеквартальный рескан вместо ежемесячного (≈ 125 ₽/сайт-мес)", {"z_manual": 125}),
        ("цены SKU ×1,3 (пакет ≈ 8 970, экстренно ≈ 15 470)", {"_pm": 1.3}),
        ("цены ×1,3 + квартальный рескан + разбор 5 мин", {"_pm": 1.3, "z_manual": 125, "fc_min": 5}),
        ("то же + конверсия ×1,5 (≈ 11,6 оплаты в тесте)", {"_pm": 1.3, "z_manual": 125, "fc_min": 5, "_k": 1.5}),
        ("основатель сам внедряет на сайте (веб-труд 0 в кэше)", {"web_h": 0}),
        ("основатель — юрист по ПДн и делает всё сам (труд 0 в кэше)", {"web_h": 0, "lawyer_h": 0}),
        ("то же + цены ×1,3", {"web_h": 0, "lawyer_h": 0, "_pm": 1.3}),
        ("то же + цены ×1,3 + конверсия ×1,5", {"web_h": 0, "lawyer_h": 0, "_pm": 1.3, "_k": 1.5}),
    ]
    for nm, ov in variants:
        p = dict(base)
        ip = ov.get("_ip", True)
        seo = ov.get("_seo", True)
        p.update({k: v for k, v in ov.items() if not k.startswith("_")})
        r = simulate("base", "lean", "AB", 24, p=p, ip_new=ip, seo_on=seo, pm=ov.get("_pm", 1.0), conv_k=ov.get("_k", 1.0))
        print(f"| {nm} | {fmt(r['cum'][11])} | {fmt(r['cum'][23])} | {fmt(r['be'])} | {fmt(r['pb'])} |")


def sec_thresholds():
    print("\n## 6. Пороги: C3 и окупаемость capex ≤ 12 мес.\n")
    p = pick("base")
    t = test_totals("base", p)
    chk = t["rev"] / t["paid"]
    fc = t["leads"] * FC_SHARE_PAID * p["fc_min"] / 60 * p["web_h"] / t["paid"]
    mar1 = chk * (1 - p["acq"] - USN) - t["labor"] / t["paid"] - p["other"] - fc - t["pre"] / t["paid"] * 12 * p["z_manual"]
    mix_t = (t["v"] / t["paid"], t["e"] / t["paid"])
    _, lt = ltv(mix_t, p, False)
    print(f"Клики теста (база): {t['clicks']:.0f}; смешанный чек {fmt(chk)} ₽; маржа 1-й покупки (с разборами и обязательством Защиты, ручн.) {fmt(mar1)} ₽; LTV90 выручка {fmt(lt[3][0])} ₽\n")
    print("| Критерий | Мин. оплат на 50 000 ₽ | Макс. CAC | Клик → оплата (база 1 095 кликов) | Лид → оплата (при 64 лидах) |\n|---|---|---|---|---|")
    for nm, thr in (("C3: чек > CAC", chk), ("C3 (продукт): LTV90 выручка > CAC", lt[3][0]),
                    ("маржа 1-й покупки > CAC", mar1), ("маржинальный LTV24 > CAC", lt[24][1])):
        need = 50000 / thr
        print(f"| {nm} | {need:.1f} | {fmt(thr)} | {need/t['clicks']*100:.2f} % | {need/t['leads']*100:.1f} % |")
    print("\n### 6.1. Сетка: кэш на 12-й мес. (окупаемость, мес.) — множитель конверсии лид → оплата во всех платных кампаниях × множитель цен SKU\n")
    ks = (1.0, 1.5, 2.0, 2.5, 3.0, 4.0)
    pms = (1.0, 1.15, 1.3, 1.5)
    for cfg, after in (("lean", "AB"), ("full", "AB"), ("full", "ABC")):
        print(f"\n**{cfg}, после теста {'только A+B' if after == 'AB' else 'A+B + C 5 000 ₽'} + SEO (база прочих параметров)**\n")
        print("| Оплат в тесте (× конв.) | " + " | ".join(f"цены ×{x} (чек ≈ {fmt(chk*x)})" for x in pms) + " |")
        print("|---|" + "---|" * len(pms))
        for k in ks:
            cells = []
            for x in pms:
                r = simulate("base", cfg, after, 24, conv_k=k, pm=x)
                cells.append(f"{fmt(r['cum'][11]/1000)} тыс. ({fmt(r['pb'])})")
            print(f"| {t['paid']*k:.1f} (×{k}) | " + " | ".join(cells) + " |")
    # точные пороги бисекцией
    print("\n### 6.2. Точные пороги окупаемости за 12 мес. (бисекция)\n")
    print("| Конфигурация | Мин. множитель конверсии при текущих ценах → оплат в тесте / CAC теста / CAC A+B | Мин. множитель цен при базовой конверсии → смешанный чек теста |\n|---|---|---|")
    ab = ab_totals("base", p)
    pf = dict(p, web_h=0, lawyer_h=0)
    for cfg, after, pp, lab in (("lean", "AB", p, ""), ("full", "AB", p, ""), ("full", "ABC", p, ""),
                                ("lean", "AB", pf, " · основатель делает всё сам"), ("full", "AB", pf, " · основатель делает всё сам")):
        def ok_k(k):
            return simulate("base", cfg, after, 24, conv_k=k, p=pp)["cum"][11] >= 0

        def ok_p(x):
            return simulate("base", cfg, after, 24, pm=x, p=pp)["cum"][11] >= 0

        def bis(fn, lo, hi):
            if not fn(hi):
                return None
            for _ in range(40):
                mid = (lo + hi) / 2
                if fn(mid):
                    hi = mid
                else:
                    lo = mid
            return hi
        k = bis(ok_k, 0.5, 20)
        x = bis(ok_p, 0.5, 10)
        ks_ = f"×{k:.2f} → {t['paid']*k:.1f} опл. / {fmt(50000/(t['paid']*k))} ₽ / {fmt(ab['budget']/(ab['paid']*k))} ₽" if k else "> ×20"
        xs_ = f"×{x:.2f} → ≈ {fmt(chk*x)} ₽" if x else "> ×10"
        print(f"| {cfg} · {'A+B' if after == 'AB' else 'A+B+C'} + SEO{lab} | {ks_} | {xs_} |")


def tri(lo, mode, hi, rng):
    a, b = min(lo, hi), max(lo, hi)
    if b <= a:
        return mode
    mode = min(max(mode, a), b)
    return rng.triangular(a, b, mode)


def draw(rng):
    p = {}
    for k, (lo, mode, hi) in P.items():
        if isinstance(mode, tuple):
            p[k] = tuple(tri(lo[i], mode[i], hi[i], rng) for i in range(2))
        else:
            p[k] = tri(lo, mode, hi, rng)
    camp = {}
    for n, (_b, _c, sc) in CAMPAIGNS.items():
        camp[n] = tuple(tri(sc["opt"][i], sc["base"][i], sc["pess"][i], rng) for i in range(3))
    return p, camp


def sec_mc(n, seed):
    print(f"\n## 7. Монте-Карло скрипта (n = {n}, seed {seed}; независимые треугольные распределения, SEO со своей конверсией)\n")
    rng = random.Random(seed)
    res = {k: [] for k in ("lean·AB", "full·AB", "full·ABC")}
    c3 = 0
    for _ in range(n):
        p, camp = draw(rng)
        # тест: C3 по смешанному чеку
        paid = rev = 0
        for name in CAMPAIGNS:
            cpc, crl, crp = camp[name]
            pd = CAMPAIGNS[name][0] / (cpc * VAT) * crl * crp
            paid += pd
            rev += pd * order(mix_of(name, p), p)["rev"]
        c3 += (rev / paid) > (50000 / paid) if paid else 0
        for key in res:
            cfg, after = key.split("·")
            r = simulate("base", cfg, after, 24, p=p, camp=camp)
            res[key].append(r)

    def pct(xs, q):
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(q * len(xs)))]
    print(f"P(C3 в тесте: смешанный чек > CAC) = {c3/n:.0%}\n")
    print("| Конфигурация | Кэш мес. 12: P10 / P50 / P90 | Кэш мес. 24: P10 / P50 / P90 | P(окупаемость ≤ 12) | P(≤ 24) | P(опер. плюс ≤ 12) |\n|---|---|---|---|---|---|")
    for key, rs in res.items():
        c12 = [r["cum"][11] for r in rs]
        c24 = [r["cum"][23] for r in rs]
        p12 = sum(1 for r in rs if r["pb"] and r["pb"] <= 12) / n
        p24 = sum(1 for r in rs if r["pb"] and r["pb"] <= 24) / n
        b12 = sum(1 for r in rs if r["be"] and r["be"] <= 12) / n
        print(f"| {key} + SEO | {fmt(pct(c12,.1)/1000)} / {fmt(pct(c12,.5)/1000)} / {fmt(pct(c12,.9)/1000)} тыс. | "
              f"{fmt(pct(c24,.1)/1000)} / {fmt(pct(c24,.5)/1000)} / {fmt(pct(c24,.9)/1000)} тыс. | {p12:.0%} | {p24:.0%} | {b12:.0%} |")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mc", type=int, default=0)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    print(f"# R01 — финансовая модель (скрипт {Path(__file__).name}; YAML: {(RDIR / 'assumptions.yaml').relative_to(ROOT)})\n")
    sec_units()
    sec_checks()
    sec_cac()
    sec_ltv()
    sec_pnl()
    sec_thresholds()
    if a.mc:
        sec_mc(a.mc, a.seed)


if __name__ == "__main__":
    sys.exit(main())
