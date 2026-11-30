#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Y09 «РСЯ: долги, приставы и банкротство» — расчёты для 01-market.md.

Что считает:
  1. Калибровка Букварикса («Весь мир», архив) к Wordstat РФ по 8 якорям (урок 39).
  2. Спрос по 5 кластерам (+ смежный финансовый CPA-кластер): Σ «!точных» частот
     уникальных фраз (дедупликация по мультимножеству слов) × k — нижняя граница;
     доли интентов (инфо / документ / калькулятор / проверка / навигация-гос /
     коммерция-юр / коммерция-фин) взвешены «!точными» частотами.
  3. Сезонность и тренд по 4 рядам Wordstat (24–25 мес.).
  4. Трафик по C9 (ADR-0014, Y-block-screen): блог 500 стр. (200 в мес. 1, +100 в мес. 2–4),
     ставка 7,1 → 17,5 поисковых визитов/стр./мес по возрасту страницы, поправка на нулевые
     клики, потолок 10–20 % доступного спроса, сезонность и тренд.
  5. Доход: РСЯ (RPM × cookie-поправка, рамп 50/75 %) + CPA (лиды БФЛ, фин. офферы).
  6. TAM / SAM / SOM.

Запуск (из корня репозитория):  python3 -I docs/02-research/Y09-debts-bankruptcy/scripts/y09_market.py
Выход: печать таблиц + data/y09_market_out.json (для финансиста/кванта).
Только stdlib, пути от Path(__file__).
"""

import csv
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                       # docs/02-research/Y09-debts-bankruptcy
REPO = ROOT.parents[2]                   # корень репозитория
WS_RAW = REPO / "data" / "wordstat" / "raw"
BX_DIR = ROOT / "data" / "bukvarix"
OUT = ROOT / "data" / "y09_market_out.json"

# ---------------------------------------------------------------- 1. калибровка
ANCHORS = {  # Wordstat РФ, 30 дней (data/wordstat/summary.csv)
    "банкротство физических лиц": 191426,
    "списать долги": 120711,
    "проверить задолженность у приставов": 48430,
    "банкротство через мфц условия": 10165,
    "исполнительное производство что делать": 8342,
    "последствия банкротства физического лица": 7226,
    "жалоба на пристава образец": 4278,
    "снять запрет на выезд": 2364,
}


def calibration():
    seeds = json.loads((BX_DIR / "seeds.json").read_text(encoding="utf-8"))
    z = {s["seed"]: s["broad_seed"] for c in seeds if c["cluster"] == "Z_anchors" for s in c["per_seed"]}
    rows = []
    for ph, ws in ANCHORS.items():
        bx = z.get(ph, 0)
        if bx:
            rows.append((ph, ws, bx, ws / bx))
    geo = math.exp(sum(math.log(r[3]) for r in rows) / len(rows))
    return geo, rows, seeds


# ---------------------------------------------------------------- 2. классификация
OFFTOPIC = re.compile(
    r"впуск|выпуск|отоплен|солнечн|канализ|сантех|манометр|водоснаб|тепл\w* пол|гребенк|ливнев|"
    r"порно|фильм|сериал|шоп|shop|\bfar\b|кэш|двигател|радиатор|распредел|насос|кот[её]л|бойлер|"
    r"коллектор\w* (для|на|с) |исполнительн\w* документац|исполнительн\w* схем|исполнительн\w* директор|"
    r"исполнительн\w* власт|исполнительск\w* дисциплин|исполнительн\w* комитет|кто производ|дебиторск|"
    r"кредиторск|проводк|бухгалтер|игра|фото|картинк|скачать бесплатно|песн|аниме|магнит|"
    r"коллектор\w* (аккумулятор|электр|двигат|генерат|ваз|лада|авто)"
)
DEBT_FOR_COLLECTOR = re.compile(
    r"долг|кредит|займ|мфо|банк|агентств|звон|жалоб|закон|реестр|должник|взыск|фссп|пристав|угрож|"
    r"сбер|втб|альфа|феникс|эос|фабула|пкб|т банк|тинькофф|совком|хоум|отп|почта|юрист|антиколлект|230|"
    r"номер|телефон|приезж|пишут|прав|можно|имеют|что делать|как |ночью|родствен|работ|смс|сообщен|"
    r"угроз|полици|прокуратур|защит|отказ|список|перечень|лиценз"
)
FIN_PRODUCT = re.compile(r"кредит|займ|заём|микрозайм|рефинанс|карт")
FIN_ACTION = re.compile(
    r"рефинанс|на карт|взять|получить|оформить|одобр|с плох|плохой кредит|консолид|доктор|исправ|улучш|"
    r"онлайн займ|займ онлайн|срочно|быстр|без отказ|без провер|наличн"
)

BARE_FIN = {"микрозайм", "микрозаймы", "мфо", "займ", "займы", "микрозайм онлайн", "мфо займ"}

CLUSTER_RULES = [  # приоритет сверху вниз
    ("K5_check", re.compile(
        r"((провер|узна|посмотр|найти|поиск|база|банк данных|сведени)\w*.*(задолж|долг|банкрот|запрет|арест|"
        r"кредитн\w* истор|бки|исполнительн\w* производ|реестр банкрот))|"
        r"((задолж|долг|банкрот|запрет|кредитн\w* истор)\w*.*(провер|узна|посмотр|найти|поиск))|"
        r"кредитн\w* истори|кредитн\w* рейтинг|^бки|\bбки\b|реестр банкрот|ефрсб|федресурс")),
    ("K4_bankruptcy", re.compile(
        r"банкрот|финансов\w* управляющ|арбитражн\w* управляющ|внесудебн|списа\w* долг|списани\w* долг|"
        r"спиш\w* .*долг|списыва\w*|мораторн|реструктуризац\w* долг")),
    ("K3_collectors", re.compile(r"коллектор|антиколлект|230.?фз")),
    ("K1_fssp", re.compile(
        r"пристав|фссп|уфссп|\bосп\b|\bросп\b|исполнительн|исполнительск|судебн\w* приказ|запрет\w* на выезд|"
        r"выезд за границ|арест\w*|прожиточн|алимент")),
    ("K2_credit_mfo", re.compile(
        r"кредит|займ|заём|микрозайм|мфо|просроч|каникул|реструктуризац|исков\w* давност|рефинанс|"
        r"\bдолг(а|у|ом|е|и|ов|ам|ами|ах)?\b")),
]

INTENT_RULES = [
    ("nav_gov", re.compile(
        r"официальн|\bсайт|госуслуг|личный кабинет|телефон|адрес|горяч\w* лини|приложени|ефрсб|федресурс|"
        r"картотек|kad|банк данных|банк исполнительн|коммерсант|^(судебные )?приставы$|режим работы|часы при[её]ма|\bосп\b|\bросп\b|отдел\w* судебн|"
        r"^фссп$|^фссп (россии|рф)$|^уфссп$|^бки$|^нбки$|оплат\w* (задолж|долг|фссп)|^коллектор\w*$|"
        r"^коллектор\w* (сбербанк|втб|альфа|т банк|тинькофф)|^фссп (сайт|база|сервисы|официальный)$|"
        r"^(сайт|база|сервисы) фссп$|^фссп( россии)? официальный")),
    ("legal_comm", re.compile(
        r"юрист|адвокат|консультац|юридическ\w* (помощ|услуг|компан|фирм)|услуг|под ключ|\bцена\b|цены|"
        r"стоимост|сколько сто|компани|фирм|заказать|помощь в|антиколлект|центр банкрот|арбитражн\w* управляющ\w* (цена|услуг)")),
    ("template", re.compile(r"образец|образцы|бланк|шаблон|заявлени|жалоб|ходатайств|возражени|форма\b|пример")),
    ("calc", re.compile(r"калькулятор|рассчита|расч[её]т|сколько (спиш|удерж|процент|могут списать|снимают с)")),
    ("check", re.compile(r"провер|узна|посмотр|найти|поиск")),
]


def norm_key(p):
    return " ".join(sorted(p.split()))


def classify(phrase):
    p = phrase.lower().replace("ё", "е")
    if OFFTOPIC.search(p):
        return None
    if "коллектор" in p and not DEBT_FOR_COLLECTOR.search(p):
        return None
    cluster = None
    for name, rx in CLUSTER_RULES:
        if rx.search(p):
            cluster = name
            break
    if cluster is None:
        return None
    if p in BARE_FIN:
        return cluster, "fin_comm"
    if FIN_PRODUCT.search(p) and FIN_ACTION.search(p) and "каникул" not in p and "банкрот" not in p:
        return cluster, "fin_comm"
    for name, rx in INTENT_RULES:
        if rx.search(p):
            return cluster, name
    return cluster, "info"


def load_bukvarix():
    """Все уникальные фразы всех файлов Букварикса, дедупликация по мультимножеству слов (max exact)."""
    best = {}
    for f in sorted(BX_DIR.glob("*.csv")):
        if f.name == "summary.csv":
            continue
        with f.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh, delimiter=";"):
                k = norm_key(r["phrase"].lower())
                ex = int(r["exact_world"])
                if k not in best or ex > best[k][1]:
                    best[k] = (r["phrase"], ex, int(r["broad_world"]))
    return list(best.values())


def demand_by_cluster(rows, k):
    agg, fin_adjacent, top = {}, 0, {}
    for phrase, ex, _br in rows:
        c = classify(phrase)
        if c is None:
            continue
        cl, it = c
        # «займ на карту» и т. п. — смежный фин. кластер, в ядро Y09 не входит
        if it == "fin_comm" and cl == "K2_credit_mfo" and re.search(r"займ|заём|на карт", phrase) \
                and not re.search(r"долг|просроч|не платить|мфо долг", phrase):
            fin_adjacent += ex
            continue
        agg.setdefault(cl, {}).setdefault(it, 0)
        agg[cl][it] += ex
        top.setdefault(cl, []).append((ex, phrase, it))
    res = {}
    for cl, d in agg.items():
        tot = sum(d.values())
        res[cl] = {"total_exact_world": tot, "total_ru": tot * k,
                   "shares": {it: v / tot for it, v in sorted(d.items(), key=lambda x: -x[1])},
                   "top": sorted(top[cl], reverse=True)[:12]}
    return res, fin_adjacent * k


# ---------------------------------------------------------------- 3. Wordstat: головы и динамика
def load_ws():
    heads, dyn = {}, {}
    for fid in ("R09", "R09x", "R10", "R10x"):
        d = json.loads((WS_RAW / ("%s.json" % fid)).read_text(encoding="utf-8"))
        for ph, v in d["phrases"].items():
            heads[ph] = (fid, v["top"]["total_count"], v.get("seasonality"))
            if "dynamics" in v:
                dyn[ph] = [(x["date"][:7], x["count"]) for x in v["dynamics"]]
    return heads, dyn


def ws_commercial_share(fid, phrase):
    """Strict-коммерческая доля подфраз топ-50 Wordstat (как в «днях 0»)."""
    d = json.loads((WS_RAW / ("%s.json" % fid)).read_text(encoding="utf-8"))
    res = d["phrases"][phrase]["top"]["results"]
    sub = res[1:] if len(res) > 1 else res
    tot = sum(r["count"] for r in sub)
    rx = INTENT_RULES[1][1]
    com = sum(r["count"] for r in sub if rx.search(r["phrase"]))
    nav = sum(r["count"] for r in sub if INTENT_RULES[0][1].search(r["phrase"]))
    return tot, com, nav


def seasonality(dyn):
    """Индексы месяца (1..12): каждый ряд (24–25 мес.) делится на свой лог-линейный тренд,
    отношения усредняются по одноимённым месяцам, затем взвешиваются средним объёмом ряда
    и нормируются к среднему 1,0. Так падение «банкротство физических лиц» (−22 % г/г)
    не завышает осенние месяцы. Тренд г/г — последние 12 мес. к предыдущим 12."""
    idx = {m: 0.0 for m in range(1, 13)}
    wsum = 0.0
    yoy = []
    for ph, series in dyn.items():
        n = len(series)
        xs = list(range(n))
        ys = [math.log(c) for _, c in series]
        xm, ym_ = sum(xs) / n, sum(ys) / n
        b = sum((x - xm) * (y - ym_) for x, y in zip(xs, ys)) / sum((x - xm) ** 2 for x in xs)
        a = ym_ - b * xm
        ratios = {}
        for x, (ym, c) in zip(xs, series):
            ratios.setdefault(int(ym[5:7]), []).append(c / math.exp(a + b * x))
        r = {m: sum(v) / len(v) for m, v in ratios.items()}
        norm = sum(r.values()) / len(r)
        w = sum(c for _, c in series[-12:]) / 12
        wsum += w
        for m in range(1, 13):
            idx[m] += w * r.get(m, norm) / norm
        last12, prev12 = series[-12:], series[-24:-12]
        if len(prev12) == 12:
            yoy.append((ph, sum(c for _, c in last12) / sum(c for _, c in prev12) - 1, w))
    idx = {m: v / wsum for m, v in idx.items()}
    trend = sum(y * w for _, y, w in yoy) / sum(w for _, _, w in yoy)
    return idx, trend, yoy


# ---------------------------------------------------------------- 4. трафик по C9
YANDEX_SHARE = 0.59          # Метрика «Резюмейка» (benchmark-resumake.md)
CTR_ORG = 0.75               # органический клик на показ (Y01 01-market §3.3)
BENCH_ZC = 0.25              # нулевые клики в нише бенчмарка (y01_seo)
RATE_BASE = [(1, 7.1), (3, 10.0), (6, 12.0), (12, 15.0), (24, 17.5)]      # Y-block-screen §1
MATURITY_OPT = [(1, 0.6), (3, 1.0), (6, 1.1), (12, 1.25), (24, 1.35)]     # y01_seo base
START_MONTH = 1              # мес. 1 = январь 2027 [оценка: запуск после Y01a]

SCEN = {
    #        ZC     YMYL  cap   rate source  trend override
    "pess": {"zc": 0.45, "ymyl": 0.6, "cap": 0.10, "rate": "base", "trend": -0.15},
    "base": {"zc": 0.35, "ymyl": 1.0, "cap": 0.10, "rate": "base", "trend": None},
    "opt":  {"zc": 0.25, "ymyl": 1.0, "cap": 0.20, "rate": "opt",  "trend": 0.0},
}


def interp(points, x):
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def pages_added(m):
    return {1: 200, 2: 100, 3: 100, 4: 100}.get(m, 0)


def traffic(scen, accessible_demand, season_idx, trend_ws, months=36):
    s = SCEN[scen]
    trend = trend_ws if s["trend"] is None else s["trend"]
    cohorts = []
    out = []
    for m in range(1, months + 1):
        if pages_added(m):
            cohorts.append((m, pages_added(m)))
        v = 0.0
        for born, n in cohorts:
            age = m - born + 1
            if s["rate"] == "base":
                r = interp(RATE_BASE, age)
            else:
                r = 25.0 * interp(MATURITY_OPT, age)
            v += n * r
        v *= (1 - s["zc"]) / (1 - BENCH_ZC) * s["ymyl"]
        cal_m = (START_MONTH + m - 2) % 12 + 1
        si = season_idx[cal_m]
        tr = (1 + trend) ** ((m - 1) / 12)
        v *= si * tr
        cap = s["cap"] * accessible_demand * si * tr * CTR_ORG * (1 - s["zc"]) / YANDEX_SHARE
        out.append({"m": m, "pages": sum(n for _, n in cohorts), "visits": min(v, cap),
                    "uncapped": v, "cap": cap, "capped": v > cap})
    return out


# ---------------------------------------------------------------- 5. монетизация
RPM = {"pess": 70, "base": 150, "opt": 300}     # ₽ / 1 000 визитов до cookie, см. 01-market §5
COOKIE = 0.8                                     # урок 21
RSYA_RAMP = {1: 0.0, 2: 0.5, 3: 0.75}            # y01_finance: доход с мес. 2, рамп 50/75 %

# CPA: лиды БФЛ (юристы по банкротству) и финансовые офферы — параметры [оценка], см. 01-market §6
CPA = {
    #           доля визитов на «БФЛ-страницах», CR в форму, квалификация, выплата за квал. лид, ₽
    "pess": {"bfl_share": 0.30, "cr": 0.003, "qual": 0.20, "pay": 500,  "fin_rpm": 15},
    "base": {"bfl_share": 0.40, "cr": 0.007, "qual": 0.30, "pay": 1000, "fin_rpm": 40},
    "opt":  {"bfl_share": 0.50, "cr": 0.012, "qual": 0.40, "pay": 2000, "fin_rpm": 100},
}
CPA_START = 3     # мес. подключения партнёрок [оценка]


def cpa_erpm(scen):
    c = CPA[scen]
    bfl = 1000 * c["bfl_share"] * c["cr"] * c["qual"] * c["pay"]
    return bfl, c["fin_rpm"], bfl + c["fin_rpm"]


def revenue(scen, tr):
    rows = []
    bfl, fin, tot_cpa = cpa_erpm(scen)
    for t in tr:
        ramp = RSYA_RAMP.get(t["m"], 1.0)
        rsya = t["visits"] / 1000 * RPM[scen] * COOKIE * ramp
        cpa = t["visits"] / 1000 * tot_cpa if t["m"] >= CPA_START else 0.0
        rows.append({"m": t["m"], "visits": t["visits"], "rsya": rsya, "cpa": cpa})
    return rows


# ---------------------------------------------------------------- main
ACCESS_W = {  # доля спроса интента, которую реально может забрать инфо-сайт [оценка], 01-market §3
    "info": 1.0, "template": 1.0, "calc": 1.0, "legal_comm": 0.5, "check": 0.2,
    "nav_gov": 0.0, "fin_comm": 0.0,
}
CLUSTER_NAMES = {
    "K1_fssp": "ФССП / приставы / исп. производство",
    "K2_credit_mfo": "Долги по кредитам и МФО",
    "K3_collectors": "Коллекторы",
    "K4_bankruptcy": "Банкротство и списание долгов",
    "K5_check": "Проверка долгов / КИ / реестров",
}


def fmt(x):
    return "{:,.0f}".format(x).replace(",", " ")


def main():
    k, anchors, _ = calibration()
    print("1. Калибровка Букварикс → Wordstat РФ")
    for ph, ws, bx, kk in anchors:
        print("   %-42s WS %8s  BX %8s  k=%.2f" % (ph, fmt(ws), fmt(bx), kk))
    print("   k (геом. среднее) = %.3f; диапазон %.2f–%.2f" % (k, min(a[3] for a in anchors), max(a[3] for a in anchors)))

    rows = load_bukvarix()
    dem, fin_adj = demand_by_cluster(rows, k)
    print("\n2. Спрос по кластерам (Σ «!точных», дедуп., × k), доли интентов")
    total = 0
    acc_total = 0
    acc_by = {}
    for cl in ("K1_fssp", "K2_credit_mfo", "K3_collectors", "K4_bankruptcy", "K5_check"):
        d = dem[cl]
        total += d["total_ru"]
        acc = d["total_ru"] * sum(ACCESS_W[it] * sh for it, sh in d["shares"].items())
        acc_by[cl] = acc
        acc_total += acc
        sh = ", ".join("%s %.1f%%" % (it, 100 * v) for it, v in d["shares"].items())
        print("   %-40s %10s /мес; доступно %9s | %s" % (CLUSTER_NAMES[cl], fmt(d["total_ru"]), fmt(acc), sh))
        for ex, ph, it in d["top"][:6]:
            print("        %8s  %-55s [%s]" % (fmt(ex * k), ph, it))
    print("   ИТОГО ядро Y09: %s показов/мес (нижняя граница); доступно инфо-сайту: %s" % (fmt(total), fmt(acc_total)))
    print("   Смежный фин. кластер «займы на карту» (не ядро): %s" % fmt(fin_adj))

    # интенты по всему ядру
    agg_it = {}
    for cl, d in dem.items():
        for it, sh in d["shares"].items():
            agg_it[it] = agg_it.get(it, 0) + sh * d["total_ru"]
    print("   Интенты по ядру: " + ", ".join("%s %.1f%%" % (it, 100 * v / total)
                                           for it, v in sorted(agg_it.items(), key=lambda x: -x[1])))

    # оценка «сверху»: широкие частоты голов (Букварикс × k; Wordstat, где есть)
    seeds = json.loads((BX_DIR / "seeds.json").read_text(encoding="utf-8"))
    hb = {x["seed"]: x["broad_seed"] for c in seeds for x in c["per_seed"]}
    UPPER = {
        "K1_fssp + K5_check": ["приставы", "фссп", "исполнительное производство"],
        "K2_credit_mfo": ["микрозайм", "мфо", "кредитные каникулы", "реструктуризация кредита", "просрочка по кредиту"],
        "K3_collectors": ["коллекторы долги", "звонят коллекторы", "коллекторское агентство", "жалоба на коллекторов"],
        "K4_bankruptcy": ["банкротство", "списание долгов", "финансовый управляющий"],
        "K5 (КИ)": ["кредитная история", "бки"],
    }
    print("\n2a. Оценка «сверху» по головам (широкая частота × k; головы пересекаются слабо, но включают нецелевое)")
    for cl, hs in UPPER.items():
        v = sum(hb.get(h, 0) for h in hs) * k
        print("   %-22s %10s  (%s)" % (cl, fmt(v), ", ".join("%s %s" % (h, fmt(hb.get(h, 0) * k)) for h in hs)))

    heads, dyn = load_ws()
    print("\n3. Strict-коммерция в топ-50 Wordstat (подфразы без головы)")
    for fid, ph in (("R10", "банкротство физических лиц"), ("R10x", "списать долги"),
                    ("R09x", "проверить задолженность у приставов"), ("R09", "исполнительное производство что делать"),
                    ("R10x", "банкротство через мфц условия"), ("R10x", "последствия банкротства физического лица"),
                    ("R09x", "жалоба на пристава образец"), ("R10x", "банкротство физических лиц стоимость"),
                    ("R09x", "юрист по исполнительному производству")):
        tot, com, nav = ws_commercial_share(fid, ph)
        print("   %-45s Σподфраз %8s  комм. %6.2f%%  нав. %6.2f%%" % (ph, fmt(tot), 100 * com / tot if tot else 0, 100 * nav / tot if tot else 0))

    sidx, trend, yoy = seasonality(dyn)
    print("\n4. Сезонность (взвеш. индекс месяца) и тренд")
    print("   " + "  ".join("%d:%.2f" % (m, sidx[m]) for m in range(1, 13)))
    for ph, y, w in yoy:
        print("   г/г %-42s %+.1f%% (вес %s)" % (ph, 100 * y, fmt(w)))
    print("   Взвешенный тренд г/г: %+.1f%%" % (100 * trend))

    print("\n5. Трафик по C9 (визитов/мес из поиска, Яндекс+Google), доход")
    out = {"k": k, "demand": {cl: {"total_ru": d["total_ru"], "accessible": acc_by.get(cl, 0), "shares": d["shares"]}
                              for cl, d in dem.items()},
           "total_core": total, "accessible_total": acc_total, "fin_adjacent": fin_adj,
           "season_idx": sidx, "trend": trend, "scenarios": {}}
    for sc in ("pess", "base", "opt"):
        tr = traffic(sc, acc_total, sidx, trend)
        rv = revenue(sc, tr)
        bfl, fin, tot_cpa = cpa_erpm(sc)
        pick = {m: rv[m - 1] for m in (1, 3, 6, 12, 24, 36)}
        print("   [%s] RPM эфф. %d ₽; CPA eRPM %d ₽ (БФЛ %d + фин %d); потолок %s визитов (м12)"
              % (sc, RPM[sc] * COOKIE, tot_cpa, bfl, fin, fmt(tr[11]["cap"])))
        for m, r in pick.items():
            print("     м%-2d визитов %7s  РСЯ %7s ₽  CPA %8s ₽  итого %8s ₽%s"
                  % (m, fmt(r["visits"]), fmt(r["rsya"]), fmt(r["cpa"]), fmt(r["rsya"] + r["cpa"]),
                     "  (потолок)" if tr[m - 1]["capped"] else ""))
        y1 = sum(r["rsya"] + r["cpa"] for r in rv[:12])
        y2 = sum(r["rsya"] + r["cpa"] for r in rv[12:24])
        y1r = sum(r["rsya"] for r in rv[:12])
        print("     Год 1: %s ₽ (РСЯ %s), год 2: %s ₽" % (fmt(y1), fmt(y1r), fmt(y2)))
        out["scenarios"][sc] = {"traffic": tr, "revenue": rv, "rpm_eff": RPM[sc] * COOKIE,
                                "cpa_erpm": tot_cpa, "bfl_erpm": bfl, "fin_erpm": fin,
                                "y1": y1, "y2": y2, "y1_rsya": y1r}

    print("\n6. TAM / SAM / SOM")
    for sc in ("pess", "base", "opt"):
        zc = SCEN[sc]["zc"]
        clicks_all = total * CTR_ORG * (1 - zc)
        clicks_acc = acc_total * CTR_ORG * (1 - zc)
        rpm = RPM[sc] * COOKIE
        _, _, cpa = cpa_erpm(sc)
        tam = clicks_all * rpm / 1000
        sam = clicks_acc * (rpm + cpa) / 1000
        som12 = out["scenarios"][sc]["revenue"][11]
        som24 = out["scenarios"][sc]["revenue"][23]
        print("   [%s] TAM(РСЯ, все клики ядра) %s ₽/мес; SAM(доступные клики, РСЯ+CPA) %s ₽/мес; "
              "SOM м12 %s ₽/мес, м24 %s ₽/мес"
              % (sc, fmt(tam), fmt(sam), fmt(som12["rsya"] + som12["cpa"]), fmt(som24["rsya"] + som24["cpa"])))
        out["scenarios"][sc].update({"tam": tam, "sam": sam, "clicks_all": clicks_all, "clicks_acc": clicks_acc})

    # рынок лидов БФЛ (контекст для CPA)
    bankr_2025 = 567997          # Федресурс, судебные банкротства граждан и ИП 2025
    bankr_2026_run = 402500 / 9 * 12
    for share, cac in ((0.6, 20402), (0.7, 30000), (0.8, 42925)):
        print("   Рынок привлечения клиентов БФЛ [оценка]: %s дел × %.0f%% через юрфирмы × %s ₽/договор = %.1f млрд ₽/год"
              % (fmt(bankr_2026_run), share * 100, fmt(cac), bankr_2026_run * share * cac / 1e9))
    out["bfl_market"] = {"bankr_2025": bankr_2025, "bankr_2026_run": bankr_2026_run}

    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print("\nЗаписано: %s" % OUT.relative_to(REPO))


if __name__ == "__main__":
    main()
