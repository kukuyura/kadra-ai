#!/usr/bin/env python3
"""X03d: финансовая модель — capex/opex (C7/ADR-0017, C8), P&L 24 мес. по сценариям pess/base (opt — хвост),
две налоговые ветки 05-legal §2.5: B1 — АУСН «доходы» 8 % + только партнёры с договором услуг (ставка ≈15 %, 1–3 партнёра);
B2 — УСН «доходы» 6 % + все платформы (ставка ≈25 %), взносы ИП отдельно «самостоятельно» и «предельно» (портфель);
опция теста Директа 50 000 ₽ (CPC 150/350/600 ₽, правило «CPC ≤ 70 ₽ — канал»), безубыточность, кэш, окупаемость,
чувствительность (целевое действие Pampadu, доля регионов БСПБ, конверсия, ставка брокера, тренд спроса, число партнёров),
стоп-правила в деньгах, kill K8.

Трафик и заявки берутся из x03d_seo.py (функции seo(), core(), seasonality(), константы FUNNEL, REV, BIG_*), доход
пересчитывается заново по веткам. Сверка с 04-marketing (data/x03d_seo_forecast.csv) — раздел 0 вывода.

Запуск из корня репозитория:
    python3 -I docs/02-research/X03d-bank-guarantees/scripts/x03d_finance.py > docs/02-research/X03d-bank-guarantees/data/x03d_finance_output.txt
Выход: data/x03d_finance_out.json. Только stdlib.
"""
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDEA = HERE.parent
sys.path.insert(0, str(HERE))
import x03d_seo as M  # noqa: E402

OUT_JSON = IDEA / "data/x03d_finance_out.json"
FORECAST_CSV = IDEA / "data/x03d_seo_forecast.csv"
SCEN = ("pess", "base", "opt")
VAT = M.VAT
H = M.HORIZON  # 24; мес. 1 = декабрь 2026, мес. 0 = ноябрь 2026 (capex)

# ============================================================ 1. Затраты (только внешние платежи; агенты 2 000 ₽/мес — вне проекта, ADR-0017)
CAPEX = {"Домен .ru, 1-й год": 600, "Хостинг ноября 2026 (стейджинг, «день 0»)": 450,
         "Токен СОИ ЕИС, регистрация в Pampadu/ОРД, уведомление РКН, ИП (уже есть)": 0}
HOSTING = {"pess": 450, "base": 450, "opt": 700}   # Object Storage + Functions + YDB serverless (03-product §5.4: 300–600)
MAIL = 150                                          # почта на домене, как в Y09 §3
ORD = {"pess": 500, "base": 0, "opt": 0}            # ОРД для отчёта о доходе в ЕРИР: 0–500 ₽/мес [проверить] (05-legal §4.3, L3)
DOMAIN_RENEW = {12: 600, 24: 600}
# YandexGPT: Lite 0,20 ₽ / Pro 1,20 ₽ за 1 000 токенов, синхронно, с НДС (yandex.cloud/ru/docs/foundation-models/pricing)
LLM_SHARE_223 = 0.25      # [оценка] доля расчётов по 223-ФЗ/615-ПП (44-ФЗ — XML без LLM): «БГ 223 фз» 1 215 к «44 фз» 4 266
LLM_TOK_DOC = 15_000      # [оценка] токенов на извлечение из документации (фрагменты извещения/проекта договора)
LLM_PRO_SHARE = 0.20      # [оценка] доля перезапросов в Pro при низкой уверенности
LLM_CACHE = 0.70          # [оценка] 30 % расчётов — повтор номера закупки, берём из кеша
LLM_CHAT = (0.02, 4_000)  # [оценка] доля визитов с ИИ-чатом, токенов на сессию (Lite)
LLM_CAP = 1_500           # ₽/мес — лимит бюджета в облаке (Pro отключается при достижении)


def llm_cost(calc, visits):
    per_doc = LLM_TOK_DOC / 1000 * (0.20 + LLM_PRO_SHARE * 1.20)
    c = calc * LLM_SHARE_223 * LLM_CACHE * per_doc + visits * LLM_CHAT[0] * LLM_CHAT[1] / 1000 * 0.20
    return min(c, LLM_CAP)


# ============================================================ 2. Налоги
AUSN_INC, AUSN_DR, AUSN_MIN = 0.08, 0.20, 0.03
USN = 0.06
CONTRIB = {2026: 57_390, 2027: 61_154, 2028: 65_000}  # НК ст. 430: 2026, 2027; 2028 — [оценка] +6 % индексации, в НК не установлено
CONTRIB_1PCT_FROM = 300_000
LEVY = 0.03               # ст. 18.2 38-ФЗ — только доход по прямому договору с банком (Камкомбанк), 05-legal §4.3


def year_of(m):
    """Календарный год месяца модели: мес. 0 = 11.2026, мес. 1 = 12.2026, мес. 2–13 = 2027, мес. 14–24 = 2028."""
    return 2026 if m <= 1 else (2027 if m <= 13 else 2028)


def usn_load(d, contrib_fixed):
    """Годовая нагрузка УСН 6 % ИП без работников: max(взносы; 6 % дохода). Взносы = фикс + 1 % свыше 300 тыс."""
    c = contrib_fixed + 0.01 * max(0.0, d - CONTRIB_1PCT_FROM)
    return max(c, USN * d), c


# ============================================================ 3. Ветки и доход на заявку
# a_rate — доля комиссии банка партнёру режима А; n — число партнёров с договором услуг (B1);
# a_mult — множитель выдачи в режиме А: 3 партнёра (брокер-мультибанк) 1,0; 2 (только Камкомбанк — один банк) 0,8 = p_rel; 1 (только Pampadu) 0
A_RATE = {"B1": {"pess": 0.10, "base": 0.15, "opt": 0.18},   # 05-legal §2.5: «на АУСН база 25 % → ≈ 15 %»; брокер 10–18 %
          "B2": {"pess": 0.20, "base": 0.25, "opt": 0.35}}   # агентские платформы 20–40 %, 00-brief H1 (litender.ru)
A_MULT = {3: 1.0, 2: 0.8, 1: 0.0}
KAMKOM_SHARE = {3: 0.5, 2: 1.0, 1: 0.0}   # [оценка] доля дохода режима А через прямой договор с банком (сбор 3 %)
ACTION = ("issue", "approval", "qualified")  # целевое действие Pampadu: выдача (база) / одобрение / квал. заявка
ACTION_K = {"issue": None, "approval": 1.5, "qualified": 3.0}  # вероятность действия = p_issue × k (04-marketing §4.2: 0,30 и 0,60 в base)
PAYOUT_LAG = 1            # мес.: выплата Pampadu ≈ 30 дней после действия (04-marketing §4.4), брокер — после оплаты банку


def params(scen, branch="B1", n=3, action="issue", region=None, a_rate=None):
    p = dict(M.REV[scen])
    p["a_rate"] = A_RATE[branch][scen] if a_rate is None else a_rate
    if region is not None:
        p["region"] = region
    p.update(branch=branch, n=(n if branch == "B1" else 3), action=action)
    return p


def ev_lead(p, region_share=None, big=False):
    """Ожидаемый доход на форму (₽), сбор 3 % на этот доход и выдач на форму — маршрутизатор как в x03d_seo.ev_lead."""
    reg = p["region"] if region_share is None else region_share
    fee = p["bank_fee"] * (M.BIG_FEE_K if big else 1.0)
    pi = p["p_issue"] * (M.BIG_ISSUE_K if big else 1.0)
    am = A_MULT[p["n"]] if p.get("a_mult") is None else p["a_mult"]
    ev_a = fee * p["a_rate"] * pi * am
    k = ACTION_K[p["action"]]
    p_ap = pi * p["p_rel"] if k is None else min(pi * k, 0.85)
    ev_ap = p["fix"] * p_ap
    share_ap = reg * p["elig"] if ev_ap > ev_a else 0.0
    ev = p["handoff"] * (share_ap * ev_ap + (1 - share_ap) * ev_a)
    levy_base = LEVY * p["handoff"] * (1 - share_ap) * ev_a * (KAMKOM_SHARE[p["n"]] if p["branch"] == "B1" else 0.0)
    deals = p["handoff"] * (share_ap * pi * p["p_rel"] + (1 - share_ap) * pi * am)
    return ev, levy_base, deals, share_ap


# ============================================================ 4. Трафик и заявки (из x03d_seo)
SEASON = M.seasonality()
DEMAND = {k: v[2] for k, v in M.core()[0].items()}
_TR_CACHE = {}


def traffic(scen, trend=None):
    key = (scen, trend)
    if key in _TR_CACHE:
        return _TR_CACHE[key]
    old = dict(M.TREND)
    if trend is not None:
        M.TREND[scen] = trend
    rows = M.seo(scen, DEMAND, SEASON)
    M.TREND.clear()
    M.TREND.update(old)
    fk = M.FUNNEL_K[scen]
    out = []
    for r in rows:
        calc = sum(v * M.FUNNEL[k][0] * fk for k, v in r["by_cl"].items())
        leads = sum(v * M.FUNNEL[k][0] * M.FUNNEL[k][1] * fk for k, v in r["by_cl"].items())
        out.append(dict(m=r["m"], period=r["period"], visits=r["visits"], calc=calc, leads=leads))
    _TR_CACHE[key] = out
    return out


# ============================================================ 5. Тест Директа (опция)
CR = M.CR_CLICK_LEAD
WAVES = [(3, 10_000, 5_000), (4, 20_000, 15_000)]   # (мес., кампания A, кампания B) ₽ касса — 04-marketing §4.4; мес. 3–4 = 02–03.2027


def test_plan(cpc, rule=True):
    """Бюджет по правилу 04-marketing §4.4: CPC > 280 ₽ → только волна 1 (15 000 ₽); ≤ 280 ₽ → обе волны (50 000 ₽)."""
    if rule and cpc > 280:
        return WAVES[:1]
    return WAVES


def direct_flows(p, scen, cpc, rule=True, cr_k=1.0):
    """{мес.: (расход, начисленный доход первой сделки, сбор, форм)} по волнам теста."""
    ev_a, lv_a, _, _ = ev_lead(p, 1.0, False)
    ev_b, lv_b, _, _ = ev_lead(p, 0.0, True)
    out = {}
    for m, ba, bb in test_plan(cpc, rule):
        la = ba / (cpc * VAT) * CR[scen] * cr_k
        lb = bb / (cpc * VAT) * CR[scen] * cr_k
        out[m] = (ba + bb, la * ev_a + lb * ev_b, la * lv_a + lb * lv_b, la + lb)
    return out


# ============================================================ 6. P&L
def pnl(scen, branch="B1", n=3, action="issue", region=None, a_rate=None, conv=1.0, trend=None,
        tax="auto", direct=None, contrib_mode="standalone"):
    """Помесячный P&L, кассовый метод. tax: 'ausn8' | 'ausn_dr' | 'auto' (B1: лучший объект АУСН по году) | 'usn'.
    contrib_mode (B2): 'standalone' — взносы ИП целиком на проект; 'marginal' — взносы покрыты другими доходами ИП, налог 6 %."""
    p = params(scen, branch, n, action, region, a_rate)
    ev, levy_b, dpl, share_ap = ev_lead(p)
    tr = traffic(scen, trend)
    first = [0.0] * (H + 2)
    levy_acc = [0.0] * (H + 2)
    spend = [0.0] * (H + 2)
    leads = [0.0] * (H + 2)
    for r in tr:
        m = r["m"]
        leads[m] = r["leads"] * conv
        first[m] = leads[m] * ev
        levy_acc[m] = leads[m] * levy_b
    if direct:
        for m, (sp, rv, lv, ld) in direct_flows(p, scen, *direct).items():
            spend[m] += sp
            first[m] += rv
            levy_acc[m] += lv
            leads[m] += ld
    ltv = p["ltv"]
    accrued = [first[m] + (ltv - 1) * (first[m - 2] if m >= 2 else 0.0) for m in range(H + 2)]
    lacc = [levy_acc[m] + (ltv - 1) * (levy_acc[m - 2] if m >= 2 else 0.0) for m in range(H + 2)]
    rows = []
    cash = 0.0
    by_year = {}
    for m in range(0, H + 1):
        rec = accrued[m - PAYOUT_LAG] if m >= PAYOUT_LAG else 0.0
        levy = lacc[m - PAYOUT_LAG] if m >= PAYOUT_LAG else 0.0
        if m == 0:
            opex = sum(CAPEX.values())
            llm = 0.0
        else:
            t = tr[m - 1]
            llm = llm_cost(t["calc"] * conv, t["visits"])
            opex = HOSTING[scen] + MAIL + ORD[scen] + llm + DOMAIN_RENEW.get(m, 0)
        y = year_of(m)
        yb = by_year.setdefault(y, dict(rec=0.0, exp=0.0, months=0, tax=0.0, contrib=0.0))
        yb["rec"] += rec
        yb["exp"] += opex + spend[m] + levy
        rows.append(dict(m=m, period=("2026-11" if m == 0 else tr[m - 1]["period"]), leads=leads[m], rec=rec,
                         opex=opex, llm=llm, direct=spend[m], levy=levy, year=y))
    # налоги по годам (кассовый метод), распределение по месяцам пропорционально поступлениям
    usn_from = 2 if branch == "B2" else 99   # B2: переход ИП на УСН с 01.01.2027 (мес. 2); дек. 2026 — АУСН 8 %
    choice = {}
    for y, yb in by_year.items():
        ms = [r for r in rows if r["year"] == y]
        months_usn = sum(1 for r in ms if r["m"] >= usn_from and r["m"] >= 1)
        if months_usn:
            fixed = CONTRIB[y] * months_usn / 12 if contrib_mode == "standalone" else 0.0
            d = sum(r["rec"] for r in ms if r["m"] >= usn_from)
            if contrib_mode == "standalone":
                load, c = usn_load(d, fixed)
                yb["contrib"], yb["contrib_fixed"] = c, fixed
                yb["tax"] = load - c
            else:
                yb["contrib"] = 0.0
                yb["tax"] = USN * d          # предельно: 1 % свыше 300 тыс. уменьшает налог, итог = 6 %
            choice[y] = "УСН 6 %" + ("" if contrib_mode == "standalone" else " (предельно)")
            d8 = sum(r["rec"] for r in ms if r["m"] < usn_from)
            yb["tax"] += AUSN_INC * d8
        else:
            t8 = AUSN_INC * yb["rec"]
            tdr = max(AUSN_DR * (yb["rec"] - yb["exp"]), AUSN_MIN * yb["rec"])
            if tax in ("ausn8", "usn") or (tax == "auto" and t8 <= tdr):
                yb["tax"], choice[y] = t8, "АУСН 8 %"
            else:
                yb["tax"], choice[y] = tdr, "АУСН Д−Р 20 %"
            yb["t8"], yb["tdr"] = t8, tdr
    for r in rows:
        yb = by_year[r["year"]]
        share = r["rec"] / yb["rec"] if yb["rec"] else 0.0
        r["tax"] = yb["tax"] * share
        r["contrib"] = 0.0
        if yb["contrib"] and r["m"] >= usn_from:
            nm = len([x for x in rows if x["year"] == r["year"] and x["m"] >= usn_from])
            r["contrib"] = yb["contrib_fixed"] / nm + (yb["contrib"] - yb["contrib_fixed"]) * share
        r["op"] = r["rec"] - r["opex"] - r["direct"] - r["levy"] - r["tax"] - r["contrib"]
        cash += r["op"]
        r["cash"] = cash
    return dict(rows=rows, by_year=by_year, choice=choice, ev=ev, deals_per_lead=dpl, share_ap=share_ap, p=p)


def summary(res):
    rows = res["rows"]
    cash = [r["cash"] for r in rows]
    op_plus = next((r["m"] for r in rows if r["m"] >= 1 and r["op"] > 0
                    and all(x["op"] > 0 for x in rows if x["m"] >= r["m"] and x["m"] not in DOMAIN_RENEW)), None)
    payback = next((r["m"] for r in rows if r["m"] >= 1 and r["cash"] >= 0
                    and all(x["cash"] >= 0 for x in rows if x["m"] >= r["m"])), None)
    s = lambda a, b, k: sum(r[k] for r in rows if a <= r["m"] <= b)
    return dict(cash12=cash[12], cash24=cash[24], min_cash=min(cash), min_m=cash.index(min(cash)), op_plus=op_plus,
                payback=payback, rec12=s(1, 12, "rec"), rec24=s(1, 24, "rec"), rec_y2=s(13, 24, "rec"),
                tax24=s(0, 24, "tax"), contrib24=s(0, 24, "contrib"), opex24=s(0, 24, "opex"), direct24=s(0, 24, "direct"),
                levy24=s(0, 24, "levy"), leads24=s(1, 24, "leads"), rec_m12=rows[12]["rec"], rec_m24=rows[24]["rec"],
                rec6=s(1, 6, "rec"), rec9=s(1, 9, "rec"), cash6=cash[6], cash9=cash[9])


def fmt(x, d=0):
    if x is None:
        return "—"
    return f"{x:,.{d}f}".replace(",", " ")


def kfmt(x):
    return f"{x/1000:+,.1f}".replace(",", " ")


VARIANTS = {
    "B1 (АУСН 8 %, 3 партнёра услуг)": dict(branch="B1", n=3),
    "B1·2 (АУСН 8 %, Pampadu + Камкомбанк)": dict(branch="B1", n=2),
    "B1·1 (АУСН 8 %, только Pampadu) — K8 FAIL": dict(branch="B1", n=1),
    "B2s (УСН 6 %, все платформы, взносы на проект)": dict(branch="B2", tax="usn", contrib_mode="standalone"),
    "B2m (УСН 6 %, взносы покрыты портфелем — предельно)": dict(branch="B2", tax="usn", contrib_mode="marginal"),
}


def main():
    out = {}
    # ---------------------------------------------------- 0. Сверка с 04-marketing
    print("== 0. Сверка дохода с 04-marketing (data/x03d_seo_forecast.csv), первая сделка, начисление")
    csv_rev = {}
    with FORECAST_CSV.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            csv_rev.setdefault(r["scenario"], 0.0)
            csv_rev[r["scenario"]] += float(r["revenue"])
    for s in SCEN:
        p = dict(M.REV[s])
        p.update(branch="B1", n=3, action="issue")
        p["a_mult"] = 1.0
        ev = ev_lead(p)[0]
        tot = sum(r["leads"] * ev for r in traffic(s))
        print(f"  {s}: модель {fmt(tot)} ₽ / CSV {fmt(csv_rev[s])} ₽ за 24 мес. (параметры маркетолога: брокер {p['a_rate']:.0%}, EV формы {ev:.0f} ₽)")

    # ---------------------------------------------------- 1. Затраты
    print("\n== 1. Capex и opex (только внешние платежи; агенты — вне проекта, ADR-0017)")
    for k, v in CAPEX.items():
        print(f"  capex: {k}: {fmt(v)} ₽")
    print(f"  ИТОГО capex (мес. 0, 11.2026): {fmt(sum(CAPEX.values()))} ₽")
    for s in SCEN:
        tr = traffic(s)
        l = [llm_cost(t["calc"], t["visits"]) for t in tr]
        print(f"  opex {s}: хостинг {HOSTING[s]} + почта {MAIL} + ОРД {ORD[s]} + YandexGPT мес. 1/6/12/24: "
              f"{l[0]:.0f}/{l[5]:.0f}/{l[11]:.0f}/{l[23]:.0f} ₽ (расчётов мес. 12: {tr[11]['calc']:.0f}); продление домена 600 ₽ в мес. 12 и 24")
    per_doc = LLM_TOK_DOC / 1000 * (0.20 + LLM_PRO_SHARE * 1.20)
    print(f"  YandexGPT: {per_doc:.2f} ₽ на извлечение (Lite 15 тыс. токенов + 20 % перезапросов в Pro), "
          f"× доля 223/615 {LLM_SHARE_223:.0%} × без кеша {LLM_CACHE:.0%}; чат {LLM_CHAT[0]:.0%} визитов × {LLM_CHAT[1]} токенов Lite; лимит {LLM_CAP} ₽/мес")

    # ---------------------------------------------------- 2. Доход на заявку по веткам
    print("\n== 2. Доход на форму (EV) по веткам, первая сделка, ₽")
    print("  ветка | сцен. | ставка А | EV формы | А′ доля форм | выдач/форму | ₽ на выдачу | LTV90 на выдачу | C3 (> 1 000 ₽)")
    for name, kw in (("B1·3", dict(branch="B1", n=3)), ("B1·2", dict(branch="B1", n=2)), ("B1·1", dict(branch="B1", n=1)),
                     ("B2", dict(branch="B2"))):
        for s in SCEN:
            p = params(s, **kw)
            ev, lv, dpl, sh = ev_lead(p)
            per = ev / dpl if dpl else 0
            print(f"  {name} | {s} | {p['a_rate']:.0%} | {ev:.0f} | {sh:.1%} | {dpl:.3f} | {per:.0f} | {per*p['ltv']:.0f} | "
                  f"{'PASS' if per > 1000 else 'FAIL'}")
            out.setdefault("ev", {})[f"{name}_{s}"] = dict(ev=ev, deals_per_lead=dpl, per_deal=per, share_ap=sh)
    print("  целевое действие Pampadu (base, B1·3): " + "; ".join(
        f"{a}: EV {ev_lead(params('base', 'B1', 3, a))[0]:.0f} ₽" for a in ACTION))

    # ---------------------------------------------------- 3. P&L сводно
    print("\n== 3. P&L 24 мес. (кассовый метод, выплаты партнёров с лагом 1 мес.), без теста Директа")
    print("  вариант | сцен. | поступл. 12 / 24 мес. | налог | взносы | opex | сбор 3 % | кэш мес. 12 | кэш мес. 24 | мин. кэш (мес.) | опер. плюс | окупаемость | объект налога")
    res_all = {}
    for vname, kw in VARIANTS.items():
        for s in SCEN:
            res = pnl(s, **kw)
            sm = summary(res)
            res_all[(vname, s)] = (res, sm)
            ch = ", ".join(f"{y}: {c}" for y, c in sorted(res["choice"].items()))
            print(f"  {vname} | {s} | {fmt(sm['rec12'])} / {fmt(sm['rec24'])} | {fmt(sm['tax24'])} | {fmt(sm['contrib24'])} | "
                  f"{fmt(sm['opex24'])} | {fmt(sm['levy24'])} | {fmt(sm['cash12'])} | {fmt(sm['cash24'])} | "
                  f"{fmt(sm['min_cash'])} ({sm['min_m']}) | {sm['op_plus'] or '—'} | {sm['payback'] or '—'} | {ch}")
            out.setdefault("pnl", {})[f"{vname}|{s}"] = sm

    # ---------------------------------------------------- 4. Помесячно
    for vname in ("B1 (АУСН 8 %, 3 партнёра услуг)", "B2s (УСН 6 %, все платформы, взносы на проект)"):
        for s in ("pess", "base"):
            res, sm = res_all[(vname, s)]
            print(f"\n== 4. Помесячно: {vname}, {s}")
            print("  мес. | период | форм | поступления | opex (в т. ч. LLM) | налог | взносы | сбор | опер. CF | кэш")
            for r in res["rows"]:
                print(f"  {r['m']:>2} | {r['period']} | {r['leads']:.1f} | {fmt(r['rec'])} | {fmt(r['opex'])} ({fmt(r['llm'])}) | "
                      f"{fmt(r['tax'])} | {fmt(r['contrib'])} | {fmt(r['levy'])} | {fmt(r['op'])} | {fmt(r['cash'])}")

    # ---------------------------------------------------- 5. АУСН: 8 % против Д−Р
    print("\n== 5. АУСН: «доходы» 8 % против «доходы − расходы» 20 % (мин. 3 %), B1·3, по годам, ₽")
    for s in SCEN:
        for lbl, d in (("без теста", None), ("тест CPC 150 (50 000 ₽)", (150, True)), ("тест CPC 350 (15 000 ₽)", (350, True))):
            res = pnl(s, "B1", 3, direct=d)
            line = "; ".join(f"{y}: доход {fmt(b['rec'])}, расх. {fmt(b['exp'])}, 8 % = {fmt(b['t8'])}, Д−Р = {fmt(b['tdr'])} → {res['choice'][y]}"
                             for y, b in sorted(res["by_year"].items()))
            print(f"  {s}, {lbl}: {line}")

    # ---------------------------------------------------- 6. Портфельный эффект взносов (B2 против B1)
    print("\n== 6. B2 против B1 на уровне ИП: другие доходы ИП D0 (₽/год) × доход X03d год 2 (мес. 13–24)")
    print("  Δ = чистый доход ИП при B2 (УСН 6 % на всё) − при B1 (АУСН 8 % на всё); «вклад X03d» — Δ минус эффект смены режима для D0 без X03d")
    for s in SCEN:
        d1 = res_all[("B1 (АУСН 8 %, 3 партнёра услуг)", s)][1]["rec_y2"]
        d2 = res_all[("B2m (УСН 6 %, взносы покрыты портфелем — предельно)", s)][1]["rec_y2"]
        print(f"  {s}: X03d год 2: B1 {fmt(d1)} ₽, B2 {fmt(d2)} ₽ (×{d2/d1 if d1 else 0:.2f})")
        for d0 in (0, 300_000, 600_000, 1_000_000, 2_000_000, 5_000_000):
            c = CONTRIB[2028]
            net1 = d0 + d1 - AUSN_INC * (d0 + d1)
            net2 = d0 + d2 - usn_load(d0 + d2, c)[0]
            switch_d0 = AUSN_INC * d0 - (usn_load(d0, c)[0] if d0 > 0 else 0.0)
            print(f"     D0 {fmt(d0):>9}: Δ ИП {kfmt(net2-net1)} тыс. ₽/год; эффект смены режима на D0 {kfmt(switch_d0)}; "
                  f"вклад X03d {kfmt(net2-net1-switch_d0)} тыс. ₽/год")
        out.setdefault("portfolio", {})[s] = dict(d1=d1, d2=d2)
    # точки безразличия
    print("  точка безразличия по налогу (только X03d, без D0): 0,08·D = взносы − ... → "
          f"{fmt((CONTRIB[2027] - 0.01 * CONTRIB_1PCT_FROM) / (AUSN_INC - 0.01))} ₽/год (взносы 2027)")

    # ---------------------------------------------------- 7. Безубыточность
    print("\n== 7. Безубыточность (операционная, мес. 12 base: opex без продления домена)")
    for s in ("pess", "base"):
        tr = traffic(s)
        opex = HOSTING[s] + MAIL + ORD[s] + llm_cost(tr[11]["calc"], tr[11]["visits"])
        for name, kw, contrib in (("B1·3", dict(branch="B1", n=3), 0), ("B2s", dict(branch="B2"), CONTRIB[2027]),
                                  ("B2m", dict(branch="B2"), 0)):
            p = params(s, **kw)
            ev, lv, dpl, _ = ev_lead(p)
            evl = ev * p["ltv"]
            if name == "B1·3":
                be = opex / (1 - AUSN_INC - (lv / ev if ev else 0))
            elif name == "B2s":
                be = opex + contrib / 12      # пока 6 % дохода < взносов, налог = 0, нагрузка = взносы
            else:
                be = opex / (1 - USN)
            print(f"  {s} {name}: opex {opex:.0f} ₽/мес → выручка ≥ {fmt(be)} ₽/мес = {be/evl:.1f} форм/мес "
                  f"(EV×LTV {evl:.0f} ₽) = {be/evl/(tr[11]['leads']/tr[11]['visits']):.0f} визитов/мес при CR мес. 12")

    # ---------------------------------------------------- 8. Тест Директа (опция)
    print("\n== 8. Тест Директа 50 000 ₽ (опция): CPC без НДС 150/350/600, правило бюджета 04-marketing §4.4")
    print("  ветка | CPC | бюджет по правилу | сцен. | форм | доход LTV90 | налог+сбор | чистый результат теста | на полном 50 000 ₽")
    for br, kw in (("B1·3", dict(branch="B1", n=3)), ("B2", dict(branch="B2"))):
        for cpc in M.CPC_SCEN:
            for s in SCEN:
                p = params(s, **kw)
                rate = AUSN_INC if br == "B1·3" else USN
                res = []
                for rule in (True, False):
                    fl = direct_flows(p, s, cpc, rule)
                    sp = sum(v[0] for v in fl.values())
                    rv = sum(v[1] for v in fl.values()) * p["ltv"]
                    lv = sum(v[2] for v in fl.values()) * p["ltv"]
                    ld = sum(v[3] for v in fl.values())
                    res.append((sp, rv, rv * rate + lv, rv - rv * rate - lv - sp, ld))
                a, b = res
                print(f"  {br} | {cpc} | {fmt(a[0])} | {s} | {a[4]:.1f} | {fmt(a[1])} | {fmt(a[2])} | {fmt(a[3])} | {fmt(b[3])}")
                out.setdefault("direct_test", {})[f"{br}|{cpc}|{s}"] = dict(spend=a[0], rev=a[1], net=a[3], net_full=b[3])
    print("  канал при CPC ≤ 70 ₽: кампания A (4 региона), 290 кликов/мес (ёмкость 04-marketing §4.5), base")
    for br, kw in (("B1·3", dict(branch="B1", n=3)), ("B2", dict(branch="B2"))):
        for act in ("issue", "approval", "qualified"):
            p = params("base", action=act, **kw)
            ev_a, lv_a, _, _ = ev_lead(p, 1.0, False)
            rate = AUSN_INC if br == "B1·3" else USN
            line = []
            for cpc in (50, 70, 100, 150, 240):
                clicks = 290
                cost = clicks * cpc * VAT
                rv = clicks * CR["base"] * ev_a * p["ltv"]
                net = rv * (1 - rate) - clicks * CR["base"] * lv_a * p["ltv"] - cost
                line.append(f"CPC {cpc}: {kfmt(net)}")
            be = CR["base"] * ev_a * p["ltv"] * (1 - rate) / VAT
            print(f"  {br}, действие {act}: EV формы A {ev_a:.0f} ₽; BE CPC {be:.0f} ₽ без НДС; чистыми, тыс. ₽/мес: " + "; ".join(line))
    for s in ("pess", "base"):
        for d in ((150, True), (350, True), (600, True)):
            for vname, kw in (("B1·3", dict(branch="B1", n=3)), ("B2s", dict(branch="B2", tax="usn"))):
                sm = summary(pnl(s, direct=d, **kw))
                print(f"  P&L {vname} {s} + тест CPC {d[0]}: кэш мес. 12 {fmt(sm['cash12'])}, мес. 24 {fmt(sm['cash24'])}, мин. {fmt(sm['min_cash'])} "
                      f"(мес. {sm['min_m']}), окупаемость {sm['payback'] or '—'}")
                out.setdefault("pnl_test", {})[f"{vname}|{s}|{d[0]}"] = sm

    # ---------------------------------------------------- 9. Чувствительность
    print("\n== 9. Чувствительность: кэш мес. 24, ₽ (остальное base)")
    base_b1 = summary(pnl("base", "B1", 3))["cash24"]
    base_b2 = summary(pnl("base", "B2", tax="usn"))["cash24"]
    base_b2m = summary(pnl("base", "B2", tax="usn", contrib_mode="marginal"))["cash24"]
    print(f"  база: B1·3 {fmt(base_b1)} | B2s {fmt(base_b2)} | B2m {fmt(base_b2m)}")
    sens = {
        "целевое действие Pampadu": [("action", a) for a in ACTION],
        "доля форм из 4 регионов БСПБ": [("region", x) for x in (0.15, 0.20, 0.25, 0.30, 0.35, 0.40)],
        "конверсия визит → форма (×)": [("conv", x) for x in (0.6, 0.8, 1.0, 1.25, 1.5)],
        "ставка партнёра режима А (B1)": [("a_rate_b1", x) for x in (0.10, 0.12, 0.15, 0.18)],
        "ставка платформ (B2)": [("a_rate_b2", x) for x in (0.20, 0.25, 0.30, 0.35)],
        "тренд спроса г/г": [("trend", x) for x in (-0.20, -0.10, 0.0, 0.10)],
        "партнёров с договором услуг (B1)": [("n", x) for x in (1, 2, 3)],
    }
    tornado = []
    for name, opts in sens.items():
        print(f"  {name}:")
        vals = []
        for key, x in opts:
            kw1, kw2 = dict(branch="B1", n=3), dict(branch="B2", tax="usn")
            skip1 = skip2 = False
            if key == "a_rate_b1":
                kw1["a_rate"] = x
                skip2 = True
            elif key == "a_rate_b2":
                kw2["a_rate"] = x
                skip1 = True
            elif key == "n":
                kw1["n"] = x
                skip2 = True
            else:
                kw1[key] = x
                kw2[key] = x
            c1 = summary(pnl("base", **kw1))["cash24"] if not skip1 else None
            c2 = summary(pnl("base", **kw2))["cash24"] if not skip2 else None
            c2m = summary(pnl("base", contrib_mode="marginal", **kw2))["cash24"] if not skip2 else None
            vals.append((x, c1, c2, c2m))
            print(f"     {x}: B1·3 {fmt(c1)} | B2s {fmt(c2)} | B2m {fmt(c2m)}")
        if vals[0][1] is not None:
            tornado.append(("B1·3", name, vals[0][0], vals[0][1] - base_b1, vals[-1][0], vals[-1][1] - base_b1))
        if vals[0][2] is not None:
            tornado.append(("B2s", name, vals[0][0], vals[0][2] - base_b2, vals[-1][0], vals[-1][2] - base_b2))
        out.setdefault("sens", {})[name] = vals
    # сценарий комиссии банка (pess/opt) при прочих base
    for lbl, fee in (("комиссия банка 5 600 (pess)", 5_600), ("комиссия банка 51 000 (opt)", 51_000)):
        old = M.REV["base"]["bank_fee"]
        M.REV["base"]["bank_fee"] = fee
        c1 = summary(pnl("base", "B1", 3))["cash24"]
        c2 = summary(pnl("base", "B2", tax="usn"))["cash24"]
        M.REV["base"]["bank_fee"] = old
        print(f"  {lbl}: B1·3 {fmt(c1)} | B2s {fmt(c2)}")
        tornado.append(("B1·3", lbl, fee, c1 - base_b1, fee, c1 - base_b1))
    print("  tornado (Δ кэша мес. 24 к base, тыс. ₽):")
    for br, name, x0, d0, x1, d1 in sorted(tornado, key=lambda t: -abs(t[5] - t[3])):
        print(f"     {br} | {name}: {x0} → {kfmt(d0)}; {x1} → {kfmt(d1)}")

    # что должно быть правдой: B2s ≥ B1·3 по кэшу мес. 24
    print("\n  что должно быть правдой (base):")
    for k in (1.0, 1.5, 2.0, 3.0, 4.0, 5.0):
        c1 = summary(pnl("base", "B1", 3, conv=k))["cash24"]
        c2 = summary(pnl("base", "B2", tax="usn", conv=k))["cash24"]
        print(f"     трафик/конверсия ×{k}: B1·3 {fmt(c1)} | B2s {fmt(c2)} | B2s − B1 {kfmt(c2-c1)}")

    # ---------------------------------------------------- 10. Стоп-правила: кэш на контрольных точках
    print("\n== 10. Контрольные точки: накопленные поступления и кэш, ₽")
    for vname in ("B1 (АУСН 8 %, 3 партнёра услуг)", "B1·1 (АУСН 8 %, только Pampadu) — K8 FAIL",
                  "B2s (УСН 6 %, все платформы, взносы на проект)"):
        for s in SCEN:
            sm = res_all[(vname, s)][1]
            print(f"  {vname} {s}: поступления к мес. 6 / 9 / 12: {fmt(sm['rec6'])} / {fmt(sm['rec9'])} / {fmt(sm['rec12'])}; "
                  f"кэш мес. 6 / 9 / 12 / 24: {fmt(sm['cash6'])} / {fmt(sm['cash9'])} / {fmt(sm['cash12'])} / {fmt(sm['cash24'])}")
    worst = summary(pnl("pess", "B1", 3, direct=(150, False)))
    print(f"  худший управляемый случай B1·3: pess + полный тест 50 000 ₽: мин. кэш {fmt(worst['min_cash'])}, кэш мес. 24 {fmt(worst['cash24'])}")
    worst2 = summary(pnl("pess", "B2", tax="usn", direct=(150, False)))
    print(f"  худший случай B2s: pess + полный тест 50 000 ₽: мин. кэш {fmt(worst2['min_cash'])}, кэш мес. 24 {fmt(worst2['cash24'])}")

    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
