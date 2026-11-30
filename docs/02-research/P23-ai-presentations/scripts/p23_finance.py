#!/usr/bin/env python3
"""P23 «Презентация под ключ» — финансовая модель (06-finance.md).

Запуск (из корня репозитория):
    python3 -I docs/02-research/P23-ai-presentations/scripts/p23_finance.py \
        > docs/02-research/P23-ai-presentations/data/p23_finance_output.txt

Только stdlib. Трафик SEO, воронка, CPC и план теста берутся из модели маркетолога
`p23_seo.py` (импорт: seo(), CAMPS, SEO_FUNNEL, TIERS, BRIEF_TO_PAY, FUNNEL_K, прогноз Директа).
Здесь заново считаются: переменные затраты (LLM, картинки, рендер, превью неплативших),
эквайринг, касса (ветка А: «Чеки ЮKassa» 1,22 % или облачная касса 1 500 ₽/мес — что дешевле),
возвраты, opex, Директ после теста, налог АУСН (8 % vs 20 %/мин. 3 %), кэш, время владельца.
Ветка Б (только компании по счёту, касса 0 ₽) — справочно (ADR-0021).

Календарь: мес. 0 = 11.2026 (capex, «день 0»), мес. 1 = 12.2026 (блог + волна 1 Директа), мес. 24 = 11.2028.
Деньги: выручка без НДС (АУСН), расходы — к оплате с НДС поставщика; Директ — касса с НДС 22 %.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import p23_seo as S  # noqa: E402  (модель маркетолога; main() не вызывается)

IDEA = HERE.parent
OUT_JSON = IDEA / "data/p23_finance_out.json"
SCEN = ("pess", "base", "opt")
H = 24
VAT = S.VAT

# ---------------------------------------------------------------- 1. Переменные затраты [оценка, 03-product §4.3]
# Токены на ОПЛАЧЕННЫЙ заказ (генерация + автопроверка + правки), тыс.: b2c «Учёба», mix (K1), b2b «Бизнес/Фирменный»
TOKENS_K = {"b2c": 60, "mix": 100, "b2b": 150}
TOKEN_PRICE = {"pess": 1.2, "base": 0.8, "opt": 0.4}       # ₽ / 1 000 токенов с НДС: YandexGPT 5.1 Pro 0,40 (Хабр) … 1,20 (03 §4.3)
IMAGES = {"b2c": 8, "mix": 10, "b2b": 12}                  # картинок YandexART на заказ (03 §4.3: 8–15)
IMG_PRICE = {"pess": 4.0, "base": 3.0, "opt": 2.0}         # ₽ за генерацию — НЕ проверено (03 §4.3: ≈2–4 ₽)
RENDER = {"pess": 10, "base": 5, "opt": 3}                 # ₽: LibreOffice → PDF/PNG в Serverless Containers + хранение 30 дн.
# Превью (структура + 2 слайда) для КАЖДОГО брифа, в т.ч. неплативших: ≈10 тыс. токенов (оглавление + первые N тыс. символов,
# асинхронный режим) + 2 картинки + рендер + 4 письма Postbox. Лимиты 03 §4.3: вход VK ID/Яндекс ID/e-mail, ≤ 3 превью/сутки.
PREVIEW_TOKENS_K = {"pess": 15, "base": 10, "opt": 6}
PREVIEW_IMG = 2
PREVIEW_OTHER = {"pess": 2.0, "base": 1.5, "opt": 1.0}     # рендер + письма
PREVIEWS_PER_BRIEF = {"pess": 1.5, "base": 1.25, "opt": 1.1}  # перегенерации и «бесплатный генератор» в рамках лимита
TOOL_COST_PER_K4_VISIT = 0.2                               # бесплатные инструменты K4: 10 % визитов × ≈2 ₽ (YandexGPT Lite)

ACQ = {"pess": 0.0342, "base": 0.028, "opt": 0.028}        # ЮKassa 2,8 % (yookassa.ru/fees); pess — +НДС 22 % по 05-legal §6.4
CHEKI = 0.0122                                              # «Чеки от ЮKassa»: 1 % + НДС (05-legal §6.3, ADR-0021)
CLOUD_KASSA = 1500                                          # облачная касса банка, ₽/мес (Точка, 05-legal §6.3)
SWITCH_TURNOVER = CLOUD_KASSA / CHEKI                       # ≈123 тыс. ₽/мес оборота по картам
REFUNDS = {"pess": 0.10, "base": 0.05, "opt": 0.03}         # доля выручки, возвращённая клиентам (03 §6.2: цель ≤ 5 %, стоп > 15 %)
INVOICE_SHARE = {"b2c": 0.0, "mix": 0.05, "b2b": 0.30}      # доля выручки тира, оплаченная по счёту (без эквайринга и кассы) [оценка]

# ---------------------------------------------------------------- 2. Время владельца (03-product §5)
OWNER_MIN = {"b2c": 4 + 2.75, "mix": 9.0, "b2b": 0.7 * 8 + 0.3 * 17.5 + 2.75}   # H1 + (H3+H4+H5 = 2,75 мин)
OWNER_MIN_SAMPLED = {"b2c": 0.2 * 4 + 2.75, "mix": 9.0 - 0.6 * 0.8 * 4, "b2b": OWNER_MIN["b2b"]}  # после 100 заказов
OWNER_HOURS_CAP = 30            # ч/мес — разумная нагрузка одного (03 §5: 200 заказов × 9 мин)
CHECKER_RUB_PER_HOUR = 1000     # самозанятый проверяющий сверх лимита владельца → метка «*» [оценка]

# ---------------------------------------------------------------- 3. Capex / opex (только внешние платежи, ADR-0017)
CAPEX = {  # мес. 0 (11.2026)
    "pess": {"Домен .ru (1 год)": 900, "Тайный покупатель: Kwork ×2 + Автор24 ×1 (03 §7.1)": 5000,
             "Токены и картинки на отладку конвейера и 20 демо-кейсов": 3000},
    "base": {"Домен .ru (1 год)": 400, "Тайный покупатель: Kwork ×2 + Автор24 ×1 (03 §7.1)": 3500,
             "Токены и картинки на отладку конвейера и 20 демо-кейсов": 2000},
    "opt": {"Домен .ru (1 год)": 300, "Тайный покупатель: Kwork ×2 + Автор24 ×1 (03 §7.1)": 2000,
            "Токены и картинки на отладку конвейера и 20 демо-кейсов": 1000},
}
HOSTING = {  # ₽/мес: Object Storage (сайт 560 стр. + файлы 30 дн.), Serverless Containers в простое, YDB serverless, логи
    "pess": (1000, 1500), "base": (600, 900), "opt": (400, 600)}  # (мес. 1–6, мес. 7+)
DOMAIN_RENEW = {"pess": 900, "base": 400, "opt": 300}       # мес. 12 и 24 (продление)

# ---------------------------------------------------------------- 4. Директ: тест (04 §4.5) и работа после теста
WAVES = {  # мес. → {кампания: касса, ₽}
    1: {"П1a": 8000, "П2": 4000, "П3": 2000, "Р1": 1000},
    3: {"П1a": 8000, "П1b": 5333, "П2": 2667, "П3": 1333, "V1": 2667, "Р1": 1333, "RES": 2000},
    4: {"П1a": 4000, "П1b": 2667, "П2": 1333, "П3": 667, "V1": 1333, "Р1": 667, "RES": 1000},
}
CAMP_KEY = {"П1a": "П1a Заказ strict", "П1b": "П1b Купить презентацию", "П2": "П2 Бизнес-поводы",
            "П3": "П3 Оформить (смешанный DIY)"}
CAMP_SEAS = {"П1a": "K1", "П1b": "K1b", "П2": "K2", "П3": "K1"}
ALWAYS_ON_FROM = 5             # апрель 2027: решение по тесту 20.03.2027 (04 §4.5)
RT_INCREMENTAL = 0.5           # ретаргетинг после теста: половина оплат случилась бы и без него [оценка, консервативно]


def cal(m):
    k = 11 - 1 + m          # мес. 0 = 11.2026
    return 2026 + k // 12, k % 12 + 1


def tier_unit(tier, s):
    """Чек, переменные затраты на заказ (без эквайринга/кассы/возвратов), доля по счёту."""
    chk, rep = S.TIERS[tier][s]
    llm = TOKENS_K[tier] * TOKEN_PRICE[s]
    img = IMAGES[tier] * IMG_PRICE[s]
    return {"check": chk, "rep": rep, "llm": llm, "img": img, "render": RENDER[s],
            "var_rub": llm + img + RENDER[s], "invoice": INVOICE_SHARE[tier]}


def preview_cost(s):
    one = PREVIEW_TOKENS_K[s] * TOKEN_PRICE[s] + PREVIEW_IMG * IMG_PRICE[s] + PREVIEW_OTHER[s]
    return one, one * PREVIEWS_PER_BRIEF[s]


def contrib_per_order(tier, s, kassa_pct=CHEKI):
    """Маржинальный доход заказа с повторами 90 дн. (до налога, без CAC и превью)."""
    u = tier_unit(tier, s)
    card = 1 - u["invoice"]
    rev = u["check"] * (1 + u["rep"])
    net = rev * (1 - REFUNDS[s])
    pay = rev * card * (ACQ[s] + kassa_pct)
    var = u["var_rub"] * (1 + u["rep"])
    return net - pay - var, rev


# ---------------------------------------------------------------- 5. Сборка помесячной модели
def build(s, branch="A", mult=None):
    """branch A — физлица + касса; B — только компании по счёту (справочно).
    mult — множители чувствительности: cpc, pay (бриф→оплата), check, seas_amp, refunds, seo, acq."""
    mult = mult or {}
    clusters, _ = S.core()
    edu0 = S.seasonality()
    amp = mult.get("seas_amp", 1.0)
    edu = {m: 1 + amp * (v - 1) for m, v in edu0.items()}
    seo_rows = S.seo(s, clusters, edu)
    rows = S.forecast_rows()
    col = S.CPC_COL[s]
    cpc = {k: S.group_cpc(rows, S.CAMPS[v]["phrases"], col)[0] * mult.get("cpc", 1.0) for k, v in CAMP_KEY.items()}
    cap_clicks = {k: S.group_cpc(rows, S.CAMPS[v]["phrases"], col)[1] for k, v in CAMP_KEY.items()}
    b2p = S.BRIEF_TO_PAY[s] * mult.get("pay", 1.0)
    chk_k = mult.get("check", 1.0)
    refunds = REFUNDS[s] * mult.get("refunds", 1.0)
    acq = mult.get("acq", ACQ[s])
    seo_k = mult.get("seo", 1.0)
    _, prev_cost = preview_cost(s)

    def unit(tier):
        u = tier_unit(tier, s)
        u["check"] *= chk_k
        if branch == "B":
            u["invoice"] = 1.0
        return u

    # Ветка Б: какие доли брифов остаются (только компании и ИП, готовые платить по счёту) [оценка]
    B_SHARE = {"K1": 0.40 * 0.6, "K1b": 0.10 * 0.6, "K2": 0.80 * 0.8, "K3": 0.0, "K4": 0.05 * 0.6, "K4b": 0.05 * 0.6,
               "K5": 0.05 * 0.6, "K6": 0.0, "K7": 0.05 * 0.6}
    B_CAMP = {"П1a": 0.40 * 0.6, "П1b": 0.10 * 0.6, "П2": 0.80 * 0.8, "П3": 0.10 * 0.6}

    new_orders = [dict() for _ in range(H + 1)]   # мес. → {tier: заказов}
    briefs = [0.0] * (H + 1)
    k4_visits = [0.0] * (H + 1)
    seo_orders = [0.0] * (H + 1)
    dir_orders = [0.0] * (H + 1)
    direct = [0.0] * (H + 1)
    always_on = {}

    def add(m, tier, n):
        if m <= H:
            new_orders[m][tier] = new_orders[m].get(tier, 0.0) + n

    # SEO
    for i, r in enumerate(seo_rows):
        m = i + 1
        for cl, v in r["by_cl"].items():
            v *= seo_k
            vb, tier = S.SEO_FUNNEL[cl]
            br = v * vb * S.FUNNEL_K[s]
            if branch == "B":
                br *= B_SHARE[cl]
                tier = "b2b"
            briefs[m] += br
            add(m, tier, br * b2p)
            seo_orders[m] += br * b2p
            if cl == "K4":
                k4_visits[m] += v

    # Директ: тест
    test_orders = 0.0
    test_briefs = 0.0
    for m, plan in WAVES.items():
        for g, cash in plan.items():
            if g in CAMP_KEY or g == "RES":
                gg = "П1a" if g == "RES" else g
                c = S.CAMPS[CAMP_KEY[gg]]
                n = cash / VAT / cpc[gg]
                br = n * c["brief"][s]
                tier = c["tier"]
                if branch == "B":
                    br *= B_CAMP[gg]
                    tier = "b2b"
                py = br * b2p
            elif g == "V1":
                n = cash / VAT / (S.VK_B2B["cpc"][s] * mult.get("cpc", 1.0))
                br = n * S.VK_B2B["brief"][s]
                py = br * S.VK_B2B["pay"][s] * mult.get("pay", 1.0)
                tier = "b2b"
            else:  # Р1 РСЯ-ретаргетинг (дожим брифов): как в 04 §4.5
                n = cash / VAT / (S.RSYA_RT["cpc"][s] * mult.get("cpc", 1.0))
                br = 0.0
                py = n * S.RSYA_RT["pay"][s] * mult.get("pay", 1.0)
                tier = "b2b" if branch == "B" else "mix"
                if branch == "B":
                    py *= 0.3
            briefs[m] += br
            add(m, tier, py)
            dir_orders[m] += py
            direct[m] += cash
            test_orders += py
            test_briefs += br

    # Директ после теста: только группы с положительным маржинальным доходом на клик (правило 04 §4.3 / 03 §8.3)
    for g in ("П1a", "П1b", "П2", "П3"):
        c = S.CAMPS[CAMP_KEY[g]]
        tier = "b2b" if branch == "B" else c["tier"]
        u = unit(tier)
        cr_b = c["brief"][s] * (B_CAMP[g] if branch == "B" else 1.0)
        cpo, _ = contrib_per_order_u(u, s, refunds, acq)
        per_click = cr_b * b2p * cpo - cr_b * prev_cost - cpc[g] * VAT
        always_on[g] = per_click
    rt_cpc = S.RSYA_RT["cpc"][s] * mult.get("cpc", 1.0)
    cpo_rt, _ = contrib_per_order_u(unit("b2b" if branch == "B" else "mix"), s, refunds, acq)
    rt_per_click = S.RSYA_RT["pay"][s] * mult.get("pay", 1.0) * RT_INCREMENTAL * cpo_rt - rt_cpc * VAT
    always_on["Р1"] = rt_per_click
    for m in range(ALWAYS_ON_FROM, H + 1):
        mon = cal(m)[1]
        tf = (1 + S.TREND[s]) ** ((m - 1) / 12)
        for g in ("П1a", "П1b", "П2", "П3"):
            if always_on[g] <= 0:
                continue
            c = S.CAMPS[CAMP_KEY[g]]
            n = cap_clicks[g] * S.season_for(CAMP_SEAS[g], mon, edu) * tf
            br = n * c["brief"][s] * (B_CAMP[g] if branch == "B" else 1.0)
            tier = "b2b" if branch == "B" else c["tier"]
            add(m, tier, br * b2p)
            briefs[m] += br
            dir_orders[m] += br * b2p
            direct[m] += n * cpc[g] * VAT
        if always_on["Р1"] > 0:
            nonpay = briefs[m - 1] * (1 - b2p)  # аудитория: брифы прошлого месяца без оплаты, ≈1 клик на человека
            py = nonpay * S.RSYA_RT["pay"][s] * mult.get("pay", 1.0) * RT_INCREMENTAL
            add(m, "b2b" if branch == "B" else "mix", py)
            dir_orders[m] += py
            direct[m] += nonpay * rt_cpc * VAT

    # Повторы за 90 дней: доля rep от новых заказов, равными долями в мес. +1, +2, +3
    orders = [dict() for _ in range(H + 1)]
    for m in range(1, H + 1):
        for tier, n in new_orders[m].items():
            orders[m][tier] = orders[m].get(tier, 0.0) + n
            rep = tier_unit(tier, s)["rep"]
            for d in (1, 2, 3):
                if m + d <= H:
                    orders[m + d][tier] = orders[m + d].get(tier, 0.0) + n * rep / 3

    # Помесячный P&L
    capex = sum(CAPEX[s].values())
    out = []
    cum_orders = 0.0
    kassa_mode = "A"
    over = 0
    for m in range(0, H + 1):
        y, mon = cal(m)
        row = {"m": m, "period": f"{y}-{mon:02d}", "year": y}
        if m == 0:
            row.update(dict(orders=0, new=0, rev=0, refunds=0, var=0, preview=0, acq=0, kassa=0, hosting=0,
                            capex=capex, direct=0, checker=0, owner_h=0, card=0, briefs=0, seo_orders=0, dir_orders=0,
                            kassa_mode="—"))
            out.append(row)
            continue
        rev = var = card = 0.0
        owner_min = 0.0
        n_tot = 0.0
        for tier, n in orders[m].items():
            u = unit(tier)
            rv = n * u["check"]
            rev += rv
            var += n * u["var_rub"]
            card += rv * (1 - u["invoice"])
            mins = OWNER_MIN_SAMPLED[tier] if cum_orders >= 100 else OWNER_MIN[tier]
            owner_min += n * mins
            n_tot += n
        cum_orders += n_tot
        ref = rev * refunds
        acq_r = card * acq
        # касса: «Чеки» 1,22 %, переход на облачную кассу после 2 мес. подряд > 123 тыс. ₽ (договор — до конца горизонта)
        if branch == "B":
            kassa = 0.0
            kassa_mode = "0 (по счёту)"
        else:
            if kassa_mode == "A":
                over = over + 1 if card > SWITCH_TURNOVER else 0
                kassa = card * CHEKI
                if over >= 2:
                    kassa_mode = "B"
            else:
                kassa = CLOUD_KASSA
        prev = briefs[m] * prev_cost + k4_visits[m] * TOOL_COST_PER_K4_VISIT
        host = HOSTING[s][0] if m <= 6 else HOSTING[s][1]
        if m in (12, 24):
            host += DOMAIN_RENEW[s]
        owner_h = owner_min / 60
        checker = max(0.0, owner_h - OWNER_HOURS_CAP) * CHECKER_RUB_PER_HOUR
        row.update(dict(orders=n_tot, new=sum(new_orders[m].values()), rev=rev, refunds=ref, var=var, preview=prev,
                        acq=acq_r, kassa=kassa, hosting=host, capex=0, direct=direct[m], checker=checker,
                        owner_h=owner_h, card=card, briefs=briefs[m], seo_orders=seo_orders[m],
                        dir_orders=dir_orders[m], kassa_mode=kassa_mode))
        out.append(row)

    # Налоги АУСН: «доходы» 8 % и «доходы − расходы» 20 % (мин. 3 %), нарастающим итогом в календарном году
    for obj in ("inc", "dr"):
        cum = {}
        for r in out:
            inc = r["rev"] - r["refunds"]
            exp = (r["var"] + r["preview"] + r["acq"] + r["kassa"] + r["hosting"] + r["capex"] + r["direct"]
                   + r["checker"])
            ci, ce, paid = cum.get(r["year"], (0.0, 0.0, 0.0))
            ci += inc
            ce += exp
            due = 0.08 * ci if obj == "inc" else max(0.20 * (ci - ce), 0.03 * ci)
            r[f"tax_{obj}"] = due - paid
            cum[r["year"]] = (ci, ce, due)
    for r in out:
        r["opex_total"] = r["var"] + r["preview"] + r["acq"] + r["kassa"] + r["hosting"] + r["checker"]
        r["pretax"] = r["rev"] - r["refunds"] - r["opex_total"] - r["direct"] - r["capex"]
        r["op_ex_capex"] = r["rev"] - r["refunds"] - r["opex_total"] - r["direct"]
    return {"rows": out, "cpc": cpc, "cap_clicks": cap_clicks, "always_on": always_on, "test_orders": test_orders,
            "test_briefs": test_briefs, "capex": capex, "b2p": b2p}


def contrib_per_order_u(u, s, refunds, acq):
    card = 1 - u["invoice"]
    rev = u["check"] * (1 + u["rep"])
    net = rev * (1 - refunds)
    pay = rev * card * (acq + CHEKI)
    var = u["var_rub"] * (1 + u["rep"])
    return net - pay - var, rev


def summarize(res, obj):
    rows = res["rows"]
    cash = 0.0
    cums = []
    mincash = 0.0
    be = None
    be3 = None
    payback = None
    for r in rows:
        net = r["pretax"] - r[f"tax_{obj}"]
        r[f"net_{obj}"] = net
        cash += net
        cums.append(cash)
        mincash = min(mincash, cash)
        if r["m"] >= 1 and be is None and r["op_ex_capex"] - r[f"tax_{obj}"] > 0:
            be = r["m"]
    for i in range(1, len(rows)):
        if all(rows[j]["op_ex_capex"] - rows[j][f"tax_{obj}"] > 0 for j in range(i, min(i + 3, len(rows)))):
            be3 = rows[i]["m"]
            break
    neg = False
    for r, c in zip(rows, cums):
        if c < 0:
            neg = True
            payback = None
        elif neg and payback is None:
            payback = r["m"]
    return {"cum": cums, "min": mincash, "be": be, "be3": be3, "payback": payback,
            "cash12": cums[12], "cash24": cums[24]}


def fmt(x, d=0):
    if x is None:
        return "—"
    s = f"{x:,.{d}f}".replace(",", " ")
    return s.replace(".", ",") if d else s


def main():
    out = []
    p = out.append
    J = {}

    p("== 1. Переменные затраты на оплаченный заказ (без повторов), ₽")
    for s in SCEN:
        one, per_brief = preview_cost(s)
        p(f"  {s}: превью {one:.1f} ₽ × {PREVIEWS_PER_BRIEF[s]} на бриф = {per_brief:.1f} ₽/бриф;"
          f" на оплату при бриф→оплата {S.BRIEF_TO_PAY[s]:.0%}: {per_brief / S.BRIEF_TO_PAY[s]:.0f} ₽")
        for tier in ("b2c", "mix", "b2b"):
            u = tier_unit(tier, s)
            card = 1 - u["invoice"]
            acq = u["check"] * card * ACQ[s]
            kas = u["check"] * card * CHEKI
            ref = u["check"] * REFUNDS[s]
            tot = u["var_rub"] + acq + kas + ref + per_brief / S.BRIEF_TO_PAY[s]
            cpo, ltv = contrib_per_order(tier, s)
            p(f"    {tier}: чек {fmt(u['check'])} | LLM {u['llm']:.0f} + картинки {u['img']:.0f} + рендер {u['render']}"
              f" = {u['var_rub']:.0f} | эквайринг {acq:.0f} | касса {kas:.0f} | возвраты {ref:.0f} | превью {per_brief / S.BRIEF_TO_PAY[s]:.0f}"
              f" | ИТОГО {tot:.0f} ({tot / u['check']:.1%}) → маржа {1 - tot / u['check']:.1%};"
              f" LTV90 {fmt(ltv)}, маржинальный LTV90 без превью {fmt(cpo)} ({cpo / ltv:.1%})")

    p("\n== 2. Capex (мес. 0 = 11.2026) и фиксированный opex, ₽")
    for s in SCEN:
        p(f"  {s}: capex {fmt(sum(CAPEX[s].values()))} = " + "; ".join(f"{k} {fmt(v)}" for k, v in CAPEX[s].items())
          + f" | хостинг {HOSTING[s][0]}/{HOSTING[s][1]} ₽/мес (мес. 1–6 / 7+) | домен {DOMAIN_RENEW[s]} ₽ в мес. 12, 24")

    R = {}
    for br in ("A", "B"):
        for s in SCEN:
            R[(br, s)] = build(s, br)
    p("\n== 3. Директ: CPC (без НДС), ёмкость, маржинальный доход на клик (ветка А) → работа после теста")
    for s in SCEN:
        r = R[("A", s)]
        p(f"  {s}: " + "; ".join(f"{g} CPC {r['cpc'][g]:.1f} ₽, {fmt(r['cap_clicks'][g])} кл./мес, на клик {r['always_on'][g]:+.1f} ₽"
                                  for g in ("П1a", "П1b", "П2", "П3"))
          + f"; Р1 РСЯ-рт на клик {r['always_on']['Р1']:+.1f} ₽ → после теста включены: "
          + (", ".join(g for g, v in r["always_on"].items() if v > 0) or "ничего (только SEO)"))
        p(f"     тест 50 000 ₽: брифов {r['test_briefs']:.0f}, оплат {r['test_orders']:.1f}, CAC {fmt(50000 / r['test_orders'])} ₽")

    for br in ("A", "B"):
        title = "ВЕТКА А — физлица + касса (основная, ADR-0021)" if br == "A" else "ВЕТКА Б — только компании по счёту (справочно)"
        p(f"\n== 4{br}. {title}: P&L по месяцам, ₽ (АУСН «доходы» 8 %)")
        for s in SCEN:
            res = R[(br, s)]
            sm = {o: summarize(res, o) for o in ("inc", "dr")}
            rows = res["rows"]
            p(f"  --- {s} ---")
            p("  мес | период | заказы (SEO/Дир.) | выручка | возвр. | перем.+превью | эквайр. | касса | хост. | Директ"
              " | налог 8 % | чистый | кэш | ч влад.")
            for r in rows:
                if r["m"] in (0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 15, 18, 20, 21, 24) or s == "base":
                    p(f"  {r['m']:>3} | {r['period']} | {r['orders']:.1f} ({r['seo_orders']:.1f}/{r['dir_orders']:.1f})"
                      f" | {fmt(r['rev'])} | {fmt(r['refunds'])} | {fmt(r['var'] + r['preview'])} | {fmt(r['acq'])}"
                      f" | {fmt(r['kassa'])}{'' if r['kassa_mode'] in ('A', '—', '0 (по счёту)') else '*'} | {fmt(r['hosting'] + r['capex'])}"
                      f" | {fmt(r['direct'])} | {fmt(r['tax_inc'])} | {fmt(r['net_inc'])} | {fmt(sm['inc']['cum'][r['m']])}"
                      f" | {r['owner_h']:.1f}")
            y1 = rows[1:13]
            y2 = rows[13:25]
            for lab, rr in (("год 1 (12.2026–11.2027)", y1), ("год 2 (12.2027–11.2028)", y2)):
                rev = sum(r["rev"] for r in rr)
                p(f"  {lab}: заказов {sum(r['orders'] for r in rr):.0f}, выручка {fmt(rev)}, возвраты {fmt(sum(r['refunds'] for r in rr))},"
                  f" переменные+превью {fmt(sum(r['var'] + r['preview'] for r in rr))}, эквайринг {fmt(sum(r['acq'] for r in rr))},"
                  f" касса {fmt(sum(r['kassa'] for r in rr))}, хостинг {fmt(sum(r['hosting'] for r in rr))},"
                  f" Директ {fmt(sum(r['direct'] for r in rr))}, проверяющий «*» {fmt(sum(r['checker'] for r in rr))},"
                  f" налог 8 % {fmt(sum(r['tax_inc'] for r in rr))}, налог 20 % {fmt(sum(r['tax_dr'] for r in rr))}")
            for o, nm in (("inc", "8 %"), ("dr", "20 %/3 %")):
                q = sm[o]
                p(f"  ИТОГ {s} [{nm}]: кэш мес. 12 {fmt(q['cash12'])}, мес. 24 {fmt(q['cash24'])}, мин. кэш {fmt(q['min'])},"
                  f" первый опер. плюс мес. {q['be']}, устойчиво (3 мес. подряд) с мес. {q['be3']}, окупаемость мес. {q['payback']}")
            mx = max(rows[1:], key=lambda r: r["orders"])
            p(f"  пик заказов: мес. {mx['m']} ({mx['period']}) {mx['orders']:.0f} заказов, владелец {mx['owner_h']:.1f} ч;"
              f" мес. > 30 ч владельца: {[r['m'] for r in rows if r['owner_h'] > OWNER_HOURS_CAP] or 'нет'};"
              f" > 200 заказов: {[r['m'] for r in rows if r['orders'] > 200] or 'нет'}; режим кассы на мес. 24: {rows[24]['kassa_mode']}")
            J[f"{br}_{s}"] = {"summary": sm, "rows": rows}

    # ---- Налоговый выбор по календарным годам
    p("\n== 5. АУСН: «доходы» 8 % vs «доходы − расходы» 20 % (мин. 3 %), по календарным годам, ветка А")
    for s in SCEN:
        rows = R[("A", s)]["rows"]
        for y in (2026, 2027, 2028):
            rr = [r for r in rows if r["year"] == y]
            inc = sum(r["rev"] - r["refunds"] for r in rr)
            exp = sum(r["opex_total"] + r["direct"] + r["capex"] for r in rr)
            t8 = 0.08 * inc
            t20 = max(0.2 * (inc - exp), 0.03 * inc)
            p(f"  {s} {y}: доход {fmt(inc)}, расходы {fmt(exp)} ({exp / inc if inc else 0:.0%}), 8 % = {fmt(t8)}, 20 %/3 % = {fmt(t20)}"
              f" → {'Д−Р' if t20 < t8 else 'доходы'} (выгода {fmt(abs(t8 - t20))})")

    # ---- Тест Директа: только тестовые месяцы
    p("\n== 6. Тест Директа 50 000 ₽ (ветка А): оплаты, CAC, выручка LTV90, маржинальный результат теста")
    for s in SCEN:
        res = R[("A", s)]
        tests = res["test_orders"]
        cpo_mix, ltv_mix = contrib_per_order("mix", s)
        p(f"  {s}: оплат {tests:.1f}, CAC {fmt(50000 / tests)} ₽, выручка LTV90 ≈ {fmt(tests * ltv_mix)} ₽,"
          f" маржинальный доход ≈ {fmt(tests * cpo_mix - res['test_briefs'] * preview_cost(s)[1])} ₽ → результат теста"
          f" {fmt(tests * cpo_mix - res['test_briefs'] * preview_cost(s)[1] - 50000)} ₽ (до налога)")

    # ---- Чувствительность (ветка А, base)
    p("\n== 7. Чувствительность (ветка А, base, АУСН 8 %): кэш мес. 12 / мес. 24, мин. кэш, окупаемость")
    base = summarize(build("base", "A"), "inc")
    p(f"  base: {fmt(base['cash12'])} / {fmt(base['cash24'])}, мин. {fmt(base['min'])}, окупаемость мес. {base['payback']}")
    SENS = [
        ("CPC Директа ×0,7", {"cpc": 0.7}), ("CPC Директа ×1,3", {"cpc": 1.3}), ("CPC Директа ×1,6 (≈88 ₽ ядро)", {"cpc": 1.6}),
        ("бриф→оплата 6 % (×0,6)", {"pay": 0.6}), ("бриф→оплата 8 % (×0,8)", {"pay": 0.8}),
        ("бриф→оплата 12,5 % (×1,25)", {"pay": 1.25}), ("бриф→оплата 15 % (×1,5)", {"pay": 1.5}),
        ("средний чек ×0,85", {"check": 0.85}), ("средний чек ×1,15", {"check": 1.15}),
        ("сезонность без провала (амплитуда 0)", {"seas_amp": 0.0}), ("сезонность ×1,3 амплитуды", {"seas_amp": 1.3}),
        ("возвраты 10 %", {"refunds": 2.0}), ("возвраты 15 % (стоп-порог)", {"refunds": 3.0}),
        ("SEO-трафик ×0,5", {"seo": 0.5}), ("SEO-трафик ×1,5", {"seo": 1.5}),
        ("эквайринг 3,42 % (+НДС)", {"acq": 0.0342}),
    ]
    J["sens"] = {}
    for name, mu in SENS:
        q = summarize(build("base", "A", mu), "inc")
        r = build("base", "A", mu)
        on = ", ".join(g for g, v in r["always_on"].items() if v > 0) or "—"
        d12 = fmt(q['cash12'] - base['cash12'])
        d24 = fmt(q['cash24'] - base['cash24'])
        p(f"  {name}: кэш мес. 12 {fmt(q['cash12'])} (Δ {d12}), мес. 24 {fmt(q['cash24'])} (Δ {d24}),"
          f" мин. {fmt(q['min'])}, окупаемость мес. {q['payback']}; Директ после теста: {on}")
        J["sens"][name] = q
    # Сетка: бриф→оплата × CPC
    p("  Сетка кэша мес. 24 (тыс. ₽): строки — бриф→оплата, столбцы — CPC ×")
    cm = (0.7, 1.0, 1.3, 1.6)
    p("    b2p \\ CPC | " + " | ".join(f"×{c}" for c in cm))
    for pm in (0.6, 0.8, 1.0, 1.25, 1.5):
        p(f"    {S.BRIEF_TO_PAY['base'] * pm:.1%} | " + " | ".join(
            f"{summarize(build('base', 'A', {'cpc': c, 'pay': pm}), 'inc')['cash24'] / 1000:.0f}" for c in cm))

    # ---- Что должно быть правдой: пороги, при которых base-ветка А выходит в 0 к мес. 24 / окупается за 12 мес.
    p("\n== 7b. Что должно быть правдой (ветка А, остальное — base)")

    def solve(key, target):
        lo, hi = 0.05, 3.0
        for _ in range(40):
            mid = (lo + hi) / 2
            q = summarize(build("base", "A", {key: mid}), "inc")
            ok = (q["cash24"] >= 0) if target == "cash24" else (q["payback"] is not None and q["payback"] <= 12 and q["cum"][12] >= 0)
            if ok:
                hi = mid
            else:
                lo = mid
        return hi
    for key, nm, basev in (("pay", "бриф→оплата", S.BRIEF_TO_PAY["base"]), ("seo", "SEO-трафик (× к прогнозу 04)", 1.0),
                           ("check", "средний чек (× к 03)", 1.0)):
        a = solve(key, "cash24")
        b = solve(key, "pb12")
        p(f"  {nm}: кэш мес. 24 ≥ 0 при ×{a:.2f} ({basev * a:.3g}); окупаемость ≤ 12 мес. при ×{b:.2f} ({basev * b:.3g})")
    p("  Предельный CAC платного канала (маржинальный LTV90 − превью на оплату), ₽:")
    for s in SCEN:
        _, pb = preview_cost(s)
        p(f"    {s}: " + "; ".join(f"{t} {fmt(contrib_per_order(t, s)[0] - pb / S.BRIEF_TO_PAY[s])}" for t in ("b2c", "mix", "b2b")))
    p("  Операционная безубыточность (фикс. opex / маржинальный доход заказа mix без повторов), заказов/мес:")
    for s in SCEN:
        u = tier_unit("mix", s)
        _, pb = preview_cost(s)
        c1 = u["check"] * (1 - REFUNDS[s]) - u["check"] * (ACQ[s] + CHEKI) - u["var_rub"] - pb / S.BRIEF_TO_PAY[s]
        p(f"    {s}: хостинг {HOSTING[s][1]} ₽ / {c1:.0f} ₽ = {HOSTING[s][1] / c1:.2f} заказа; с облачной кассой"
          f" {(HOSTING[s][1] + CLOUD_KASSA) / c1:.2f}")

    # ---- Директ без теста / только SEO (для стоп-правил)
    p("\n== 8. Контрольные точки кэша (ветка А, АУСН 8 %), ₽")
    for s in SCEN:
        q = summarize(R[("A", s)], "inc")
        p(f"  {s}: " + "; ".join(f"мес. {m} ({R[('A', s)]['rows'][m]['period']}) {fmt(q['cum'][m])}" for m in (1, 4, 6, 8, 11, 12, 18, 24)))
    # накопленные SEO-брифы и оплаты к контрольным точкам
    for s in SCEN:
        rows = R[("A", s)]["rows"]
        p(f"  {s}: SEO-оплат накоплено к мес. 4 / 6 / 11: {sum(r['seo_orders'] for r in rows[1:5]):.0f} /"
          f" {sum(r['seo_orders'] for r in rows[1:7]):.0f} / {sum(r['seo_orders'] for r in rows[1:12]):.0f};"
          f" выручка мес. 6 / 11 / 12: {fmt(rows[6]['rev'])} / {fmt(rows[11]['rev'])} / {fmt(rows[12]['rev'])};"
          f" брифов к мес. 4: {sum(r['briefs'] for r in rows[1:5]):.0f}")

    print("\n".join(out))
    OUT_JSON.write_text(json.dumps(J, ensure_ascii=False, default=float, indent=1)[:2_000_000], encoding="utf-8")


if __name__ == "__main__":
    main()
