#!/usr/bin/env python3
"""P23 «Презентация под ключ» — количественный анализ (07-quant.md).

Запуск из корня репозитория (только stdlib, ≈2–4 мин):
    python3 -I docs/02-research/P23-ai-presentations/scripts/p23_quant.py \
        > docs/02-research/P23-ai-presentations/data/p23_quant_output.txt
    (быстрый прогон: аргумент --n 4000)

Модели команды НЕ переписываются: трафик, кластеры, сезонность, воронка, CPC и план теста берутся из
`p23_seo.py` (маркетолог), себестоимость, превью, эквайринг, касса, возвраты, opex, Директ после теста,
налог и время владельца — из `p23_finance.py` (финансист). Здесь:
  A. Сверка движка с моделями команды (Δ = 0), структура брифов и оплат, поправки к base по одной.
  B. Монте-Карло (целые клиенты: брифы — Пуассон, оплаты — бином), P(окупаемость ≤ 6/12/24), кэш мес. 24,
     P(кэш < 0), P(«*»), варианты стоп-правил.
  C. Tornado и ранговые доли дисперсии.
  D. Мощность теста 50 000 ₽, байесовская оценка бриф → оплата, ложные срабатывания стоп-правил.
  E. Скоринг K1–K7.
Мес. 0 = 11.2026 (capex), мес. 1 = 12.2026, мес. 24 = 11.2028. Кэш — нарастающим итогом после АУСН 8 %.
"""
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import p23_seo as S       # noqa: E402
import p23_finance as F   # noqa: E402

H = 24
VAT = S.VAT
TIERS = ("b2c", "mix", "b2b")
CL = list(S.SEO_FUNNEL.keys())
FREE = ("K4", "K4b", "K5", "K6", "K7")
TOOL_SERP = ("K4", "K4b", "K5")
GROUPS = ("П1a", "П1b", "П2", "П3")
SEED = 2026

N_MC = 20000
for i, a in enumerate(sys.argv):
    if a == "--n":
        N_MC = int(sys.argv[i + 1])


def fmt(x, d=0):
    if x is None:
        return "—"
    s = f"{x:,.{d}f}".replace(",", " ")
    return s.replace(".", ",") if d else s


def pct(x, d=0):
    return f"{100 * x:.{d}f} %".replace(".", ",")


# ============================================================ 0. Данные команды (один раз)
CLUSTERS, _ = S.core()
EDU0 = S.seasonality()
FROWS = S.forecast_rows()
CPC_BASE = {s: {g: S.group_cpc(FROWS, S.CAMPS[F.CAMP_KEY[g]]["phrases"], S.CPC_COL[s])[0] for g in GROUPS}
            for s in ("pess", "base", "opt")}
CAPCL = {s: {g: S.group_cpc(FROWS, S.CAMPS[F.CAMP_KEY[g]]["phrases"], S.CPC_COL[s])[1] for g in GROUPS}
         for s in ("pess", "base", "opt")}

# «Сырые» визиты C9 (страницы × ставка по возрасту × коэфф. инструмента), без T, нулевых кликов, сезонности
RAW = {}
for cl in CL:
    arr = [0.0] * (H + 1)
    for m in range(1, H + 1):
        v = 0.0
        for w, n, k in S.cohorts(cl):
            if m >= w:
                v += n * S.interp(S.RATE_BASE, m - w + 1) * k
        arr[m] = v
    RAW[cl] = arr
MON = {m: S.cal(m)[1] for m in range(1, H + 1)}


def traffic(T=1.0, cap=0.15, zcs=0.0, trend=0.092, amp=1.0, g_tool=1.0):
    """Повтор S.seo() для base/pess-формы ставки (T = множитель ставки C9; pess = 0,7)."""
    edu = {m: 1 + amp * (v - 1) for m, v in EDU0.items()}
    out = {cl: [0.0] * (H + 1) for cl in CL}
    for m in range(1, H + 1):
        mon = MON[m]
        tf = (1 + trend) ** ((m - 1) / 12)
        for cl in CL:
            si = 1 + S.SEAS_WEIGHT.get(cl, 1.0) * (edu[mon] - 1)
            zc = min(max(S.ZC[cl] + zcs, 0.0), 0.9)
            v = RAW[cl][m] * T * (g_tool if cl in TOOL_SERP else 1.0) * (1 - zc) / (1 - S.BENCH_ZC) * si * tf
            c = cap * CLUSTERS[cl]["demand"] * S.CTR_ORG * (1 - zc) * si * tf / S.YANDEX_SHARE
            out[cl][m] = min(v, c)
    return out, edu


# ============================================================ 1. Параметры мира
def team_params(s):
    """Параметры, при которых движок обязан совпасть с p23_finance.build(s, 'A')."""
    shape = {"pess": dict(T=0.7, cap=0.10, zcs=0.10, trend=0.0), "base": dict(T=1.0, cap=0.15, zcs=0.0, trend=0.092)}[s]
    one = F.preview_cost(s)[1]
    return dict(
        s=s, **shape, amp=1.0, g_tool=1.0, vb=S.FUNNEL_K[s], p=S.BRIEF_TO_PAY[s],
        f={cl: 1.0 for cl in CL}, f_buy=1.0, f_p2=1.0, f_p3=1.0,
        chk={t: 1.0 for t in TIERS}, rep=1.0, refunds=F.REFUNDS[s], acq=F.ACQ[s], prev=one,
        cpc=1.0, cb=1.0, rt_test=1.0, rt_after=F.RT_INCREMENTAL,
        giga_m=None, giga={t: 1.0 for t in TIERS}, mod_block=False, trend_direct=S.TREND[s],
    )


def tier_cost(t, s):
    u = F.tier_unit(t, s)
    return u["var_rub"], u["invoice"], u["check"], u["rep"]


# ============================================================ 2. Движок (детерминированный = ожидания, стохастический = целые клиенты)
class RNG:
    def __init__(self, seed):
        self.r = random.Random(seed)

    def pois(self, lam):
        if lam <= 0:
            return 0
        if lam < 40:
            L, k, p = math.exp(-lam), 0, 1.0
            while True:
                p *= self.r.random()
                if p <= L:
                    return k
                k += 1
        return max(0, int(round(self.r.gauss(lam, math.sqrt(lam)))))

    def binom(self, n, p):
        if n <= 0 or p <= 0:
            return 0
        if p >= 1:
            return n
        if n <= 40:
            rr = self.r.random
            return sum(1 for _ in range(n) if rr() < p)
        mu, sd = n * p, math.sqrt(n * p * (1 - p))
        if mu < 15:
            return min(n, self.pois(mu))
        return min(n, max(0, int(round(self.r.gauss(mu, sd)))))


def new_stream():
    return {"ord": [[0.0, 0.0, 0.0] for _ in range(H + 1)], "new": [[0.0, 0.0, 0.0] for _ in range(H + 1)],
            "briefs": [0.0] * (H + 1), "k4v": [0.0] * (H + 1), "spend": [0.0] * (H + 1),
            "paid": [0.0] * (H + 1)}


TI = {"b2c": 0, "mix": 1, "b2b": 2}


def simulate(P, rng=None, oracle=True):
    """Возвращает потоки: SEO, тест (волна 1 / волны 2–3), Директ после теста по группам и Р1, + наблюдения теста.
    rng=None → ожидания (как у команды). oracle=True → правило Директа после теста на истинных параметрах (как у
    финансиста); False → по оценкам теста (Jeffreys) и с ежемесячным контролем CAC за 2 мес."""
    s = P["s"]
    vis, edu = traffic(P["T"], P["cap"], P["zcs"], P["trend"], P["amp"], P["g_tool"])
    det = rng is None
    po = (lambda x: x) if det else rng.pois
    bi = (lambda n, p: n * p) if det else rng.binom
    st = {k: new_stream() for k in ("seo", "w1", "w23", "П1a", "П1b", "П2", "П3", "Р1")}
    rep = {t: tier_cost(t, s)[3] * P["rep"] for t in TIERS}
    gm = P["giga_m"]

    def gmult(t, m):
        return P["giga"][t] if (gm is not None and m >= gm) else 1.0

    def add(stream, m, tier, n):
        """n новых оплат → заказы месяца + повторы за 90 дней (равными долями в мес. +1..+3)."""
        i = TI[tier]
        stream["new"][m][i] += n
        stream["ord"][m][i] += n
        stream["paid"][m] += n
        for d in (1, 2, 3):
            if m + d <= H:
                stream["ord"][m + d][i] += (n * rep[tier] / 3) if det else rng.pois(n * rep[tier] / 3)

    obs = {"seo_br_1_4": 0, "seo_pd_1_4": 0, "seo_br_1": 0, "seo_pd_1": 0}
    # --- SEO
    for m in range(1, H + 1):
        for cl in CL:
            v = vis[cl][m]
            vb, tier = S.SEO_FUNNEL[cl]
            lam = v * vb * P["vb"] * (P["f_buy"] if cl == "K1b" else 1.0)
            br = po(lam)
            p = min(P["p"] * P["f"][cl] * gmult(tier, m), 0.95)
            pd = bi(br, p)
            st["seo"]["briefs"][m] += br
            add(st["seo"], m, tier, pd)
            if cl == "K4":
                st["seo"]["k4v"][m] += v
            if m <= 4:
                obs["seo_br_1_4"] += br
                obs["seo_pd_1_4"] += pd
            if m == 1:
                obs["seo_br_1"] += br
                obs["seo_pd_1"] += pd
    # --- Директ: тест (WAVES финансиста)
    cpc = {g: CPC_BASE[s][g] * P["cpc"] for g in GROUPS}
    test = {g: {"cl": 0.0, "br": 0, "pd": 0, "cash": 0.0} for g in list(GROUPS) + ["V1", "Р1"]}
    w1 = {"br": 0, "pd": 0, "cash": 0.0, "cl1a": 0.0, "br1a": 0}
    gp = {"П1a": P["p"], "П1b": P["p"], "П2": P["p"] * P["f_p2"], "П3": P["p"] * P["f_p3"]}
    blocked = ("П1a", "П1b", "П3") if P["mod_block"] else ()
    for m, plan in F.WAVES.items():
        stream = st["w1"] if m == 1 else st["w23"]
        plan = dict(plan)
        if blocked:  # модерация не пропускает домен с «Учёбой»: бюджет П1a/П1b/П3/резерва уходит в П2
            moved = sum(plan.pop(g, 0) for g in list(blocked) + ["RES"])
            plan["П2"] = plan.get("П2", 0) + moved
        for g, cash in plan.items():
            if g in GROUPS or g == "RES":
                gg = "П1a" if g == "RES" else g
                c = S.CAMPS[F.CAMP_KEY[gg]]
                n = cash / VAT / cpc[gg]
                cb = c["brief"][s] * P["cb"] * (P["f_buy"] if gg == "П1b" else 1.0)
                br = bi(int(round(n)), cb) if not det else n * cb
                tier = c["tier"]
                pd = bi(br, min(gp[gg] * gmult(tier, m), 0.95))
                key = gg
            elif g == "V1":
                n = cash / VAT / (S.VK_B2B["cpc"][s] * P["cpc"])
                br = bi(int(round(n)), S.VK_B2B["brief"][s] * P["cb"]) if not det else n * S.VK_B2B["brief"][s] * P["cb"]
                tier = "b2b"
                pd = bi(br, min(S.VK_B2B["pay"][s] * P["p"] / S.BRIEF_TO_PAY[s] * P["f_p2"] * gmult(tier, m), 0.95))
                key = "V1"
            else:  # Р1: дожим брифов без оплаты; в тесте команда считает 100 % оплат инкрементальными
                n = cash / VAT / (S.RSYA_RT["cpc"][s] * P["cpc"])
                br = 0
                tier = "mix"
                raw = po(n * S.RSYA_RT["pay"][s] * P["p"] / S.BRIEF_TO_PAY[s])
                pd = bi(raw, P["rt_test"]) if not det else raw * P["rt_test"]
                key = "Р1"
                test[key]["raw"] = test[key].get("raw", 0) + raw
            stream["briefs"][m] += br
            stream["spend"][m] += cash
            add(stream, m, tier, pd)
            test[key]["cl"] += n
            test[key]["br"] += br
            test[key]["pd"] += pd
            test[key]["cash"] += cash
            if m == 1:
                w1["br"] += br
                w1["pd"] += pd
                w1["cash"] += cash
                if key == "П1a":
                    w1["cl1a"] += n
                    w1["br1a"] += br
    # --- Директ после теста
    refunds, acq = P["refunds"], P["acq"]

    def cpo(tier):
        var, inv, chk, rp = tier_cost(tier, s)
        chk *= P["chk"][tier]
        rp *= P["rep"]
        rev = chk * (1 + rp)
        return rev * (1 - refunds) - rev * (1 - inv) * (acq + F.CHEKI) - var * (1 + rp)

    test_br = sum(test[g]["br"] for g in test)
    test_pd = sum(test[g]["pd"] for g in test)
    on = {}
    if oracle:
        for g in GROUPS:
            c = S.CAMPS[F.CAMP_KEY[g]]
            cb = c["brief"][s] * P["cb"] * (P["f_buy"] if g == "П1b" else 1.0)
            on[g] = (cb * gp[g] * cpo(c["tier"]) - cb * P["prev"] - cpc[g] * VAT) > 0 and g not in blocked
        rt_cpc = S.RSYA_RT["cpc"][s] * P["cpc"]
        on["Р1"] = (S.RSYA_RT["pay"][s] * P["p"] / S.BRIEF_TO_PAY[s] * P["rt_after"] * cpo("mix") - rt_cpc * VAT) > 0
    else:
        # оценка бриф → оплата: Jeffreys по объединённым брифам Директа и SEO мес. 1–4
        nb = test_br - test["Р1"]["br"] + obs["seo_br_1_4"]
        xb = test_pd - test["Р1"]["pd"] + obs["seo_pd_1_4"]
        p_hat = (xb + 0.5) / (nb + 1)
        for g in GROUPS:
            c = S.CAMPS[F.CAMP_KEY[g]]
            if test[g]["cl"] < 30 or g in blocked:
                on[g] = False
                continue
            cb_hat = (test[g]["br"] + 0.5) / (test[g]["cl"] + 1)
            on[g] = (cb_hat * p_hat * cpo(c["tier"]) - cb_hat * P["prev"] - cpc[g] * VAT) > 0
        rt = test["Р1"]
        on["Р1"] = rt["cash"] / max(rt.get("raw", 0), 0.5) <= 1050
    obs.update(test=test, w1=w1, test_br=test_br, test_pd=test_pd, on=dict(on))
    maxcac = {"П1a": None, "П1b": None, "П2": None, "П3": None}
    for g in GROUPS:
        t = S.CAMPS[F.CAMP_KEY[g]]["tier"]
        maxcac[g] = cpo(t) - P["prev"] / max(gp[g], 1e-6)
    rt_cpc = S.RSYA_RT["cpc"][s] * P["cpc"]
    hist = {g: [] for g in list(GROUPS) + ["Р1"]}
    for m in range(F.ALWAYS_ON_FROM, H + 1):
        mon = MON[m]
        tf = (1 + P["trend_direct"]) ** ((m - 1) / 12)
        for g in GROUPS:
            if not on[g]:
                continue
            c = S.CAMPS[F.CAMP_KEY[g]]
            n = CAPCL[s][g] * (1 + S.SEAS_WEIGHT.get(F.CAMP_SEAS[g], 1.0) * (edu[mon] - 1)) * tf
            cb = c["brief"][s] * P["cb"] * (P["f_buy"] if g == "П1b" else 1.0)
            br = (n * cb) if det else rng.binom(int(round(n)), cb)
            tier = c["tier"]
            pd = bi(br, min(gp[g] * gmult(tier, m), 0.95))
            st[g]["briefs"][m] += br
            st[g]["spend"][m] += n * cpc[g] * VAT
            add(st[g], m, tier, pd)
            if not oracle:
                hist[g].append((n * cpc[g] * VAT, pd))
                sp = sum(a for a, _ in hist[g][-2:])
                pp = sum(b for _, b in hist[g][-2:])
                if len(hist[g]) >= 2 and sp > maxcac[g] * max(pp, 0.0) and (pp == 0 or sp / pp > maxcac[g]):
                    on[g] = False
        if on["Р1"]:
            prev_br = sum(st[k]["briefs"][m - 1] for k in st)
            prev_pd_new = sum(sum(st[k]["new"][m - 1]) for k in st if k != "Р1")
            nonpay = max(prev_br - prev_pd_new, 0.0) if not det else prev_br * (1 - P["p"])
            raw = po(nonpay * S.RSYA_RT["pay"][s] * P["p"] / S.BRIEF_TO_PAY[s])
            pd = bi(raw, P["rt_after"]) if not det else raw * P["rt_after"]
            st["Р1"]["spend"][m] += nonpay * rt_cpc * VAT
            add(st["Р1"], m, "mix", pd)
            if not oracle:
                hist["Р1"].append((nonpay * rt_cpc * VAT, raw))
                sp = sum(a for a, _ in hist["Р1"][-2:])
                pp = sum(b for _, b in hist["Р1"][-2:])
                if len(hist["Р1"]) >= 2 and (pp == 0 or sp / pp > 1050):
                    on["Р1"] = False
    obs["on_end"] = dict(on)
    return st, obs


def pnl(P, st, keys, kill_after=None, team_kassa=True):
    """P&L по сумме потоков keys. kill_after=k → после мес. k выручки и расходов нет (сайт закрыт)."""
    s = P["s"]
    unit = {t: tier_cost(t, s) for t in TIERS}
    capex = sum(F.CAPEX[s].values())
    cash, cum = -capex, [-capex]
    cum_orders = 0.0
    mode, over = "A", 0
    owner = [0.0] * (H + 1)
    rev_m = [0.0] * (H + 1)
    for m in range(1, H + 1):
        if kill_after is not None and m > kill_after:
            cum.append(cash)
            continue
        rev = var = card = omin = ntot = 0.0
        for t in TIERS:
            n = sum(st[k]["ord"][m][TI[t]] for k in keys)
            var_rub, inv, chk, _ = unit[t]
            rv = n * chk * P["chk"][t]
            rev += rv
            var += n * var_rub
            card += rv * (1 - inv)
            omin += n * (F.OWNER_MIN_SAMPLED[t] if cum_orders >= 100 else F.OWNER_MIN[t])
            ntot += n
        cum_orders += ntot
        ref = rev * P["refunds"]
        acq = card * P["acq"]
        if team_kassa:
            if mode == "A":
                over = over + 1 if card > F.SWITCH_TURNOVER else 0
                kassa = card * F.CHEKI
                if over >= 2:
                    mode = "B"
            else:
                kassa = F.CLOUD_KASSA
        else:
            kassa = min(card * F.CHEKI, F.CLOUD_KASSA)
        briefs = sum(st[k]["briefs"][m] for k in keys)
        prev = briefs * P["prev"] + sum(st[k]["k4v"][m] for k in keys) * F.TOOL_COST_PER_K4_VISIT
        host = F.HOSTING[s][0] if m <= 6 else F.HOSTING[s][1]
        if m in (12, 24):
            host += F.DOMAIN_RENEW[s]
        oh = omin / 60
        checker = max(0.0, oh - F.OWNER_HOURS_CAP) * F.CHECKER_RUB_PER_HOUR
        direct = sum(st[k]["spend"][m] for k in keys)
        pretax = rev - ref - var - prev - acq - kassa - host - checker - direct
        net = pretax - 0.08 * (rev - ref)
        cash += net
        cum.append(cash)
        owner[m] = oh
        rev_m[m] = rev
    return cum, owner, rev_m


def payback(cum):
    neg, pb = False, None
    for m, c in enumerate(cum):
        if c < 0:
            neg, pb = True, None
        elif neg and pb is None:
            pb = m
    return pb


ALL = ("seo", "w1", "w23", "П1a", "П1b", "П2", "П3", "Р1")


def det_cash(P, keys=ALL, oracle=True):
    st, obs = simulate(P, None, oracle)
    cum, own, rev = pnl(P, st, keys)
    return cum, obs, st, own, rev


def p_giga_expect(P, h, fn):
    """Точное ожидание fn(cum) по месяцу «Сбер/Яндекс делают под ключ бесплатно» (геом. риск h в месяц)."""
    tot, surv = 0.0, 1.0
    for m in range(1, H + 1):
        q = surv * h
        Q = dict(P, giga_m=m)
        tot += q * fn(det_cash(Q)[0])
        surv *= 1 - h
    tot += surv * fn(det_cash(dict(P, giga_m=None))[0])
    return tot


out = []
p = out.append


# ============================================================ A. Аудит
def section_A():
    p("== A.0. Сверка с моделями команды")
    for s in ("pess", "base"):
        # трафик
        vt, _ = traffic(**{"pess": dict(T=0.7, cap=0.10, zcs=0.10, trend=0.0), "base": dict()}[s])
        ref = S.seo(s, CLUSTERS, EDU0)
        dv = max(abs(vt[cl][m] - ref[m - 1]["by_cl"][cl]) for cl in CL for m in range(1, H + 1))
        # P&L
        P = team_params(s)
        cum, obs, st, own, rev = det_cash(P)
        R = F.build(s, "A")
        sm = F.summarize(R, "inc")
        dc = max(abs(a - b) for a, b in zip(cum, sm["cum"]))
        p(f"  {s}: max|Δ визитов| = {dv:.1e}; max|Δ кэша| по 25 мес. = {dc:.6f} ₽; кэш мес. 12 / 24 = {fmt(cum[12])} / {fmt(cum[24])}"
          f" (финансист {fmt(sm['cash12'])} / {fmt(sm['cash24'])}); окупаемость мес. {payback(cum)} (финансист {sm['payback']});"
          f" мин. кэш {fmt(min(cum))}; оплат теста {obs['test_pd']:.1f}, брифов теста {obs['test_br']:.0f}")
    P = team_params("base")
    cum, obs, st, own, rev = det_cash(P)
    seo_only = pnl(P, st, ("seo",))[0]
    no_after = pnl(P, st, ("seo", "w1", "w23"))[0]
    p(f"  base: только SEO (без теста и Директа) — кэш мес. 24 {fmt(seo_only[24])}; SEO + тест без Директа после теста —"
      f" {fmt(no_after[24])}; всё — {fmt(cum[24])} → вклад теста {fmt(no_after[24] - seo_only[24])}, Директа после теста"
      f" {fmt(cum[24] - no_after[24])}")
    on = obs["on"]
    p(f"  base: группы после теста (оракул финансиста): {', '.join(g for g, v in on.items() if v) or '—'}")

    p("\n== A.1. Откуда оплаты base: брифы и оплаты по кластерам (24 мес.) и доля «ищущих бесплатное»")
    vis, _ = traffic()
    tot_b = tot_p = 0.0
    rows = []
    for cl in CL:
        vb, tier = S.SEO_FUNNEL[cl]
        b = sum(vis[cl][m] * vb for m in range(1, H + 1))
        pd = b * 0.10
        v = sum(vis[cl][m] for m in range(1, H + 1))
        rows.append((cl, v, b, pd, tier))
        tot_b += b
        tot_p += pd
    for cl, v, b, pd, tier in rows:
        p(f"  {cl:4s}: визиты {fmt(v)} | брифы {fmt(b)} ({b / tot_b:.0%}) | оплаты {pd:.1f} ({pd / tot_p:.0%}) | тир {tier}")
    free_b = sum(b for cl, v, b, pd, t in rows if cl in FREE)
    k3_b = sum(b for cl, v, b, pd, t in rows if cl == "K3")
    p(f"  K4–K7 (ищут бесплатный генератор / шаблон / DIY): {free_b / tot_b:.0%} брифов; K3 (школа/вуз): {k3_b / tot_b:.0%};"
      f" K1+K1b+K2: {(tot_b - free_b - k3_b) / tot_b:.0%}")
    # клоны: ≈1 % пользователей платит 49–469 ₽ (SlidePoint 4 000 / 410 633)
    p("  Бенчмарк клонов: SlidePoint ≈ 4 000 платящих / 410 633 пользователя = 0,97 % при цене 49–299 ₽ (01-market §1.2)."
      " В модели бриф (= пользователь с превью) → оплата 10 % при 1 190–4 990 ₽, т. е. в 10 раз выше конверсии при цене в 4–25 раз выше.")
    for f_free, f_edu in ((1.0, 1.0), (0.2, 1.0), (0.2, 0.45), (0.1, 0.3)):
        eff = sum(pd * (f_free if cl in FREE else f_edu if cl == "K3" else 1.0) for cl, v, b, pd, t in rows) / tot_b
        p(f"    эффективная бриф → оплата SEO при K4–K7 ×{f_free}, K3 ×{f_edu}: {eff:.2%}")

    p("\n== A.2. «Купить презентацию»: какая доля ищет готовый файл")
    t = S.top("P23x", "купить презентацию")
    rs = {r["phrase"]: r["count"] for r in t["results"]}
    ready = sum(v for k, v in rs.items() if any(w in k for w in ("готов", "авито", "егэ", "шаблон", "класс", "лото", "для студентов")))
    custom = sum(v for k, v in rs.items() if any(w in k for w in ("на заказ", "сделать", "создание", " ии", "нейросеть")))
    p(f"  голая «купить презентацию» = {fmt(rs.get('купить презентацию', 0))} из {fmt(t['total_count'])}; подфразы «готовая/шаблон/школа/авито»"
      f" = {fmt(ready)}, «на заказ/сделать/создание/ИИ» = {fmt(custom)} → среди подфраз с ясным интентом заказ = {custom / (custom + ready):.0%}")
    P = team_params("base")
    for fb in (1.0, 0.6, 0.3):
        cum, obs, *_ = det_cash(dict(P, f_buy=fb))
        p(f"    доля «под заказ» ×{fb}: оплат П1b в тесте {obs['test']['П1b']['pd']:.2f}, всего теста {obs['test_pd']:.2f}, кэш мес. 24 {fmt(cum[24])}")

    p("\n== A.3. C9 в нише, где выдачу держат генераторы и бренды")
    vis, _ = traffic()
    cap_m = {}
    for cl in CL:
        vt, _ = traffic(cap=10.0)
        first = next((m for m in range(1, H + 1) if vis[cl][m] < vt[cl][m] - 1e-9), None)
        cap_m[cl] = first
    p("  первый месяц, когда кластер упирается в потолок 15 % спроса (base): " +
      ", ".join(f"{cl} {cap_m[cl] or '—'}" for cl in CL))
    P = team_params("base")
    base24 = det_cash(P)[0][24]
    for lab, kw in (("T ×0,5 (все кластеры)", dict(T=0.5)), ("T ×0,7 (= pess формы)", dict(T=0.7)), ("T ×1,5", dict(T=1.5)),
                    ("K4/K4b/K5 ×0,3 (выдача — инструменты, а не статьи)", dict(g_tool=0.3)),
                    ("K4/K4b/K5 ×0 (статьи не ранжируются вовсе)", dict(g_tool=0.0)),
                    ("потолок 15 → 8 %", dict(cap=0.08)), ("нулевые клики +15 п. п.", dict(zcs=0.15))):
        c = det_cash(dict(P, **kw))[0]
        p(f"    {lab}: кэш мес. 24 {fmt(c[24])} (Δ {fmt(c[24] - base24)}), окупаемость мес. {payback(c)}")

    p("\n== A.4. Сезонность, возвраты, реклама учёбы")
    for lab, kw in (("амплитуда ×1,3", dict(amp=1.3)), ("амплитуда ×0", dict(amp=0.0)), ("возвраты 10 %", dict(refunds=0.10)),
                    ("возвраты 15 %", dict(refunds=0.15)),
                    ("модерация не пропускает П1a/П1b/П3 (домен с «Учёбой»), бюджет → П2", dict(mod_block=True))):
        c, obs, *_ = det_cash(dict(P, **kw))
        p(f"    {lab}: кэш мес. 24 {fmt(c[24])} (Δ {fmt(c[24] - base24)}), мин. кэш {fmt(min(c))}, оплат теста {obs['test_pd']:.1f}")
    global RAW
    raw0 = RAW
    for k in (2, 3):
        RAW = {cl: [0.0] * (k + 1) + raw0[cl][1:H + 1 - k] for cl in CL}
        c, obs, *_ = det_cash(P)
        p(f"    блог стартует на {k} мес. позже (этап 4 продакта, 03 §7.1): кэш мес. 12 {fmt(c[12])}, мес. 24 {fmt(c[24])}"
          f" (Δ {fmt(c[24] - base24)}), мин. кэш {fmt(min(c))}, окупаемость мес. {payback(c)}")
    RAW = raw0
    c, obs, st, own, rev = det_cash(P)
    p("  base: выручка по месяцам (тыс. ₽): " + " · ".join(f"{m}:{rev[m] / 1000:.0f}" for m in range(1, H + 1)))
    p(f"  base: июль–август 2027 (мес. 8–9) — {rev[8] / 1000:.0f} / {rev[9] / 1000:.0f} тыс. ₽ против мая {rev[6] / 1000:.0f} и октября {rev[11] / 1000:.0f}")
    # возвраты: биномиальный шум правила «> 15 % при ≥ 30 заказах»
    from math import comb
    for pr in (0.05, 0.06, 0.08):
        pr_over = sum(comb(30, k) * pr ** k * (1 - pr) ** (30 - k) for k in range(5, 31))
        p(f"    правило «возвраты > 15 % при 30 заказах» (≥ 5 возвратов из 30) при истинных {pct(pr)}: P(срабатывания) = {pct(pr_over, 1)}")

    p("\n== A.5. Поправки к base по одной (детерминированно, кэш мес. 24, АУСН 8 %)")
    P = team_params("base")
    steps = [
        ("base финансиста", {}),
        ("бриф → оплата по интенту: K4–K7 ×0,2 (бенчмарк клонов 1 %)", {"f": {**{cl: 1.0 for cl in CL}, **{cl: 0.2 for cl in FREE}}}),
        ("K3 (школьный проект, ВКР) ×0,45, П3 «оформить» ×0,45", {"f": {**{cl: 1.0 for cl in CL}, **{cl: 0.2 for cl in FREE}, "K3": 0.45}, "f_p3": 0.45}),
        ("K2 / П2 / VK-МСБ (ищут пример/шаблон) ×0,8", {"f": {**{cl: 1.0 for cl in CL}, **{cl: 0.2 for cl in FREE}, "K3": 0.45, "K2": 0.8}, "f_p2": 0.8}),
        ("«купить презентацию»: заказ ×0,6", {"f_buy": 0.6}),
        ("чек b2c 1 490 → 1 356 ₽ (1 190 + опции по 03 §4.3)", {"chk": {"b2c": 0.91, "mix": 1.0, "b2b": 1.0}}),
        ("повторы за 90 дн. ×0,8", {"rep": 0.8}),
        ("возвраты 5 → 6 %", {"refunds": 0.06}),
        ("превью 19,4 → 25 ₽/бриф (перегенерации «халявщиков»)", {"prev": 25.0}),
        ("Р1 в тесте инкрементален на 55 %, после теста — 55 %", {"rt_test": 0.55, "rt_after": 0.55}),
        ("визит → бриф ×0,9", {"vb": 0.9}),
        ("CPC факт ×1,05, клик → бриф Директа ×0,85", {"cpc": 1.05, "cb": 0.85}),
        ("выдача-инструменты: K4/K4b/K5 ×0,6", {"g_tool": 0.6}),
        ("потолок 15 → 14 %, нулевые клики +3 п. п., тренд +9,2 → +8 %", {"cap": 0.14, "zcs": 0.03, "trend": 0.08, "trend_direct": 0.08}),
    ]
    Q = dict(P)
    prev = None
    for lab, kw in steps:
        Q.update(kw)
        c = det_cash(Q)[0]
        d = "" if prev is None else fmt(c[24] - prev)
        p(f"  {lab}: Δ {d or '—'} → кэш мес. 24 {fmt(c[24])}, мес. 12 {fmt(c[12])}, мин. {fmt(min(c))}, окуп. мес. {payback(c)}")
        prev = c[24]
    gi = {"b2c": 0.55, "mix": 0.7, "b2b": 0.85}
    Qg = dict(Q, giga=gi)
    e24 = p_giga_expect(Qg, 0.025, lambda cc: cc[24])
    e12 = p_giga_expect(Qg, 0.025, lambda cc: cc[12])
    p(f"  «Сбер/Яндекс бесплатно делают под ключ», 2,5 %/мес (≈ {pct(1 - 0.975 ** 24)} за 24 мес.), конверсия b2c ×0,55, mix ×0,7, b2b ×0,85:"
      f" Δ {fmt(e24 - prev)} → ожидание кэша мес. 24 {fmt(e24)}, мес. 12 {fmt(e12)}")
    def solve(fn):
        lo, hi = 0.002, 0.30
        for _ in range(40):
            mid = (lo + hi) / 2
            if fn(det_cash(dict(Q, p=mid))[0]):
                hi = mid
            else:
                lo = mid
        return hi
    a = solve(lambda c: c[24] >= 0)
    b = solve(lambda c: payback(c) is not None and payback(c) <= 12 and c[12] >= 0)
    c6 = solve(lambda c: payback(c) is not None and payback(c) <= 6 and c[6] >= 0)
    p(f"  Что должно быть правдой в поправленной точке (без события): бриф → оплата ядра для кэша 24 ≥ 0 — {a:.2%},"
      f" окупаемости ≤ 12 мес. — {b:.2%}, ≤ 6 мес. — {c6:.2%} (эффективная по всем брифам ≈ × 0,7)")
    return Q, Qg


# ============================================================ Вспомогательное: бета-распределение
def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 300, 3e-12, 1e-300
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
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbt = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    bt = math.exp(lbt)
    if x < (a + 1) / (a + b + 2):
        return bt * _betacf(a, b, x) / a
    return 1 - bt * _betacf(b, a, 1 - x) / b


def beta_ppf(q, a, b):
    lo, hi = 0.0, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if beta_cdf(mid, a, b) < q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def binom_cdf(k, n, pp):
    return S.binom_cdf(k, n, pp)


def pois_cdf(k, lam):
    s, t = 0.0, math.exp(-lam)
    for i in range(0, k + 1):
        if i > 0:
            t *= lam / i
        s += t
    return s


def quant(xs, q):
    ys = sorted(xs)
    i = q * (len(ys) - 1)
    lo = int(math.floor(i))
    hi = min(lo + 1, len(ys) - 1)
    return ys[lo] + (ys[hi] - ys[lo]) * (i - lo)


def ranks(xs):
    idx = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and xs[idx[j + 1]] == xs[idx[i]]:
            j += 1
        for k in range(i, j + 1):
            r[idx[k]] = (i + j) / 2
        i = j + 1
    return r


def spearman(x, y):
    rx, ry = ranks(x), ranks(y)
    n = len(x)
    mx, my = sum(rx) / n, sum(ry) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    return sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else 0.0


# ============================================================ B. Монте-Карло
DIST = [  # имя, (низ, мода, верх) треуг. или спец., значение у команды (base)
    ("T", "ставка C9, × бенчмарк (логнорм., медиана 1, σ 0,30)", None, 1.0),
    ("g_tool", "K4/K4b/K5: выдача — инструменты, × к статьям", (0.3, 0.6, 1.0), 1.0),
    ("cap", "потолок доли спроса кластера", (0.08, 0.14, 0.20), 0.15),
    ("zcs", "сдвиг нулевых кликов, п. п.", (-0.05, 0.03, 0.15), 0.0),
    ("trend", "рост спроса, г/г", (-0.05, 0.08, 0.20), 0.092),
    ("amp", "амплитуда сезонности, ×", (0.8, 1.0, 1.3), 1.0),
    ("vb", "визит → бриф, × к 04", (0.5, 0.9, 1.4), 1.0),
    ("p", "бриф → оплата, ядро (K1, П1a, П1b, Р1)", (0.04, 0.10, 0.20), 0.10),
    ("f_K2", "K2 / П2 / VK-МСБ: × к ядру", (0.4, 0.8, 1.2), 1.0),
    ("f_edu", "K3 / П3 (школа, вуз): × к ядру", (0.15, 0.45, 0.9), 1.0),
    ("f_free", "K4–K7 (бесплатное): × к ядру", (0.05, 0.2, 0.5), 1.0),
    ("f_buy", "«купить презентацию»: доля заказа, ×", (0.3, 0.6, 1.0), 1.0),
    ("chk_b2c", "чек b2c, ×", (0.85, 0.91, 1.02), 1.0),
    ("chk_oth", "чек mix / b2b, ×", (0.85, 1.0, 1.12), 1.0),
    ("rep", "повторы за 90 дн., ×", (0.4, 0.8, 1.2), 1.0),
    ("refunds", "возвраты, доля выручки", (0.03, 0.06, 0.14), 0.05),
    ("prev", "превью, ₽ на бриф", (10.0, 19.4, 45.0), 19.4),
    ("cpc", "CPC факт / прогноз", (0.85, 1.05, 1.5), 1.0),
    ("cb", "клик → бриф Директа, ×", (0.5, 0.85, 1.3), 1.0),
    ("rt", "инкрементальность Р1 (равн. 0,3–0,8)", None, 1.0),
    ("giga_h", "риск «Сбер/Яндекс: под ключ бесплатно», в мес. (равн. 1–4 %)", None, 0.0),
    ("mod", "модерация не пропускает П1a/П1b/П3 (Бернулли 0,2)", None, 0.0),
]


OVR = {}


def sample_world(r):
    tri = lambda a, c, b: r.triangular(a, b, c)  # noqa: E731
    x = {}
    for name, _, d, _ in DIST:
        if d is not None:
            d = OVR.get(name, d)
            x[name] = tri(*d) if isinstance(d, tuple) else d
    x["T"] = r.lognormvariate(math.log(OVR.get("T_med", 1.0)), OVR.get("T_sig", 0.30))
    x["rt"] = r.uniform(0.3, 0.8)
    x["giga_h"] = r.uniform(0.01, 0.04)
    gm = None
    for m in range(1, H + 1):
        if r.random() < x["giga_h"]:
            gm = m
            break
    x["giga_m"] = gm if gm is not None else 25
    gi = {"b2c": tri(0.3, 0.55, 0.85), "mix": tri(0.5, 0.7, 0.95), "b2b": tri(0.6, 0.85, 1.0)}
    x["mod"] = 1.0 if r.random() < 0.2 else 0.0
    P = team_params("base")
    P.update(T=x["T"], g_tool=x["g_tool"], cap=x["cap"], zcs=x["zcs"], trend=x["trend"], trend_direct=x["trend"],
             amp=x["amp"], vb=x["vb"], p=x["p"], f_buy=x["f_buy"], f_p2=x["f_K2"], f_p3=x["f_edu"],
             f={**{cl: 1.0 for cl in CL}, "K2": x["f_K2"], "K3": x["f_edu"], **{cl: x["f_free"] for cl in FREE}},
             chk={"b2c": x["chk_b2c"], "mix": x["chk_oth"], "b2b": x["chk_oth"]}, rep=x["rep"], refunds=x["refunds"],
             prev=x["prev"], cpc=x["cpc"], cb=x["cb"], rt_test=x["rt"], rt_after=x["rt"],
             giga_m=gm, giga=gi, mod_block=bool(x["mod"]))
    # производная: средняя по 24 мес. потеря конверсии от события (для рангов)
    x["giga_loss"] = sum(1 - gi["b2c"] for m in range(1, H + 1) if gm is not None and m >= gm) / H
    return P, x


def jeffreys_p_below(x, n, thr):
    return beta_cdf(thr, x + 0.5, n - x + 0.5)


def run_world(P, rng):
    """Все варианты политик на одном мире (общие случайные числа)."""
    st, obs = simulate(P, rng, oracle=False)
    res = {}
    cum0, own0, rev0 = pnl(P, st, ALL, team_kassa=False)
    res["V0"] = cum0
    res["SEO"] = pnl(P, st, ("seo",), team_kassa=False)[0]
    res["V4"] = pnl(P, st, ("seo", "w1"), team_kassa=False)[0]
    test_pd = obs["test_pd"]
    w1_pd = obs["w1"]["pd"]
    # V1 — продакт (03 §8.3): ≤ 2 оплат после этапа 1 → STOP; ≤ 15 оплат на 50 000 ₽ → KILL по C3
    trig1 = None
    if w1_pd <= 2:
        trig1 = ("w1", 2)
        res["V1"] = pnl(P, st, ("seo", "w1"), kill_after=2, team_kassa=False)[0]
    elif test_pd <= 15:
        trig1 = ("test", 4)
        res["V1"] = pnl(P, st, ALL, kill_after=4, team_kassa=False)[0]
    else:
        res["V1"] = cum0
    # V2 — маркетолог + финансист (04 §4.5, 06 §10.2)
    nb1 = obs["w1"]["br"] + obs["seo_br_1"]
    xb1 = obs["w1"]["pd"] + obs["seo_pd_1"]
    stop_w2 = (cum0[1] < -20000 and xb1 <= 2 * nb1 / 60) or \
        (obs["w1"]["cl1a"] >= 50 and obs["w1"]["br1a"] <= 4 * obs["w1"]["cl1a"] / 50)
    keys2 = ["seo", "w1"] if stop_w2 else ["seo", "w1", "w23"]
    direct_off = stop_w2 or test_pd <= 15
    if not direct_off:
        keys2 += ["П1a", "П1b", "П2", "П3"]
    keys2 += ["Р1"]
    seo_b2p = obs["seo_pd_1_4"] / max(obs["seo_br_1_4"], 1)
    kill2 = 4 if (test_pd <= 15 and seo_b2p < 0.08) else None
    c2 = pnl(P, st, tuple(keys2), kill_after=kill2, team_kassa=False)[0]
    if kill2 is None:
        lim = next((m for m in range(1, H + 1) if c2[m] < -65000), None)
        if lim is not None:
            kill2 = lim
            c2 = pnl(P, st, tuple(keys2), kill_after=lim, team_kassa=False)[0]
    res["V2"] = c2
    # V3 — исправленный протокол (§4.6): KILL только если P(бриф→оплата < 3 %) ≥ 0,9 по объединённым брифам мес. 1–4
    nb = obs["test_br"] - obs["test"]["Р1"]["br"] + obs["seo_br_1_4"]
    xb = obs["test_pd"] - obs["test"]["Р1"]["pd"] + obs["seo_pd_1_4"]
    kill3 = 4 if jeffreys_p_below(xb, nb, 0.03) >= 0.9 else None
    c3 = pnl(P, st, ALL, kill_after=kill3, team_kassa=False)[0]
    if kill3 is None:
        lim = next((m for m in range(1, H + 1) if c3[m] < -65000), None)
        if lim is not None:
            kill3 = lim
            c3 = pnl(P, st, ALL, kill_after=lim, team_kassa=False)[0]
    res["V3"] = c3
    star_any = any(h > F.OWNER_HOURS_CAP for h in own0[1:])
    star_2 = any(own0[m] > F.OWNER_HOURS_CAP and own0[m + 1] > F.OWNER_HOURS_CAP for m in range(1, H))
    first_pay = next((m for m in range(1, H + 1) if sum(st[k]["paid"][m] for k in ALL) >= 1), None)
    info = dict(test_pd=test_pd, w1_pd=w1_pd, trig1=trig1, stop_w2=stop_w2, direct_off=direct_off, kill2=kill2,
                kill3=kill3, star_any=star_any, star_2=star_2, peak_h=max(own0[1:]), first_pay=first_pay,
                on=obs["on"], on_end=obs["on_end"], seo_b2p=seo_b2p, rev11=rev0[11], rev6=rev0[6], pooled=(xb, nb))
    return res, info


VARS = [("V0", "SEO + Директ по оценкам теста, без KILL"), ("SEO", "только SEO (без теста и Директа)"),
        ("V1", "правила продакта 03 §8.3 (≤ 2 после этапа 1 / ≤ 15 на 50 000 ₽ → KILL)"),
        ("V2", "правила 04 §4.5 + 06 §10.2 (≤ 15 → Директ выкл.; KILL, если ещё и SEO бриф→оплата < 8 %; лимит −65 тыс.)"),
        ("V3", "исправленный протокол (KILL при P(бриф→оплата < 3 %) ≥ 0,9; лимит −65 тыс.)"),
        ("V4", "SEO + только волна 1 Директа (15 000 ₽), без волны 2 и Директа после")]


def summarize_mc(name, cums):
    c24 = [c[24] for c in cums]
    c12 = [c[12] for c in cums]
    pbs = [payback(c) for c in cums]
    n = len(cums)
    pb = lambda k: sum(1 for x in pbs if x is not None and x <= k) / n  # noqa: E731
    mins = [min(c) for c in cums]
    return dict(p6=pb(6), p12=pb(12), p24=pb(24), p3=pb(3), c24=c24, c12=c12, mean24=sum(c24) / n, mean12=sum(c12) / n,
                neg=sum(1 for x in c24 if x < 0) / n, min1=quant(mins, 0.01), min50=quant(mins, 0.5),
                pbmed=quant([x if x is not None else 99 for x in pbs], 0.5))


def section_B(n):
    p(f"\n== B. Монте-Карло: n = {fmt(n)}, seed {SEED}; брифы — Пуассон, оплаты — бином, повторы — Пуассон")
    p("  Входы (треуг. низ / мода / верх; у команды в base):")
    for name, lab, d, tv in DIST:
        p(f"    {name:8s} {lab}: {d if d else 'см. подпись'}; команда {tv}")
    r = random.Random(SEED)
    rng = RNG(SEED + 1)
    W, X, I = {k: [] for k, _ in VARS}, [], []
    for _ in range(n):
        P, x = sample_world(r)
        res, info = run_world(P, rng)
        for k, _ in VARS:
            W[k].append(res[k])
        X.append(x)
        I.append(info)
    SM = {k: summarize_mc(k, W[k]) for k, _ in VARS}
    p("  Вариант | P(окуп. ≤ 3 / 6 / 12 / 24) | кэш мес. 24, тыс. ₽: P10 / P50 / P90 (среднее) | кэш мес. 12 P50 (ср.) | P(кэш 24 < 0) | мин. кэш P1 / P50")
    for k, lab in VARS:
        q = SM[k]
        p(f"  {k:3s} {lab}: {pct(q['p3'])} / {pct(q['p6'])} / {pct(q['p12'])} / {pct(q['p24'])} | "
          f"{quant(q['c24'], .1) / 1e3:+.0f} / {quant(q['c24'], .5) / 1e3:+.0f} / {quant(q['c24'], .9) / 1e3:+.0f} ({q['mean24'] / 1e3:+.0f}) | "
          f"{quant(q['c12'], .5) / 1e3:+.0f} ({q['mean12'] / 1e3:+.0f}) | {pct(q['neg'], 1)} | {q['min1'] / 1e3:+.1f} / {q['min50'] / 1e3:+.1f}")
    c24 = SM["V0"]["c24"]
    p("  V0: распределение кэша мес. 24 (тыс. ₽), квантили 5/10/25/50/75/90/95: " +
      " / ".join(f"{quant(c24, q) / 1e3:+.0f}" for q in (.05, .1, .25, .5, .75, .9, .95)))
    p("  V0: P(кэш 24 ≥ 100 / 300 / 782 тыс. ₽) = " +
      " / ".join(pct(sum(1 for x in c24 if x >= t) / n) for t in (1e5, 3e5, 782222)))
    star_any = sum(1 for i in I if i["star_any"]) / n
    star_2 = sum(1 for i in I if i["star_2"]) / n
    p(f"  P(«*»): месяц > 30 ч владельца — {pct(star_any, 1)}; 2 мес. подряд (правило 06 §10.2 п. 8) — {pct(star_2, 1)};"
      f" пик часов P50 / P90 / P99 = {quant([i['peak_h'] for i in I], .5):.1f} / {quant([i['peak_h'] for i in I], .9):.1f} / {quant([i['peak_h'] for i in I], .99):.1f}")
    fp = [i["first_pay"] or 99 for i in I]
    p(f"  первая оплата: мес. P50 {quant(fp, .5):.0f}, P90 {quant(fp, .9):.0f}; P(≥ 1 оплаты в мес. 1) = {pct(sum(1 for x in fp if x <= 1) / n)}")
    p(f"  событие «под ключ бесплатно» до мес. 24: {pct(sum(1 for x in X if x['giga_m'] <= 24) / n)}; модерация режет П1a/П1b/П3: {pct(sum(x['mod'] for x in X) / n)}")
    on_g = {g: sum(1 for i in I if i["on"].get(g)) / n for g in list(GROUPS) + ["Р1"]}
    p("  Директ после теста включён (по оценкам теста): " + ", ".join(f"{g} {pct(v)}" for g, v in on_g.items()))
    d_dir = [a[24] - b[24] for a, b in zip(W["V0"], W["SEO"])]
    p(f"  Вклад теста + Директа (V0 − только SEO), тыс. ₽: P10 / P50 / P90 = {quant(d_dir, .1) / 1e3:+.1f} / {quant(d_dir, .5) / 1e3:+.1f} /"
      f" {quant(d_dir, .9) / 1e3:+.1f}, среднее {sum(d_dir) / n / 1e3:+.1f}; P(> 0) = {pct(sum(1 for x in d_dir if x > 0) / n)}")
    # стоп-правила
    p("\n  Стоп-правила в MC (относительно V0 в том же мире):")
    good = [w[24] >= 100000 for w in W["V0"]]
    for k, trig in (("V1", lambda i: i["trig1"] is not None), ("V2", lambda i: i["kill2"] is not None),
                    ("V3", lambda i: i["kill3"] is not None)):
        tr = [trig(i) for i in I]
        nt = sum(tr)
        fg = sum(1 for t, g in zip(tr, good) if t and g)
        dd = [W[k][j][24] - W["V0"][j][24] for j in range(n)]
        dtr = [d for d, t in zip(dd, tr) if t]
        p(f"    {k}: KILL в {pct(nt / n)} миров; из них с кэшем 24 ≥ 100 тыс. ₽ при продолжении — {pct(fg / max(nt, 1))};"
          f" E[Δ кэша 24] = {sum(dd) / n / 1e3:+.1f} тыс. ₽ (в сработавших {sum(dtr) / max(nt, 1) / 1e3:+.1f})")
    w2 = sum(1 for i in I if i["stop_w2"]) / n
    doff = sum(1 for i in I if i["direct_off"]) / n
    p(f"    V2: волна 2 отменена в {pct(w2, 1)} миров; Директ выключен после теста в {pct(doff)}")
    p(f"  Контрольные точки 06 §10.2: P(выручка мая 2027 < 15 тыс. ₽) = {pct(sum(1 for i in I if i['rev6'] < 15000) / n)};"
      f" P(выручка октября 2027 < 20 тыс. ₽) = {pct(sum(1 for i in I if i['rev11'] < 20000) / n)};"
      f" P(кэш мес. 4 < −40 тыс. ₽) = {pct(sum(1 for w in W['V0'] if w[4] < -40000) / n, 1)}")
    p(f"  Медиана окупаемости V0: мес. {SM['V0']['pbmed']:.0f}; SEO-only: мес. {SM['SEO']['pbmed']:.0f}; P(кэш 12 < 0) V0 = {pct(sum(1 for w in W['V0'] if w[12] < 0) / n, 1)}")
    tp = [i["test_pd"] for i in I]
    p(f"  Оплат за тест 50 000 ₽ (все группы): P10 / P50 / P90 = {quant(tp, .1):.0f} / {quant(tp, .5):.0f} / {quant(tp, .9):.0f};"
      f" P(≤ 15) = {pct(sum(1 for x in tp if x <= 15) / n)}, P(≥ 25) = {pct(sum(1 for x in tp if x >= 25) / n)}")
    return SM, X, I, W


def section_B5(n):
    p(f"\n== B.5. Устойчивость MC к допущениям (n = {fmt(n)} на вариант, seed {SEED + 11})")
    global OVR
    for lab, ov in (("основной MC", {}),
                    ("без поправок по интенту (K2, K3, K4–K7, «купить» × 1)", dict(f_K2=1.0, f_edu=1.0, f_free=1.0, f_buy=1.0)),
                    ("скептик: бриф→оплата (2; 6; 15 %), визит→бриф (0,4; 0,7; 1,2), T медиана 0,85 σ 0,4",
                     dict(p=(0.02, 0.06, 0.15), vb=(0.4, 0.7, 1.2), T_med=0.85, T_sig=0.4)),
                    ("оптимист продакта: бриф→оплата (8; 15; 25 %)", dict(p=(0.08, 0.15, 0.25)))):
        OVR = ov
        r = random.Random(SEED + 11)
        rng = RNG(SEED + 12)
        cs, c1 = [], []
        for _ in range(n):
            P, x = sample_world(r)
            res, info = run_world(P, rng)
            cs.append(res["V0"])
            c1.append(res["V1"])
        q = summarize_mc("V0", cs)
        q1 = summarize_mc("V1", c1)
        p(f"  {lab}: P(окуп. ≤ 6 / 12 / 24) {pct(q['p6'])} / {pct(q['p12'])} / {pct(q['p24'])}; кэш 24 P10/P50/P90"
          f" {quant(q['c24'], .1) / 1e3:+.0f} / {quant(q['c24'], .5) / 1e3:+.0f} / {quant(q['c24'], .9) / 1e3:+.0f} (ср. {q['mean24'] / 1e3:+.0f});"
          f" P(кэш 24 < 0) {pct(q['neg'], 1)}; с правилами продакта: ср. {q1['mean24'] / 1e3:+.0f}, P(< 0) {pct(q1['neg'])}")
    OVR = {}


def section_C(X, W, Qpt):
    p("\n== C. Чувствительность")
    c24 = [w[24] for w in W["V0"]]
    names = [d[0] for d in DIST if d[0] not in ("giga_h",)] + ["giga_m", "giga_loss"]
    rho = {nm: spearman([x[nm] for x in X], c24) for nm in names}
    rho.pop("giga_m")
    tot = sum(v * v for v in rho.values())
    p("  Ранговые доли дисперсии кэша мес. 24 (V0): ρ Спирмена, доля ρ²/Σρ²")
    for nm, v in sorted(rho.items(), key=lambda kv: -abs(kv[1])):
        lab = next((d[1] for d in DIST if d[0] == nm), "событие «под ключ бесплатно»: средняя потеря конверсии b2c")
        p(f"    {nm:9s} {lab}: ρ {v:+.2f}, доля {v * v / tot:.1%}")
    # tornado: медианная точка = Qpt, ожидание по событию Сбер/Яндекс при h = 2,5 %
    gi = {"b2c": 0.55, "mix": 0.7, "b2b": 0.85}
    base_pt = dict(Qpt, giga=gi)
    e0 = p_giga_expect(base_pt, 0.025, lambda cc: cc[24])
    p(f"\n  Tornado: медианная точка = поправленная base (A.5), событие «под ключ бесплатно» — точное ожидание при 2,5 %/мес."
      f" Кэш мес. 24 = {fmt(e0)}")
    f0 = Qpt["f"]
    TOR = [
        ("бриф → оплата, ядро", "p", (0.0615, 0.1442)),
        ("визит → бриф, ×", "vb", (0.66, 1.17)),
        ("ставка C9 T (логнорм. P10–P90)", "T", (math.exp(-1.2816 * 0.3), math.exp(1.2816 * 0.3))),
        ("потолок доли спроса", "cap", (0.104, 0.175)),
        ("K3 / П3, × к ядру", "f_edu", (0.27, 0.73)),
        ("K2 / П2, × к ядру", "f_K2", (0.55, 1.05)),
        ("нулевые клики, п. п.", "zcs", (0.11, -0.01)),
        ("рост спроса, г/г", "trend", (0.0094, 0.1573)),
        ("возвраты", "refunds", (0.11, 0.045)),
        ("повторы, ×", "rep", (0.57, 1.03)),
        ("превью, ₽/бриф", "prev", (35.0, 15.0)),
        ("чек mix / b2b, ×", "chk_oth", (0.9, 1.08)),
        ("K4–K7, × к ядру", "f_free", (0.1, 0.4)),
        ("CPC факт / прогноз", "cpc", (1.37, 0.94)),
        ("амплитуда сезонности", "amp", (1.21, 0.88)),
    ]
    rows = []
    for lab, key, (lo, hi) in TOR:
        vals = []
        for v in (lo, hi):
            Q = dict(base_pt)
            if key == "f_edu":
                Q["f"] = {**f0, "K3": v}
                Q["f_p3"] = v
            elif key == "f_K2":
                Q["f"] = {**f0, "K2": v}
                Q["f_p2"] = v
            elif key == "f_free":
                Q["f"] = {**f0, **{cl: v for cl in FREE}}
            elif key == "chk_oth":
                Q["chk"] = {"b2c": Qpt["chk"]["b2c"], "mix": v, "b2b": v}
            elif key == "trend":
                Q["trend"] = v
                Q["trend_direct"] = v
            else:
                Q[key] = v
            vals.append(p_giga_expect(Q, 0.025, lambda cc: cc[24]))
        rows.append((lab, lo, hi, vals[0], vals[1]))
    ev = []
    for h in (0.04, 0.0):
        ev.append(p_giga_expect(base_pt, h, lambda cc: cc[24]))
    rows.append(("«под ключ бесплатно»: 4 %/мес → никогда", 0.04, 0.0, ev[0], ev[1]))
    rows.sort(key=lambda r: -abs(r[4] - r[3]))
    p("  Параметр | низ → верх | кэш мес. 24 | размах")
    for lab, lo, hi, a, b in rows:
        p(f"    {lab}: {lo:.3g} → {hi:.3g} | {fmt(a)} → {fmt(b)} | {fmt(abs(b - a))}")


def section_D(n_fixed, Qpt):
    p("\n== D. Мощность теста 50 000 ₽ и стоп-правила")
    lam = 16.14
    p(f"  Пуассон, λ = {lam} (base команды): P(≤ 15) = {pct(pois_cdf(15, lam))}, P(16–24) = {pct(pois_cdf(24, lam) - pois_cdf(15, lam))},"
      f" P(≥ 25) = {pct(1 - pois_cdf(24, lam))}")
    for lam2, lab in ((14.6, "base, Р1 инкрементален на 55 %"), (4.2, "pess"), (47.3, "opt")):
        p(f"    λ = {lam2} ({lab}): P(≤ 15) = {pct(pois_cdf(15, lam2))}, P(≥ 25) = {pct(1 - pois_cdf(24, lam2))}")
    p(f"  Этап 1 (15 000 ₽), base: λ ≈ 5,5 → P(≤ 2) = {pct(pois_cdf(2, 5.52), 1)}, P(≥ 6) = {pct(1 - pois_cdf(5, 5.52))}")
    # Сколько брифов, чтобы отличить
    p("  Бриф → оплата (объединённые брифы Директа и SEO): n для α 5 % одност., мощность 80 %:")
    for p0, p1 in ((0.03, 0.10), (0.05, 0.10), (0.06, 0.10), (0.08, 0.10), (0.03, 0.06)):
        p(f"    {pct(p0)} против {pct(p1)}: n = {S.n_needed(p0, p1)} брифов")
    p("  Клик → оплата П1a (CPC 54,8 ₽): «работает» = CAC ≤ предельного 2 113 ₽ ⇔ клик → оплата ≥ "
      f"{54.8 * VAT / 2113:.2%}; base 2,00 %: n = {S.n_needed(0.02, 54.8 * VAT / 2113)} кликов"
      f" (≈ {fmt(S.n_needed(0.02, 54.8 * VAT / 2113) * 54.8 * VAT)} ₽); в тесте П1a + резерв ≈ 344 клика")
    p(f"  Правило 04: «≤ 1 оплаты на 200 кликов П1a» при истинных 2,0 %: P = {pct(binom_cdf(1, 200, 0.02), 1)}; при 1,2 %: {pct(binom_cdf(1, 200, 0.012), 1)}")
    p(f"  Правило 04/06: «≤ 2 оплат на 60 брифов» при 10 %: {pct(binom_cdf(2, 60, 0.10), 1)}, при 7,5 %: {pct(binom_cdf(2, 60, 0.075), 1)},"
      f" при 3 %: {pct(binom_cdf(2, 60, 0.03), 1)}")
    # Байес: Beta-Binomial
    p("  Байесовская оценка бриф → оплата (Jeffreys Beta(0,5; 0,5)), 90 % интервал и P(p < 3 %):")
    for x, nn in ((2, 60), (6, 60), (13, 129), (16, 129), (20, 250), (50, 500), (35, 500), (15, 500)):
        a, b = x + 0.5, nn - x + 0.5
        p(f"    {x} из {nn}: среднее {a / (a + b):.1%}, 90 % ДИ {beta_ppf(0.05, a, b):.1%}–{beta_ppf(0.95, a, b):.1%},"
          f" P(p < 3 %) = {beta_cdf(0.03, a, b):.1%}, P(p < 6 %) = {beta_cdf(0.06, a, b):.1%}")
    # фиксированные миры: только шум
    for lab, P0 in (("base команды", team_params("base")), ("поправленная base (A.5, без события)", Qpt)):
        rng = RNG(SEED + 7)
        k1 = k2 = k3 = w2 = doff = 0
        tp = []
        c24 = []
        c24v1 = []
        for _ in range(n_fixed):
            res, info = run_world(P0, rng)
            tp.append(info["test_pd"])
            k1 += info["trig1"] is not None
            k2 += info["kill2"] is not None
            k3 += info["kill3"] is not None
            w2 += info["stop_w2"]
            doff += info["direct_off"]
            c24.append(res["V0"][24])
            c24v1.append(res["V1"][24])
        nf = n_fixed
        p(f"  Фиксированный мир «{lab}», {fmt(nf)} повторов шума: оплат теста P10/P50/P90 = {quant(tp, .1):.0f}/{quant(tp, .5):.0f}/{quant(tp, .9):.0f};"
          f" KILL продакта (V1) {pct(k1 / nf)}; KILL V2 {pct(k2 / nf, 1)}; KILL V3 {pct(k3 / nf, 1)}; волна 2 отменена {pct(w2 / nf, 1)};"
          f" Директ выключен {pct(doff / nf)}; кэш 24: V0 среднее {sum(c24) / nf / 1e3:+.0f}, V1 {sum(c24v1) / nf / 1e3:+.0f} тыс. ₽")


def section_E():
    p("\n== E. Скоринг (docs/methodology/scoring.md)")
    W8 = [20, 20, 15, 15, 10, 10, 10]
    for lab, k, owner in (("предварительный (scores.yaml)", [3, 2, 5, 2, 4, 4, 3], True),
                          ("фактический", [4, 1, 4, 2, 4, 3, 2], True),
                          ("нижняя граница", [3, 1, 3, 1, 4, 3, 2], True),
                          ("верхняя граница", [4, 2, 4, 2, 5, 4, 3], True)):
        b = sum(w * s for w, s in zip(W8, k)) / 5
        p(f"  {lab}: K = {k} → {b:.0f}" + (f", с «!» → {b + 5:.0f}" if owner else ""))


if __name__ == "__main__":
    QPT, QPTG = section_A()
    SM, X, I, W = section_B(N_MC)
    section_B5(max(2000, N_MC // 5))
    section_C(X, W, QPT)
    section_D(max(2000, N_MC // 5), QPT)
    section_E()
    print("\n".join(out))
