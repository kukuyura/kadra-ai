#!/usr/bin/env python3
"""A09 + X01b (AX/GEO-пакет): финансовая модель.

Что считает:
  1. Лестница 03-product (аудит 9 900 → S/M/L 14 900 / 24 900 / 34 900 → абонентка 3 900 ₽/мес): средний доход
     на оплатившего клиента по сценариям микса, сверка с допущением маркетолога (чек 15/22/30 тыс. ₽).
  2. Себестоимость заказа: Брендометр (кредиты, brandometer.ru/pricing), YandexGPT (Foundation Models pricing),
     GenSearch (Search API v2, 5 000 ₽ за 1 000 запросов с НДС) для чекера; эквайринга нет (только счёт-оферта, 05-legal §8.3).
  3. Capex/opex (C7, ADR-0017: агенты 2 000 ₽/мес — портфель, вне P&L; C8: касса и РКО 0 ₽).
  4. P&L 24 мес. pess/base/opt, SEO по 04-marketing (data/a09_seo_forecast.csv: заявки и запуски чекера).
  5. АУСН «доходы» 8 % против «доходы − расходы» 20 % (мин. 3 %) по календарным годам.
  6. Тест Директа 50 000 ₽ (план 04-marketing §4.4) при CPC 80/200/400 ₽ без НДС; правило «CPC ≤ 90 ₽ — канал».
  7. Время владельца (≈ 2 ч на заказ M) и порог «*».
  8. Безубыточность, чувствительность (CPC, заявка→оплата, средний чек, доля абонентки, трафик), стоп-правила в деньгах.

Запуск из корня репозитория:
    python3 -I docs/02-research/A09-mcp-ax/scripts/a09_finance.py > docs/02-research/A09-mcp-ax/data/a09_finance_output.txt
Выход: data/a09_finance_out.json. Только stdlib; константы теста (РСЯ, VK, план) берутся из a09_seo.py.
"""
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDEA = HERE.parent
sys.path.insert(0, str(HERE))
import a09_seo as M  # noqa: E402  (только константы; main() не вызывается)

FORECAST_CSV = IDEA / "data/a09_seo_forecast.csv"
OUT_JSON = IDEA / "data/a09_finance_out.json"
SCEN = ("pess", "base", "opt")
VAT = M.VAT          # 1,22 — CPC без НДС → касса
H = M.HORIZON        # 24; мес. 0 = 11.2026 (capex), мес. 1 = 12.2026 (первая волна блога, как в 04-marketing)

# ============================================================ 1. Лестница и микс (03-product §3, §7)
PRICE = {"audit": 9_900, "S": 14_900, "M": 24_900, "L": 34_900, "upgrade": 15_000, "sub": 3_900}
# доли первой покупки; upgrade — доля купивших аудит, кто доплатил до M в 30 дней (зачёт 9 900)
MIX = {
    "pess": dict(audit=0.50, S=0.25, M=0.20, L=0.05, upgrade=0.20),   # [оценка] сдвиг к трипваеру и «Файлам» (якорь Kwork)
    "base": dict(audit=0.30, S=0.15, M=0.45, L=0.10, upgrade=0.40),   # 03-product §7 (структура первых покупок)
    "opt": dict(audit=0.20, S=0.10, M=0.50, L=0.20, upgrade=0.60),    # [оценка] L работает как якорь
}
LEAD_PAID = {"pess": 0.10, "base": 0.15, "opt": 0.22}     # заявка → оплата (00-brief K3, 04-marketing §3.2)
ATTACH = {"pess": 0.20, "base": 0.35, "opt": 0.50}        # доля M/L/доплативших, кто берёт абонентку после T+60 (03-product §7)
CHURN = {"pess": 0.25, "base": 0.15, "opt": 0.10}         # отток абонентки/мес (04-marketing §3.2)
SUB_LAG = 2           # первый платёж абонентки — через 2 мес. после месяца оплаты пакета (после T+60) [оценка]
UPGRADE_LAG = 1       # доплата аудит → M — в следующем месяце (зачёт 30 дней)
REFUND = {"pess": 0.10, "base": 0.05, "opt": 0.03}        # возвраты, доля выручки пакетов [оценка]; СП6 — стоп при > 15 %
MKT_CHECK = {"pess": 15_000, "base": 22_000, "opt": 30_000}  # допущение маркетолога (04-marketing §3.2)

# ============================================================ 2. Себестоимость (внешние платежи на заказ)
# Брендометр: «Российский набор» (Алиса, Поиск с Алисой, GigaChat, DeepSeek, AI Overviews) — 4,1 кр за промпт×прогон,
# полный замер 30 промптов × 3 прогона ≈ 370 кр; цена кредита по сумме пополнения: 1 000 ₽ → 1,19; 5 000 → 1,05;
# 15 000 → 0,95 ₽ (brandometer.ru/pricing, просмотр 2026-11-08). Кредиты не сгорают.
BM_CREDIT_RUB = {"pess": 1.19, "base": 1.05, "opt": 0.95}
BM_ZAMER = 370        # кредитов на замер 30 × 3 по российскому набору
# замеров на продукт: аудит — T0; пакеты — T0, T+30, T+60; доплата аудит→M — ещё 2 замера; абонентка — панель 60 промптов = 2 замера/мес
ZAMERS = {"audit": 1, "S": 3, "M": 3, "L": 3, "upgrade": 2, "sub": 2}
# LLM (YandexGPT 5 Pro 1,20 ₽ / Lite 0,20 ₽ за 1 000 токенов с НДС, синхронно — yandex.cloud foundation-models/pricing):
# аудит ≈ 100 тыс. Pro + 150 тыс. Lite ≈ 150 ₽; S/M — тексты, разметка, отчёты T+30/T+60; L — +10 страниц ≈ 20 тыс. Pro на стр.
LLM_RUB = {"audit": 150, "S": 250, "M": 300, "L": 550, "upgrade": 250, "sub": 80}   # [оценка]
LLM_K = {"pess": 1.5, "base": 1.0, "opt": 1.0}

# Чекер (L0): технические проверки — 0 ₽ (Cloud Functions в free tier/хостинге); краткий результат без e-mail —
# YandexGPT Lite ≈ 3 тыс. токенов (0,6 ₽) + запас; 3 «тестовых вопроса» через GenSearch (5 ₽ за запрос, API v2,
# бесплатного лимита нет) — только после e-mail (полный отчёт), с кешем по домену/нише.
GENSEARCH_RUB = 5.0
CHK_BASE = {"pess": 1.0, "base": 0.7, "opt": 0.5}          # ₽ на запуск без GenSearch [оценка]
CHK_EMAIL = {"pess": 0.50, "base": 0.40, "opt": 0.30}      # доля запусков с e-mail (03-product §8.2: чекер → e-mail ≥ 40 %)
CHK_CACHE = {"pess": 0.0, "base": 0.15, "opt": 0.30}       # доля повторов из кеша [оценка]
CHK_Q = 3             # тестовых вопросов на полный отчёт (03-product §3.1, проверка 9)


def chk_cost(s):
    return CHK_BASE[s] + CHK_EMAIL[s] * CHK_Q * GENSEARCH_RUB * (1 - CHK_CACHE[s])


# ============================================================ 3. Capex / opex (только внешние платежи; ADR-0017)
CAPEX = {
    "Домен .ru, 1-й год": 600,
    "Хостинг ноября 2026 (посадочная «дня 0», статичная страница в Object Storage)": 450,
    "Брендометр: первое пополнение 1 000 ₽ (снимок T0 пилотного сайта и демо-кейс; +200–1 200 бонусных кредитов)": 1_000,
    "Отдельный Яндекс ID + платёжный аккаунт Yandex Cloud на ИП (Search API, делегирования Вебмастера)": 0,
    "Оферта, политика ПДн, уведомление РКН, ОКВЭД 62.02/73.11 (агенты C7, Госуслуги)": 0,
    "ИП (уже есть, ADR-0014), расчётный счёт в банке АУСН (РКО 0 ₽, C8)": 0,
}
HOSTING = {"pess": 450, "base": 450, "opt": 700}   # Object Storage + Cloud Functions + YDB Serverless (урок 25: 300–600)
MAIL = 150                                          # почта на домене (как Y09/X03d)
POSTBOX = {"pess": 50, "base": 50, "opt": 150}      # Yandex Cloud Postbox: письма чекера и серия из 3 писем [оценка]
EDO = {"pess": 300, "base": 0, "opt": 0}            # исходящий ЭДО по запросу клиентов; base — акты по e-mail с простой ЭП (05-legal §8.4)
PILOT_ZAMER_MONTHS = (2, 3)                         # снимки T+30/T+60 своего пилотного сайта (K4) — по 1 замеру
DOMAIN_RENEW = {12: 600, 24: 600}
CHK_CAP = {"pess": 3_000, "base": 3_000, "opt": 6_000}  # лимит бюджета на GenSearch в облаке, ₽/мес (выше — без GenSearch)

# ============================================================ 4. Налоги (C8, ADR-0012)
AUSN_INC, AUSN_DR, AUSN_MIN = 0.08, 0.20, 0.03

# ============================================================ 5. Время владельца и порог «*» (03-product §5.1, ADR-0015)
HOURS = {"audit": 1.0, "S": 1.5, "M": 2.0, "L": 2.5, "upgrade": 1.0}   # ч на заказ [оценка, 03-product §5.1: M ≈ 2 ч]
SUB_HOURS = 10 / 60   # ч/мес на абонента
OWNER_CAP = 16        # ч/мес: верх «5–8 заказов = 10–16 ч» из 03-product §5.1 — дальше нужен человек («*»)
HIRE_RUB_H = 1_000    # ₽/ч исполнитель-приёмщик (самозанятый SEO-специалист) [оценка]

# ============================================================ 6. Директ (04-marketing §4.2–4.5)
CPCS = (80, 200, 400)            # ₽ без НДС
CHANNEL_RULE = 90                # «CPC ≤ 90 ₽ — канал» (04-marketing §4.4)
CR_LEAD = M.CR_CLICK_LEAD        # поиск → заявка 2/3/5 %
CR_CHK = M.CR_CLICK_CHECK        # поиск → чекер 20/30/40 %
RSYA, VK, PLAN = M.RSYA, M.VK, M.PLAN
CAP_CLICKS = {"pess": 72, "base": 101, "opt": 130}   # кликов поиска/мес (1 442 коммерческих × 5/7/9 %)
IDX = {"pess": 2, "base": 1, "opt": 0}               # индекс CPC РСЯ/VK по сценарию (как в a09_seo.py)


def cal(m):
    k = 10 + m          # мес. 0 = ноябрь 2026
    return 2026 + k // 12, k % 12 + 1


def year_of(m):
    return cal(m)[0]


def fmt(x, d=0):
    if x is None:
        return "—"
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def k(x):
    return fmt(x / 1000, 1)


# ============================================================ доход и себестоимость на клиента
def unit(s, check=None):
    mx = MIX[s]
    first = sum(mx[p] * PRICE[p] for p in ("audit", "S", "M", "L"))
    upg = mx["audit"] * mx["upgrade"] * PRICE["upgrade"]
    eligible = mx["M"] + mx["L"] + mx["audit"] * mx["upgrade"]
    rub = BM_CREDIT_RUB[s]
    cost = {p: ZAMERS[p] * BM_ZAMER * rub + LLM_RUB[p] * LLM_K[s] for p in ZAMERS}
    cogs_first = sum(mx[p] * cost[p] for p in ("audit", "S", "M", "L"))
    cogs_upg = mx["audit"] * mx["upgrade"] * cost["upgrade"]
    hours = sum(mx[p] * HOURS[p] for p in ("audit", "S", "M", "L")) + mx["audit"] * mx["upgrade"] * HOURS["upgrade"]
    u = dict(first=first, upg=upg, rev=first + upg, eligible=eligible, subs_per_paid=ATTACH[s] * eligible,
             cost=cost, cogs_first=cogs_first, cogs_upg=cogs_upg, cogs=cogs_first + cogs_upg,
             sub_cogs=cost["sub"], hours=hours)
    if check is not None:            # подмена среднего дохода на клиента (чувствительность); себестоимость та же
        sc = check / u["rev"]
        u["first"], u["upg"], u["rev"] = u["first"] * sc, u["upg"] * sc, check
    return u


def ltv(s, months, u=None, net=True):
    """Доход (или вклад после себестоимости, возвратов и 8 %) на оплатившего клиента за окно months мес."""
    u = u or unit(s)
    pk = u["rev"] * (1 - REFUND[s]) - (u["cogs"] if net else 0)
    n_sub = sum((1 - CHURN[s]) ** i for i in range(max(0, months - SUB_LAG)))
    sb = u["subs_per_paid"] * n_sub * (PRICE["sub"] - (u["sub_cogs"] if net else 0))
    t = (1 - AUSN_INC) if net else 1.0
    if not net:
        pk = u["rev"]
    return (pk + sb) * t if net else pk + sb


# ============================================================ SEO-ряд маркетолога
def load_seo():
    rows = list(csv.DictReader(open(FORECAST_CSV, encoding="utf-8")))
    out = {}
    for s in SCEN:
        r = [x for x in rows if x["scenario"] == s]
        out[s] = dict(leads=[float(x["leads"]) for x in r], checks=[float(x["checks"]) for x in r],
                      paid=[float(x["paid"]) for x in r], rp=[float(x["revenue_packages"]) for x in r],
                      rs=[float(x["revenue_subscriptions"]) for x in r], visits=[float(x["visits"]) for x in r])
    return out


SEO = load_seo()


# ============================================================ Директ: помесячные клики/заявки
def direct_plan(s, cpc, mode="test", conv=None):
    """mode: None — без Директа; 'test' — план 04-marketing §4.4 (поиск 35 000 с резервом по ёмкости с мес. 1,
    РСЯ 10 000 и VK 5 000 в мес. 2–3); 'channel' — тест + поиск на ёмкости с мес. 5 до мес. 24.
    conv — сценарий конверсий (по умолчанию = s). Возвращает списки по мес. 0..H: spend, leads, checks."""
    conv = conv or s
    spend, leads, checks = [0.0] * (H + 1), [0.0] * (H + 1), [0.0] * (H + 1)
    if mode is None:
        return spend, leads, checks
    click_rub = cpc * VAT
    cap_rub = CAP_CLICKS[s] * click_rub
    left = PLAN["search"] + PLAN["reserve"]
    m = 1
    while left > 0.5 and m <= H:
        x = min(left, cap_rub)
        spend[m] += x
        leads[m] += x / click_rub * CR_LEAD[conv]
        checks[m] += x / click_rub * CR_CHK[conv]
        left -= x
        m += 1
    for mm in (2, 3):
        for ch, budget in ((RSYA, PLAN["rsya"]), (VK, PLAN["vk"])):
            c = ch["cpc"][IDX[s]] * VAT
            spend[mm] += budget / 2
            leads[mm] += budget / 2 / c * ch["lead"][conv]
            checks[mm] += budget / 2 / c * ch["check"][conv]
    if mode == "channel":
        for mm in range(max(m, 5), H + 1):
            spend[mm] += cap_rub
            leads[mm] += CAP_CLICKS[s] * CR_LEAD[conv]
            checks[mm] += CAP_CLICKS[s] * CR_CHK[conv]
    return spend, leads, checks


# ============================================================ симуляция P&L
def simulate(s, traffic=1.0, lead_paid=None, check=None, attach=None, direct=None, cpc=200, hire=False, conv=None):
    u = unit(s, check)
    if attach is not None:
        u["subs_per_paid"] = attach * u["eligible"]
    lp = LEAD_PAID[s] if lead_paid is None else lead_paid
    d_sp, d_ld, d_ck = direct_plan(s, cpc, direct, conv)
    rows = []
    paid_hist, active = [0.0] * (H + 1), 0.0
    for m in range(H + 1):
        seo_l = SEO[s]["leads"][m - 1] * traffic if m >= 1 else 0.0
        seo_c = SEO[s]["checks"][m - 1] * traffic if m >= 1 else 0.0
        leads = seo_l + d_ld[m]
        paid = leads * lp
        paid_hist[m] = paid
        upg_paid = paid_hist[m - UPGRADE_LAG] if m >= UPGRADE_LAG else 0.0
        mx = MIX[s]
        rev_first = paid * u["first"]
        rev_upg = upg_paid * (u["upg"] / 1.0)            # u["upg"] — уже на одного оплатившего (доля × 15 000)
        refunds = (rev_first + rev_upg) * REFUND[s]
        new_sub = paid_hist[m - SUB_LAG] * u["subs_per_paid"] if m >= SUB_LAG else 0.0
        active = active * (1 - CHURN[s]) + new_sub
        rev_sub = active * PRICE["sub"]
        receipts = rev_first + rev_upg - refunds + rev_sub
        cogs = paid * u["cogs_first"] + upg_paid * u["cogs_upg"] + active * u["sub_cogs"]
        checks = seo_c + d_ck[m]
        chk = 0.0
        if m >= 1:
            chk = min(checks * chk_cost(s), CHK_CAP[s]) if checks * chk_cost(s) > CHK_CAP[s] else checks * chk_cost(s)
        if m == 0:
            fixed = sum(CAPEX.values())
        else:
            fixed = HOSTING[s] + MAIL + POSTBOX[s] + EDO[s] + DOMAIN_RENEW.get(m, 0)
            if m in PILOT_ZAMER_MONTHS:
                fixed += BM_ZAMER * BM_CREDIT_RUB[s]
        hours = paid * (u["hours"] - mx["audit"] * mx["upgrade"] * HOURS["upgrade"]) \
            + upg_paid * mx["audit"] * mx["upgrade"] * HOURS["upgrade"] + active * SUB_HOURS
        hire_cost = max(0.0, hours - OWNER_CAP) * HIRE_RUB_H if hire else 0.0
        ads = d_sp[m]
        expenses = cogs + chk + fixed + ads + hire_cost
        rows.append(dict(m=m, period="%04d-%02d" % cal(m), year=year_of(m), leads=leads, leads_seo=seo_l, leads_dir=d_ld[m],
                         paid=paid, active=active, rev_first=rev_first, rev_upg=rev_upg, refunds=refunds, rev_sub=rev_sub,
                         receipts=receipts, cogs=cogs, chk=chk, checks=checks, fixed=fixed, ads=ads, hire=hire_cost,
                         hours=hours, expenses=expenses))
    tax_all = taxes(rows)
    return rows, tax_all, u


def taxes(rows):
    """Оба объекта АУСН по календарным годам. Возвращает {obj: {год: налог}} и помесячное начисление выбранного."""
    years = sorted({r["year"] for r in rows})
    res = {"inc": {}, "dr": {}}
    for y in years:
        inc = sum(r["receipts"] for r in rows if r["year"] == y)
        exp = sum(r["expenses"] for r in rows if r["year"] == y)
        res["inc"][y] = AUSN_INC * inc
        res["dr"][y] = max(AUSN_DR * (inc - exp), AUSN_MIN * inc)
        res.setdefault("income", {})[y] = inc
        res.setdefault("exp", {})[y] = exp
    return res


def pnl(rows, tax, obj):
    """Помесячный кэш: налог «доходы» — помесячно 8 %; «Д − Р» — годовой налог распределён пропорционально поступлениям года."""
    cash, out = 0.0, []
    for r in rows:
        y = r["year"]
        inc_y = tax["income"][y]
        t = tax[obj][y] * (r["receipts"] / inc_y) if inc_y > 0 else 0.0
        op = r["receipts"] - r["expenses"] - t
        cash += op
        out.append(dict(r, tax=t, op=op, cash=cash))
    return out


def summary(p):
    cash = [r["cash"] for r in p]
    op_plus = next((r["m"] for r in p if r["m"] >= 1 and r["op"] > 0), None)
    stable = None
    for i in range(1, len(p)):
        if all(x["op"] > 0 for x in p[i:]):
            stable = p[i]["m"]
            break
    min_cash = min(cash)
    m_min = p[cash.index(min_cash)]["m"]
    payback = None
    if min_cash < 0:
        for r in p[cash.index(min_cash):]:
            if r["cash"] >= 0:
                payback = r["m"]
                break
    return dict(rec12=sum(r["receipts"] for r in p if 1 <= r["m"] <= 12), rec24=sum(r["receipts"] for r in p),
                cash12=p[12]["cash"], cash24=p[24]["cash"], min_cash=min_cash, m_min=m_min, op_plus=op_plus,
                stable=stable, payback=payback, paid24=sum(r["paid"] for r in p), leads24=sum(r["leads"] for r in p),
                tax24=sum(r["tax"] for r in p), exp24=sum(r["expenses"] for r in p), ads24=sum(r["ads"] for r in p),
                hours_max=max(r["hours"] for r in p), subs24=p[24]["active"])


def best_obj(tax):
    inc = sum(tax["inc"].values())
    dr = sum(tax["dr"].values())
    return ("inc" if inc <= dr else "dr"), inc, dr


def run(s, **kw):
    rows, tax, u = simulate(s, **kw)
    obj = kw.pop("obj", None) or best_obj(tax)[0]
    p = pnl(rows, tax, obj)
    return p, summary(p), tax, u, obj


# ============================================================ вывод
def main():
    out = {}
    print("# A09 — финансовая модель (scripts/a09_finance.py)\n")

    # ---------- 1. Лестница
    print("== 1. Доход на оплатившего клиента: лестница 03-product против допущения маркетолога")
    print("  сцен. | микс аудит/S/M/L, доплата | первая покупка | + доплата аудит→M | итого на клиента (30 дн.) | "
          "маркетолог | Δ | доля M+L+доплат | абонентов на 1 оплату")
    out["unit"] = {}
    for s in SCEN:
        u = unit(s)
        mx = MIX[s]
        print(f"  {s} | {mx['audit']:.0%}/{mx['S']:.0%}/{mx['M']:.0%}/{mx['L']:.0%}, {mx['upgrade']:.0%} | {fmt(u['first'])} | "
              f"{fmt(u['upg'])} | **{fmt(u['rev'])}** | {fmt(MKT_CHECK[s])} | {fmt(u['rev'] - MKT_CHECK[s])} | "
              f"{u['eligible']:.0%} | {u['subs_per_paid']:.3f}")
        out["unit"][s] = {kk: (round(v, 1) if isinstance(v, float) else v) for kk, v in u.items() if kk != "cost"}
    print("  максимум лестницы при 100 % L = 34 900 ₽; чек 30 000 ₽ требует ≈ 60 % L — opt маркетолога лестницей не достигается")

    # ---------- 2. Себестоимость
    print("\n== 2. Себестоимость заказа (внешние платежи), ₽")
    print("  продукт | замеров Брендометра | кредитов | pess | base | opt | доля цены (base)")
    for p in ("audit", "S", "M", "L", "upgrade", "sub"):
        c = {s: unit(s)["cost"][p] for s in SCEN}
        print(f"  {p} | {ZAMERS[p]} | {ZAMERS[p]*BM_ZAMER} | {fmt(c['pess'])} | {fmt(c['base'])} | {fmt(c['opt'])} | "
              f"{c['base']/PRICE[p]*100:.1f} %")
    for s in SCEN:
        u = unit(s)
        print(f"  {s}: себестоимость на оплатившего (микс) {fmt(u['cogs'])} ₽ = {u['cogs']/u['rev']*100:.1f} % дохода; "
              f"абонентка {fmt(u['sub_cogs'])} ₽/мес = {u['sub_cogs']/PRICE['sub']*100:.0f} % от 3 900")
    for s in SCEN:
        print(f"  чекер {s}: {CHK_BASE[s]} + {CHK_EMAIL[s]:.0%} × {CHK_Q} × {GENSEARCH_RUB:.0f} ₽ × (1 − кеш {CHK_CACHE[s]:.0%}) = "
              f"{chk_cost(s):.2f} ₽ на запуск (маркетолог: {M.CHECK_RUN_COST[s]:.0f} ₽)")

    # ---------- 3. Unit-экономика
    print("\n== 3. Unit-экономика (SEO: CAC = 0; платный канал — §6)")
    print("  сцен. | доход на клиента | маржа пакета после возвратов и себест. | LTV90 доход | LTV90 вклад после 8 % | "
          "LTV12 вклад | LTV24 вклад | валовая маржа (пакет)")
    out["ltv"] = {}
    for s in SCEN:
        u = unit(s)
        gm = (u["rev"] * (1 - REFUND[s]) - u["cogs"]) / u["rev"]
        l90, l90n, l12n, l24n = ltv(s, 3, net=False), ltv(s, 3), ltv(s, 12), ltv(s, 24)
        print(f"  {s} | {fmt(u['rev'])} | {fmt(u['rev']*(1-REFUND[s]) - u['cogs'])} | {fmt(l90)} | {fmt(l90n)} | {fmt(l12n)} | "
              f"{fmt(l24n)} | {gm*100:.1f} %")
        out["ltv"][s] = dict(ltv90=round(l90), ltv90_net=round(l90n), ltv12_net=round(l12n), ltv24_net=round(l24n),
                             gross_margin=round(gm, 3))
    print("  маркетолог: LTV90 16 050 / 24 590 / 34 750 ₽")

    # ---------- 4. Capex/opex
    print("\n== 4. Capex и opex, ₽")
    for kk, v in CAPEX.items():
        print(f"  capex | {kk} | {fmt(v)}")
    print(f"  capex итого: {fmt(sum(CAPEX.values()))}")
    for s in SCEN:
        p, sm, tax, u, obj = run(s)
        fx = [r["fixed"] for r in p[1:]]
        ch = [r["chk"] for r in p[1:]]
        cg = [r["cogs"] for r in p[1:]]
        print(f"  {s}: фикс. opex мес. 1 / 12 / 24 = {fmt(fx[0])} / {fmt(fx[11])} / {fmt(fx[23])}; чекер мес. 1 / 12 / 24 = "
              f"{fmt(ch[0])} / {fmt(ch[11])} / {fmt(ch[23])}; себестоимость заказов мес. 12 / 24 = {fmt(cg[11])} / {fmt(cg[23])}; "
              f"все расходы 24 мес. (с capex) = {fmt(sm['exp24'])}")

    # ---------- 5. P&L
    print("\n== 5. P&L 24 мес., только SEO (без Директа), объект АУСН — выгодный")
    out["pnl"] = {}
    for s in SCEN:
        p, sm, tax, u, obj = run(s)
        out["pnl"][s] = {kk: (round(v) if isinstance(v, float) else v) for kk, v in sm.items()}
        out["pnl"][s]["obj"] = obj
        print(f"\n  [{s}] объект: {'доходы 8 %' if obj == 'inc' else 'Д − Р 20 %'}")
        for a, b in ((0, 12), (13, 24)):
            seg = [r for r in p if a <= r["m"] <= b]
            print(f"   мес. {a}–{b}: заявок {sum(r['leads'] for r in seg):.1f}, оплат {sum(r['paid'] for r in seg):.2f}, "
                  f"пакеты {fmt(sum(r['rev_first']+r['rev_upg'] for r in seg))}, возвраты −{fmt(sum(r['refunds'] for r in seg))}, "
                  f"абонентка {fmt(sum(r['rev_sub'] for r in seg))}, поступления {fmt(sum(r['receipts'] for r in seg))}; "
                  f"себест. −{fmt(sum(r['cogs'] for r in seg))}, чекер −{fmt(sum(r['chk'] for r in seg))}, "
                  f"opex/capex −{fmt(sum(r['fixed'] for r in seg))}, налог −{fmt(sum(r['tax'] for r in seg))}; "
                  f"результат {fmt(sum(r['op'] for r in seg))}; кэш {fmt(seg[-1]['cash'])}")
        print(f"   итог: поступления 12/24 мес. {fmt(sm['rec12'])} / {fmt(sm['rec24'])}; кэш мес. 12/24 {fmt(sm['cash12'])} / "
              f"{fmt(sm['cash24'])}; мин. кэш {fmt(sm['min_cash'])} (мес. {sm['m_min']}); опер. плюс с мес. {sm['op_plus']} "
              f"(устойчиво с мес. {sm['stable']}); окупаемость мес. {sm['payback']}; абонентов на мес. 24 {sm['subs24']:.1f}")
        print("   мес. | период | заявок | оплат | абонентов | поступления | себест. | чекер | opex | налог | опер. CF | кэш | ч владельца")
        for r in p:
            if r["m"] in (0, 1, 2, 3, 4, 6, 9, 12, 13, 18, 24):
                print(f"   {r['m']} | {r['period']} | {r['leads']:.1f} | {r['paid']:.2f} | {r['active']:.1f} | {fmt(r['receipts'])} | "
                      f"{fmt(r['cogs'])} | {fmt(r['chk'])} | {fmt(r['fixed'])} | {fmt(r['tax'])} | {fmt(r['op'])} | {fmt(r['cash'])} | "
                      f"{r['hours']:.1f}")
    print("\n  сверка с 04-marketing (тот же поток заявок, чек маркетолога): оплат 24 мес. =",
          " / ".join(f"{sum(SEO[s]['paid']):.1f}" for s in SCEN), "; пакеты маркетолога =",
          " / ".join(fmt(sum(SEO[s]['rp'])) for s in SCEN), "; абонентка маркетолога =",
          " / ".join(fmt(sum(SEO[s]['rs'])) for s in SCEN))

    # ---------- 6. Налоги
    print("\n== 6. АУСН: «доходы» 8 % против «доходы − расходы» 20 % (мин. 3 %), по календарным годам")
    out["tax"] = {}
    for s in SCEN:
        for label, kw in (("только SEO", {}), ("SEO + тест 50 000 при CPC 200", dict(direct="test", cpc=200)),
                          ("SEO + Директ-канал при CPC 80", dict(direct="channel", cpc=80))):
            rows, tax, u = simulate(s, **kw)
            yrs = sorted(tax["inc"])
            line = "; ".join(f"{y}: доход {fmt(tax['income'][y])}, расходы {fmt(tax['exp'][y])} ({tax['exp'][y]/tax['income'][y]*100 if tax['income'][y] else 0:.0f} %), "
                             f"8 % = {fmt(tax['inc'][y])}, Д−Р = {fmt(tax['dr'][y])}" for y in yrs)
            obj, a, b = best_obj(tax)
            print(f"  {s} | {label} | {line} | итого 8 % {fmt(a)} vs Д−Р {fmt(b)} → {'доходы' if obj == 'inc' else 'Д − Р'}")
            out["tax"][f"{s}|{label}"] = dict(inc=round(a), dr=round(b), choice=obj)

    # ---------- 7. Директ
    print("\n== 7. Тест Директа 50 000 ₽ (план 04-marketing §4.4: поиск 35 000 с резервом, РСЯ 10 000, VK 5 000)")
    print("  C3-предел CPC (CAC = LTV90) и безубыточный CPC (по вкладу после себестоимости, возвратов и 8 %), ₽ без НДС:")
    out["direct"] = {"breakeven": {}}
    for s in SCEN:
        conv = CR_LEAD[s] * LEAD_PAID[s]
        c3 = conv * ltv(s, 3, net=False) / VAT
        b90 = conv * ltv(s, 3) / VAT
        b12 = conv * ltv(s, 12) / VAT
        b24 = conv * ltv(s, 24) / VAT
        print(f"  {s}: клик→оплата {conv*100:.2f} % | C3 (LTV90 дохода) {c3:.0f} | BE по LTV90 {b90:.0f} | BE по LTV12 {b12:.0f} | "
              f"BE по LTV24 {b24:.0f}")
        out["direct"]["breakeven"][s] = dict(c3=round(c3), be90=round(b90), be12=round(b12), be24=round(b24))
    print("\n  итог теста по CPC (конверсии сценария; РСЯ/VK — по сценарию CPC):")
    print("  CPC | сцен. | кликов поиска | заявок | оплат | CAC | LTV90 | C3 | доход LTV90 | вклад LTV90 после 8 % − 50 000 | "
          "то же по LTV12")
    out["direct"]["test"] = {}
    for cpc in CPCS:
        for s in SCEN:
            sp, ld, ck = direct_plan(s, cpc, "test")
            n_s = (PLAN["search"] + PLAN["reserve"]) / (cpc * VAT)
            leads = sum(ld)
            paid = leads * LEAD_PAID[s]
            cac = sum(sp) / paid
            l90 = ltv(s, 3, net=False)
            net90 = paid * ltv(s, 3) - sum(sp) - sum(ck) * chk_cost(s)
            net12 = paid * ltv(s, 12) - sum(sp) - sum(ck) * chk_cost(s)
            print(f"  {cpc} | {s} | {n_s:.0f} | {leads:.1f} | {paid:.2f} | {fmt(cac)} | {fmt(l90)} | "
                  f"{'PASS' if l90 > cac else 'FAIL'} | {fmt(paid*l90)} | {fmt(net90)} | {fmt(net12)}")
            out["direct"]["test"][f"{cpc}|{s}"] = dict(leads=round(leads, 1), paid=round(paid, 2), cac=round(cac),
                                                       net90=round(net90), net12=round(net12))
    print("\n  весь бюджет 50 000 ₽ в поиск (как 04-marketing §4.3):")
    for cpc in CPCS:
        parts = []
        for s in SCEN:
            n = M.TEST_BUDGET / (cpc * VAT)
            paid = n * CR_LEAD[s] * LEAD_PAID[s]
            parts.append(f"{s}: оплат {paid:.2f}, CAC {fmt(M.TEST_BUDGET/paid)}, вклад LTV12 − бюджет {fmt(paid*ltv(s, 12) - M.TEST_BUDGET)}")
        print(f"  CPC {cpc}: " + "; ".join(parts))

    print("\n  P&L 24 мес. с Директом (base-трафик SEO; кэш, ₽):")
    print("  вариант | сцен. | расход на рекламу | оплат всего | кэш мес. 4 | мин. кэш | кэш мес. 12 | кэш мес. 24 | Δ к «только SEO» | окупаемость")
    out["direct"]["pnl"] = {}
    for s in SCEN:
        base_c24 = run(s)[1]["cash24"]
        for label, kw in [("тест, CPC 80", dict(direct="test", cpc=80)), ("тест, CPC 200", dict(direct="test", cpc=200)),
                          ("тест, CPC 400", dict(direct="test", cpc=400)),
                          ("тест + канал на ёмкости, CPC 80", dict(direct="channel", cpc=80)),
                          ("тест + канал на ёмкости, CPC 90", dict(direct="channel", cpc=90)),
                          ("тест + канал на ёмкости, CPC 200 (нарушение правила)", dict(direct="channel", cpc=200))]:
            p, sm, tax, u, obj = run(s, **kw)
            print(f"  {label} | {s} | {fmt(sm['ads24'])} | {sm['paid24']:.1f} | {fmt(p[4]['cash'])} | {fmt(sm['min_cash'])} (мес. {sm['m_min']}) | "
                  f"{fmt(sm['cash12'])} | {fmt(sm['cash24'])} | {fmt(sm['cash24'] - base_c24)} | {sm['payback']} | {obj}")
            out["direct"]["pnl"][f"{label}|{s}"] = dict(cash4=round(p[4]["cash"]), min_cash=round(sm["min_cash"]),
                                                        cash12=round(sm["cash12"]), cash24=round(sm["cash24"]),
                                                        delta=round(sm["cash24"] - base_c24), payback=sm["payback"])

    print("\n  Правило канала: продолжение поиска на ёмкости в мес. 5–24 против «только теста» (Δ кэша мес. 24, ₽):")
    out["direct"]["continuation"] = {}
    for s in SCEN:
        line = []
        for cpc in (50, 60, 70, 80, 90, 120):
            d = run(s, direct="channel", cpc=cpc)[1]["cash24"] - run(s, direct="test", cpc=cpc)[1]["cash24"]
            line.append(f"CPC {cpc}: {fmt(d)}")
            out["direct"]["continuation"][f"{s}|{cpc}"] = round(d)
        print(f"  {s}: " + "; ".join(line))
    print(f"  множитель правила (base): CPC ≤ клик→оплата × ≈ 16 000 ₽ (по LTV12-вкладу: {ltv('base', 12)/VAT:,.0f} ₽; "
          f"обрезка горизонта и чекер снижают до ≈ 16 000)".replace(",", " "))

    # ---------- 8. Время владельца
    print("\n== 8. Время владельца и порог «*» (верх без человека — 16 ч/мес, 03-product §5.1)")
    for s in SCEN:
        u = unit(s)
        n_star = OWNER_CAP / u["hours"]
        p, sm, *_ = run(s)
        first = next((r["m"] for r in p if r["hours"] > OWNER_CAP), None)
        print(f"  {s}: {u['hours']:.2f} ч на оплатившего (микс) + {SUB_HOURS*60:.0f} мин/мес на абонента → порог ≈ {n_star:.1f} оплат/мес "
              f"без абонентов; пик часов за 24 мес. {sm['hours_max']:.1f} ч; превышение 16 ч — с мес. {first}")
        if first:
            ph, smh, *_ = run(s, hire=True)
            print(f"     с наймом исполнителя на часы сверх 16 по {HIRE_RUB_H} ₽/ч: кэш мес. 24 {fmt(smh['cash24'])} "
                  f"(Δ {fmt(smh['cash24'] - sm['cash24'])}), расход на исполнителя {fmt(sum(r['hire'] for r in ph))}")
    for s in ("base",):
        for kw, lab in ((dict(direct="channel", cpc=80), "base + Директ-канал CPC 80"),):
            p, sm, *_ = run(s, **kw)
            print(f"  {lab}: пик часов {sm['hours_max']:.1f}")
    for subs in (10, 20, 30):
        print(f"  справочно: {subs} абонентов = {subs*SUB_HOURS:.1f} ч/мес; остаётся на заказы {OWNER_CAP - subs*SUB_HOURS:.1f} ч "
              f"= {(OWNER_CAP - subs*SUB_HOURS)/unit('base')['hours']:.1f} оплат/мес (base-микс)")

    # ---------- 9. Безубыточность
    print("\n== 9. Безубыточность")
    for s in SCEN:
        u = unit(s)
        p, sm, *_ = run(s)
        fx12 = p[12]["fixed"] + p[12]["chk"]
        contrib = (u["rev"] * (1 - REFUND[s]) - u["cogs"]) * (1 - AUSN_INC)
        sub_c = (PRICE["sub"] - u["sub_cogs"]) * (1 - AUSN_INC)
        print(f"  {s}: постоянные + чекер мес. 12 = {fmt(fx12)} ₽/мес; вклад одной оплаты {fmt(contrib)} ₽, одного абонента "
              f"{fmt(sub_c)} ₽/мес → безубыточность ≈ {fx12/contrib:.2f} оплаты/мес или {fx12/sub_c:.1f} абонента; "
              f"выручка безубыточности ≈ {fmt(fx12/(1-AUSN_INC)/(1 - u['cogs']/u['rev'] - REFUND[s]))} ₽/мес")
        for cpc in CPCS:
            print(f"     окупить тест 50 000 ₽ при CPC {cpc}: нужно {50000/ltv(s, 3):.1f} оплат по LTV90-вкладу "
                  f"(или {50000/ltv(s, 12):.1f} по LTV12)")

    # ---------- 10. Чувствительность
    print("\n== 10. Чувствительность: кэш мес. 24, ₽ (остальное — base, без Директа, если не указано)")
    out["sens"] = {}
    sens = {}
    print("  10.1 CPC (тест 50 000 + канал на ёмкости, если CPC ≤ 90; иначе только тест):")
    for cpc in (60, 80, 90, 120, 150, 200, 300, 400):
        mode = "channel" if cpc <= CHANNEL_RULE else "test"
        c = [run(s, direct=mode, cpc=cpc)[1]["cash24"] for s in SCEN]
        cc = run("base", direct="channel", cpc=cpc)[1]["cash24"]
        print(f"    CPC {cpc} ({mode}): pess {fmt(c[0])} | base {fmt(c[1])} | opt {fmt(c[2])} | base, если вести канал всегда: {fmt(cc)}")
        sens[f"cpc{cpc}"] = [round(x) for x in c]
    print("  10.2 Заявка → оплата:")
    for lp in (0.05, 0.08, 0.10, 0.15, 0.22, 0.30):
        c = run("base", lead_paid=lp)[1]
        cd = run("base", lead_paid=lp, direct="test", cpc=200)[1]
        print(f"    {lp:.0%}: только SEO {fmt(c['cash24'])} (окуп. мес. {c['payback']}) | SEO + тест CPC 200 {fmt(cd['cash24'])}")
        sens[f"lp{lp}"] = round(c["cash24"])
    print("  10.3 Средний доход на клиента (себестоимость та же):")
    for ch in (12_000, 15_000, 17_000, 21_700, 25_000, 30_000):
        c = run("base", check=ch)[1]
        conv = CR_LEAD["base"] * LEAD_PAID["base"]
        be = conv * ltv("base", 3, u=unit("base", ch)) / VAT
        print(f"    {fmt(ch)}: кэш мес. 24 {fmt(c['cash24'])} | безубыточный CPC по LTV90 {be:.0f} ₽")
        sens[f"check{ch}"] = round(c["cash24"])
    print("  10.4 Доля абонентки (attach к M/L/доплатившим):")
    for at in (0.0, 0.10, 0.20, 0.35, 0.50, 0.70):
        p, c, *_ = run("base", attach=at)
        print(f"    {at:.0%}: кэш мес. 24 {fmt(c['cash24'])}; абонентов на мес. 24 {c['subs24']:.1f}; доля абонентки в поступлениях "
              f"{sum(r['rev_sub'] for r in p)/max(1, sum(r['receipts'] for r in p))*100:.0f} %")
        sens[f"attach{at}"] = round(c["cash24"])
    print("  10.5 Трафик SEO (множитель к прогнозу 04-marketing):")
    for tk in (0.3, 0.5, 0.75, 1.0, 1.25, 1.5):
        c = run("base", traffic=tk)[1]
        cp = run("pess", traffic=tk)[1]
        print(f"    ×{tk}: base {fmt(c['cash24'])} (окуп. мес. {c['payback']}) | pess {fmt(cp['cash24'])}")
        sens[f"traffic{tk}"] = round(c["cash24"])
    out["sens"] = sens
    print("  10.6 Tornado: Δ кэша мес. 24 к base (только SEO), ₽ — параметр в значениях pess / opt:")
    b = run("base")[1]["cash24"]
    tor = []
    for name, lo_kw, hi_kw in [
        ("заявка → оплата 10 % / 22 %", dict(lead_paid=0.10), dict(lead_paid=0.22)),
        ("трафик ×0,6 / ×1,5", dict(traffic=0.6), dict(traffic=1.5)),
        ("доход на клиента 16 905 / 24 700", dict(check=unit("pess")["rev"]), dict(check=unit("opt")["rev"])),
        ("абонентка attach 20 % / 50 %", dict(attach=0.20), dict(attach=0.50)),
        ("тест Директа CPC 400 / 80 (без канала)", dict(direct="test", cpc=400), dict(direct="test", cpc=80)),
    ]:
        lo, hi = run("base", **lo_kw)[1]["cash24"] - b, run("base", **hi_kw)[1]["cash24"] - b
        tor.append((name, lo, hi, abs(hi - lo)))
    for name, lo, hi, sp in sorted(tor, key=lambda x: -x[3]):
        print(f"    {name}: {fmt(lo)} / {fmt(hi)} (размах {fmt(sp)})")
    out["tornado"] = [(n, round(lo), round(hi)) for n, lo, hi, _ in tor]

    # ---------- 11. Стоп-правила: кэш на контрольных точках
    print("\n== 11. Контрольные точки (кэш накопленный, ₽): только SEO / SEO + тест CPC 200")
    out["checkpoints"] = {}
    for s in SCEN:
        p0 = run(s)[0]
        p1 = run(s, direct="test", cpc=200)[0]
        cum_paid = lambda p, m: sum(r["paid"] for r in p if r["m"] <= m)
        cum_rec = lambda p, m: sum(r["receipts"] for r in p if r["m"] <= m)
        line = []
        for m in (1, 4, 6, 9, 12, 24):
            line.append(f"мес. {m}: {fmt(p0[m]['cash'])} / {fmt(p1[m]['cash'])} (оплат {cum_paid(p0, m):.1f} / {cum_paid(p1, m):.1f}; "
                        f"поступлений {fmt(cum_rec(p0, m))})")
        print(f"  {s}: " + "; ".join(line))
        out["checkpoints"][s] = {m: [round(p0[m]["cash"]), round(p1[m]["cash"]), round(cum_rec(p0, m))] for m in (1, 4, 6, 9, 12, 24)}

    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nJSON: {OUT_JSON.relative_to(IDEA.parent.parent.parent)}")


if __name__ == "__main__":
    main()
