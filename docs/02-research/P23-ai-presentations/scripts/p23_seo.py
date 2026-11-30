#!/usr/bin/env python3
"""P23 PIVOT «презентация под ключ: делает ИИ, проверяем мы» (1 190–4 990 ₽): маркетинговая модель.

Разделы вывода:
  1. Семантическое ядро (Wordstat P23 / P23x, РФ, 30 дней): кластеры, strict-коммерческая доля, мусор в «цена/купить».
  2. Сезонность (Wordstat «презентация онлайн», 09.2025–08.2026) и SEO-прогноз по C9 на 24 мес.
     (блог 500 стр. волнами + посадочные + инструменты; потолок 10/15/20 % спроса кластера).
  3. Воронка SEO «визит → бриф (бесплатное превью) → оплата».
  4. Яндекс.Директ: формулы, безубыточный CPC, предел C3, сетка CAC, требуемая конверсия при CPC.
  5. Сценарии CPC 30 / 80 / 150 ₽ (+ факт из прогноза Директа, если он выгружен).
  6. План теста 50 000 ₽, мощность, стоп-пороги (точный биномиальный расчёт).
  7. Ёмкость поиска. 8. VK Реклама и РСЯ-ретаргетинг.

Запуск из корня репозитория:
    python3 -I docs/02-research/P23-ai-presentations/scripts/p23_seo.py \
        > docs/02-research/P23-ai-presentations/data/p23_seo_output.txt
Помесячный SEO-прогноз пишется в data/p23_seo_forecast.csv.

ПЕРЕСЧЁТ ПО ПРОГНОЗУ ДИРЕКТА: CPC берутся из data/direct/forecast.csv (строки P23, объём 100/85/62 % = pess/base/opt)
  по группам CAMPS (П1a заказ strict, П1b купить, П2 бизнес, П3 оформить). Новый прогноз: положить .xls в data/direct/raw/,
  python3 tools/direct_forecast.py, перезапустить скрипт. Новые фразы — дописать в CAMPS.
  Ручной пересчёт: CAC = CPC × 1,22 / (CR клик→бриф × CR бриф→оплата); C3-предел CPC = CR × CR × LTV90 / 1,22.
Только stdlib, без абсолютных путей.
"""
import csv
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDEA = HERE.parent
ROOT = IDEA.parent.parent.parent
WS = ROOT / "data/wordstat/raw"
DIRECT_CSV = ROOT / "data/direct/forecast.csv"
PHRASES_TXT = IDEA / "direct-phrases.txt"
OUT_CSV = IDEA / "data/p23_seo_forecast.csv"

VAT = 1.22              # CPC прогноза Директа — без НДС; касса = ×1,22
TEST_BUDGET = 50_000    # ₽ касса с НДС (C2)
SCEN = ("pess", "base", "opt")


# ============================================================ 0. Данные Wordstat
def _load(fid):
    return json.loads((WS / f"{fid}.json").read_text(encoding="utf-8"))["phrases"]


_CACHE = {}


def top(fid, seed):
    if fid not in _CACHE:
        _CACHE[fid] = _load(fid)
    return _CACHE[fid][seed]["top"]


def ws(fid, seed, sub=None):
    t = top(fid, seed)
    if sub is None:
        return t["total_count"]
    for r in t["results"]:
        if r["phrase"] == sub:
            return r["count"]
    raise KeyError(sub)


def assoc(fid, seed, phrase):
    for r in top(fid, seed)["associations"]:
        if r["phrase"] == phrase:
            return r["count"]
    raise KeyError(phrase)


def stems(phrase):
    """Грубая лемматизация: первые 5 букв слова (Wordstat не различает словоформы и предлоги)."""
    stop = {"в", "на", "для", "по", "к", "с", "и", "из", "о", "за", "без"}
    return frozenset(w[:5] for w in re.findall(r"[a-zа-яё0-9]+", phrase.lower()) if w not in stop)


def dedup_sum(fid, seed, pattern, exclude_head=True):
    """Сумма подфраз топ-50, подходящих под regex, без двойного счёта вложенных фраз:
    фраза пропускается, если её набор слов содержит набор уже учтённой фразы (она внутри неё)."""
    t = top(fid, seed)
    head = stems(t["phrase"])
    picked, total, parts = [], 0, []
    rows = sorted(t["results"], key=lambda r: -r["count"])
    for r in rows:
        s = stems(r["phrase"])
        if exclude_head and s == head:
            continue
        if not re.search(pattern, r["phrase"]):
            continue
        if any(p <= s for p in picked):
            continue
        picked.append(s)
        total += r["count"]
        parts.append((r["phrase"], r["count"]))
    return total, parts


# ============================================================ 1. Семантическое ядро
SUPPLY = r"ваканс|работа|фриланс|за деньги|где брать|продава|удален|^делать презентации|делаю"
BUY_NOISE = r"кликер|проектор|пульт|доск|стенд|айфон|iphone|кино|альбом|лото|игр|бегемот"
BUY_READY = r"шаблон|класс|егэ|по физике|по математике|по изо|по вероятности|звуков|конспект|программу подготовки"
BRANDS = r"гамма|gamma|slidy|slides|сократик|kimi|slidepoint|canva|tome|wepik|prezo|powerpoint|гамма апп"
SCHOOL_TEXT = r"по теме текст|по русскому|класс|собственный текст|части текста|написать текст по|текст доклада по"
DESIGN_SCHOOL = r"технолог|професс|на тему|виды дизайна|архитектур|ландшафт|интерьер|одежды|человека|промышленный|графический|веб дизайн|основы дизайна|про дизайн|курс|обучение|дизайн проекта"
COMPANY_NOISE = r"игр|мелоди|картинки|логика"
AI_ONLINE = r"ии|нейросет|с помощью"
UTIL_ONLINE = r"перевести|конверт|пдф|открыт|сжать|гугл|повер|поинт|powerpoint"

BUY_CUSTOM_SHARE = {"pess": 0.3, "base": 0.5, "opt": 0.7}  # доля «заказ/под ключ» в голой «купить презентацию» [оценка]


def core():
    """Кластеры: код → dict(name, intent, page, demand, parts, paid_ok)."""
    # --- K1 Заказ под ключ (strict)
    zak = ws("P23x", "заказать презентацию")
    naz = ws("P23x", "презентация на заказ")
    naz_supply, naz_sup_parts = dedup_sum("P23x", "презентация на заказ", SUPPLY)
    buy = ws("P23x", "купить презентацию")
    buy_noise, _ = dedup_sum("P23x", "купить презентацию", BUY_NOISE)
    buy_ready, _ = dedup_sum("P23x", "купить презентацию", BUY_READY)
    buy_naz = ws("P23x", "купить презентацию", "купить презентация на заказ")  # уже внутри «на заказ»
    buy_net = buy - buy_noise - buy_ready - buy_naz
    price_comm = ws("P23x", "презентация цена", "презентация цена за слайд") + \
        ws("P23x", "презентация цена", "разработка презентации цена")
    comp_dev = ws("P23x", "презентация компании", "разработка презентации компании")
    k1_strict = zak + (naz - naz_supply - buy_naz) + price_comm + comp_dev
    k1 = {
        "заказать презентацию": zak,
        "презентация на заказ − исполнители ищут работу − «купить … на заказ»": naz - naz_supply - buy_naz,
        "презентация цена: «за слайд», «разработка … цена»": price_comm,
        "разработка презентации компании": comp_dev,
    }
    k1b = {"купить презентацию − железо/iPhone/музыка − готовые школьные/шаблоны − «на заказ»": buy_net}
    # --- K2 Бизнес-поводы (смешанный: пример/шаблон/сделать)
    comp = ws("P23x", "презентация компании")
    comp_noise, _ = dedup_sum("P23x", "презентация компании", COMPANY_NOISE)
    comp_zak = ws("P23x", "презентация компании", "заказать презентацию компании")
    k2 = {
        "презентация компании − игры/картинки − «заказать»/«разработка» (в K1)": comp - comp_noise - comp_zak - comp_dev,
        "презентация для инвестора": ws("P23x", "презентация для инвестора"),
        "презентация стартапа": ws("P23x", "презентация стартапа"),
        "коммерческое предложение презентация": ws("P23x", "коммерческое предложение презентация"),
        "питч дек": ws("P23x", "питч дек"),
        "презентация для гранта": ws("P23x", "презентация для гранта"),
        "отчет руководителю презентация": ws("P23x", "отчет руководителю презентация"),
        "презентация для тендера": ws("P23x", "презентация для тендера"),
    }
    k2_service = sum(ws("P23x", "презентация компании", s) for s in (
        "сделать презентацию компании", "создать презентацию компании"))
    # --- K3 Учёба (только SEO: п. 10 ст. 7 38-ФЗ)
    k3 = {
        "презентация к курсовой": ws("P23x", "презентация к курсовой"),
        "презентация для защиты диплома": ws("P23x", "презентация для защиты диплома"),
        "презентация к вкр": ws("P23x", "презентация к вкр"),
        "презентация для проекта 9 класс": ws("P23x", "презентация для проекта 9 класс"),
        "индивидуальный проект презентация (ассоциация, × 0,9 на пересечение с «9 класс»)":
            round(assoc("P23x", "сделать презентацию с помощью ии", "индивидуальный проект презентация") * 0.9),
    }
    # --- K4 ИИ-генераторы (небрендовые) и K4b бренды
    nh = ws("P23", "нейросеть для презентаций")
    nh_brand, _ = dedup_sum("P23", "нейросеть для презентаций", BRANDS)
    txt = ws("P23x", "презентация по тексту")
    txt_school, _ = dedup_sum("P23x", "презентация по тексту", SCHOOL_TEXT)
    OVL = 0.85  # пересечения «ии/сгенерировать/по тексту» с «нейросеть …» [оценка]
    k4 = {
        "нейросеть для презентаций − бренды": nh - nh_brand,
        "ии для создания презентаций × 0,85": ws("P23x", "ии для создания презентаций") * OVL,
        "сгенерировать презентацию × 0,85": ws("P23x", "сгенерировать презентацию") * OVL,
        "сделать презентацию с помощью ии × 0,85": ws("P23x", "сделать презентацию с помощью ии") * OVL,
        "презентация по тексту − школьная тема «текст» × 0,85": (txt - txt_school) * OVL,
    }
    k4b = {
        "нейрослайд": ws("P23x", "нейрослайд"),
        "гамма презентации": ws("P23x", "гамма презентации"),
        "gamma app": ws("P23x", "gamma app"),
        "сократик презентации": ws("P23x", "сократик презентации"),
    }
    # --- K5 Шаблоны, фоны, дизайн (DIY)
    des = ws("P23x", "дизайн презентаций")
    des_school, _ = dedup_sum("P23x", "дизайн презентаций", DESIGN_SCHOOL)
    k5 = {
        "шаблоны презентаций": ws("P23x", "шаблоны презентаций"),
        "фон для презентации": ws("P23x", "фон для презентации"),
        "дизайн презентаций − школьный предмет/профессии − «на заказ»/«заказать» (в K1)":
            des - des_school - ws("P23x", "презентация на заказ", "дизайн презентаций на заказ")
            - ws("P23x", "заказать презентацию", "заказать дизайн презентации"),
    }
    # --- K6 Учительский/школьный инфо (отдельно, Y-блок). «для урока» вложен в «к уроку» (предлоги не различаются)
    k6_full = {
        "презентация к уроку (вкл. «для урока» 33 449)": ws("P23x", "презентация к уроку"),
        "презентация для школы": ws("P23x", "презентация для школы"),
        "презентация для детского сада": ws("P23x", "презентация для детского сада"),
    }
    K6_POVOD = 0.02  # доля поводов «открытый урок / аттестация педагога / конкурс» [оценка, не замерено → P23y]
    k6 = {"учительские поводы (открытый урок, аттестация, конкурс) = 2 % × K6-полный [оценка]":
          sum(k6_full.values()) * K6_POVOD}
    # --- K7 «Как сделать / онлайн» без ИИ и утилит
    po = ws("P23", "презентация онлайн")
    po_ai, _ = dedup_sum("P23", "презентация онлайн", AI_ONLINE)
    po_util, _ = dedup_sum("P23", "презентация онлайн", UTIL_ONLINE)
    k7 = {"презентация онлайн − ИИ-подфразы (в K4) − утилиты (конвертеры, открыть, PowerPoint)": po - po_ai - po_util}

    def mk(name, intent, page, parts, paid):
        return dict(name=name, intent=intent, page=page, parts=parts, demand=sum(parts.values()), paid=paid)

    cl = {
        "K1": mk("Заказ под ключ (strict)", "транзакционный",
                 "главная-оффер, «заказать презентацию», «на заказ недорого/срочно», цены, примеры, сравнение", k1, "да"),
        "K1b": mk("«Купить презентацию» (смешанный)", "смешанный: готовый файл / заказ / ИИ-сервис",
                  "та же посадочная «заказать» + FAQ «готовая или под ваш текст»", k1b, "да, с минус-словами"),
        "K2": mk("Бизнес-поводы: компания, инвестор, стартап, КП, питч, грант, отчёт, тендер",
                 "смешанный: пример/шаблон/сделать", "посадочные по поводам + программатик «презентация [отрасль] компании»",
                 k2, "да"),
        "K3": mk("Учёба: курсовая, диплом/ВКР, индивидуальный проект", "смешанный: как оформить / пример / сделать",
                 "посадочные-инструкции + оффер «по вашему тексту»", k3, "НЕТ (п. 10 ст. 7 38-ФЗ, правила Директа)"),
        "K4": mk("ИИ-генераторы (небрендовые) и «по тексту»", "ищут бесплатный генератор",
                 "блог-сравнения + инструменты «план презентации», «текст выступления»", k4, "нет (CR ≪ C3)"),
        "K4b": mk("Бренды генераторов (Нейрослайд, Gamma, Сократик)", "навигационный",
                  "обзоры и сравнения", k4b, "нет (бренды, 14.33 КоАП)"),
        "K5": mk("Шаблоны, фоны, дизайн (DIY)", "информационный/скачать",
                 "библиотека шаблонов PPTX (лид-магнит) + блог", k5, "нет"),
        "K6": mk("Учителя: поводы (открытый урок, аттестация) — ОЦЕНКА", "смешанный",
                 "блог; массовый «к уроку» — в Y-идею", k6, "нет"),
        "K7": mk("Общее «как сделать / онлайн»", "информационный/DIY", "блог-инструкции", k7, "нет"),
    }
    extra = dict(k1_strict=k1_strict, buy=buy, buy_noise=buy_noise, buy_ready=buy_ready, buy_net=buy_net,
                 naz_supply=naz_supply, naz_sup_parts=naz_sup_parts, k2_service=k2_service,
                 price_total=ws("P23x", "презентация цена"), k6_full=sum(k6_full.values()), k6_full_parts=k6_full,
                 nh_brand=nh_brand, txt_school=txt_school, po_ai=po_ai, po_util=po_util, des_school=des_school,
                 comp_noise=comp_noise)
    return cl, extra


# ============================================================ 2. Сезонность и SEO по C9
START = (2026, 12)
HORIZON = 24
YANDEX_SHARE = 841 / 1425   # 0,59 — Метрика «Резюмейка» (benchmark-resumake.md)
CTR_ORG = 0.75              # органический клик на поиск (как в Y01/A09)
BENCH_ZC = 0.25             # нулевые клики в нише бенчмарка
RATE_BASE = [(1, 1425 / 200), (3, 10.0), (6, 12.0), (12, 15.0), (24, 17.5)]  # визитов/стр./мес по возрасту
MATURITY_OPT = [(1, 0.6), (3, 1.0), (6, 1.1), (12, 1.25), (24, 1.35)]      # × 25 визитов/стр. — только opt (ADR-0014)
PESS_K = 0.7                # массовая B2C-тема как у бенчмарка, но новый домен и ≥ 8 клонов с брендом [оценка]
CAP = {"pess": 0.10, "base": 0.15, "opt": 0.20}
TREND = {"pess": 0.0, "base": 0.092, "opt": 0.20}  # «презентация онлайн» YoY +9,2 % (summary.csv); opt — ИИ растёт быстрее [оценка]
TOOL_K = 1.5

BLOG_SPLIT = {"K1": 25, "K1b": 0, "K2": 90, "K3": 90, "K4": 80, "K4b": 20, "K5": 80, "K6": 40, "K7": 75}  # = 500
BLOG_WAVES = {1: 75, 2: 75, 3: 100, 4: 100, 5: 75, 6: 75}  # = 500
LANDINGS = {
    "K1": [(6, 1, "land")],                    # оффер, заказать, на заказ недорого, срочно, цены, примеры/сравнение
    "K1b": [(1, 1, "land")],                   # «купить презентацию: готовая под ваш текст, а не чужой файл»
    "K2": [(12, 1, "land"), (30, 3, "land")],  # 12 поводов; 30 отраслевых «презентация [отрасль] компании»
    "K3": [(8, 1, "land")],                    # ВКР, курсовая, диплом, магистерская, практика, проект 9 кл., 10–11 кл., доклад
    "K4": [(2, 2, "tool")],                    # генератор плана презентации; генератор текста выступления
    "K5": [(1, 2, "tool")],                    # библиотека шаблонов PPTX (каталог)
}
ZC = {"K1": 0.15, "K1b": 0.20, "K2": 0.35, "K3": 0.35, "K4": 0.50, "K4b": 0.60, "K5": 0.40, "K6": 0.45, "K7": 0.55}
ZC_SHIFT = {"pess": 0.10, "base": 0.0, "opt": -0.10}
SEAS_WEIGHT = {"K2": 0.3, "K1": 0.7, "K1b": 0.8}  # доля «учебной» сезонности; остальные кластеры — 1,0 [оценка]


def seasonality():
    """Индекс по «презентация онлайн» 09.2025–08.2026 к среднему за эти 12 мес. (Wordstat P23, dynamics)."""
    d = json.loads((WS / "P23.json").read_text(encoding="utf-8"))["phrases"]["презентация онлайн"]["dynamics"]
    by = {r["date"][:7]: r["count"] for r in d}
    months = ["2025-%02d" % m for m in range(9, 13)] + ["2026-%02d" % m for m in range(1, 9)]
    mean = sum(by[k] for k in months) / 12
    return {int(k[5:]): by[k] / mean for k in months}


def season_for(cl, m, edu):
    w = SEAS_WEIGHT.get(cl, 1.0)
    return 1 + w * (edu[m] - 1)


def interp(points, x):
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def cal(m):
    k = START[1] - 1 + m - 1
    return START[0] + k // 12, k % 12 + 1


def rate(scen, age):
    if scen == "opt":
        return 25.0 * interp(MATURITY_OPT, age)
    return interp(RATE_BASE, age) * (PESS_K if scen == "pess" else 1.0)


def cohorts(cl):
    coh = [(w, n * BLOG_SPLIT[cl] / 500, 1.0) for w, n in BLOG_WAVES.items() if BLOG_SPLIT[cl]]
    coh += [(w, n, TOOL_K if kind == "tool" else 1.0) for n, w, kind in LANDINGS.get(cl, [])]
    return coh


def seo(scen, clusters, edu):
    rows = []
    for m in range(1, HORIZON + 1):
        mon = cal(m)[1]
        row = {"m": m, "period": "%04d-%02d" % cal(m), "pages": 0.0, "visits": 0.0, "raw": 0.0,
               "capped": [], "by_cl": {}}
        tf = (1 + TREND[scen]) ** ((m - 1) / 12)
        for cl, c in clusters.items():
            si = season_for(cl, mon, edu)
            zc = min(max(ZC[cl] + ZC_SHIFT[scen], 0.0), 0.9)
            v = 0.0
            for w, n, k in cohorts(cl):
                if m >= w:
                    v += n * rate(scen, m - w + 1) * k
                    row["pages"] += n
            v *= (1 - zc) / (1 - BENCH_ZC) * si * tf
            cap = CAP[scen] * c["demand"] * CTR_ORG * (1 - zc) * si * tf / YANDEX_SHARE
            vis = min(v, cap)
            if v > cap and v > 0:
                row["capped"].append(cl)
            row["by_cl"][cl] = vis
            row["visits"] += vis
            row["raw"] += v
        rows.append(row)
    return rows


# ============================================================ 3. Воронка и экономика заказа
# Тарифы — 03-product §0: «Учёба» 1 190, «Бизнес» 2 490, «Фирменный» 4 990 ₽; опции +390/+490/+990; средний чек ≈2,1 тыс.
TIERS = {  # средний чек, повтор за 90 дн. (доля покупателей с 2-м заказом / пакетом) [оценка]
    "b2c": {"pess": (1290, 0.05), "base": (1490, 0.10), "opt": (1690, 0.15)},   # «Учёба» + опции
    "mix": {"pess": (1800, 0.10), "base": (2150, 0.25), "opt": (2500, 0.35)},   # 03-product: чек ≈2 150, LTV90 ≈2,6–2,85 тыс.
    "b2b": {"pess": (2800, 0.10), "base": (3500, 0.25), "opt": (4200, 0.40)},   # «Бизнес»/«Фирменный» 70/30 + пакеты
}
MARGIN = {"pess": 0.84, "base": 0.88, "opt": 0.91}  # эквайринг 2,8 % + Чеки ЮKassa 1,22 % (05-legal), LLM+картинки 50–150 ₽, возвраты ≤ 7 % [оценка]
PREVIEW_COST = {"pess": 10, "base": 6, "opt": 3}    # ₽ за бесплатное превью (план + 2 слайда) [оценка]
BRIEF_TO_PAY = {"pess": 0.06, "base": 0.10, "opt": 0.15}  # превью → оплата [оценка]
SEO_FUNNEL = {  # визит → бриф (превью), base; тир чека
    "K1": (0.15, "mix"), "K1b": (0.08, "b2c"), "K2": (0.03, "b2b"), "K3": (0.04, "b2c"), "K4": (0.010, "b2c"),
    "K4b": (0.004, "b2c"), "K5": (0.004, "b2c"), "K6": (0.008, "b2c"), "K7": (0.006, "b2c"),
}
FUNNEL_K = {"pess": 0.6, "base": 1.0, "opt": 1.5}


def ltv90(tier, scen):
    chk, rep = TIERS[tier][scen]
    return chk * (1 + rep)


# ============================================================ 4–6. Директ
# Кампании поиска: фразы из direct-phrases.txt (прогноз Директа 2026-11-09, data/direct/forecast.csv, без НДС).
# CPC по сценариям: pess = объём 100 %, base = 85 %, opt = 62 % (дороже/дешевле клик). Клик→бриф [оценка].
CAMPS = {
    "П1a Заказ strict": dict(phrases=["презентация на заказ", "заказать презентацию", "сделать презентацию на заказ",
                                      "презентация под ключ", "сделать презентацию срочно"],
                             brief={"pess": 0.12, "base": 0.20, "opt": 0.30}, tier="mix", cash=20_000),
    "П1b Купить презентацию": dict(phrases=["купить презентацию"],
                                   brief={"pess": 0.06, "base": 0.10, "opt": 0.15}, tier="mix", cash=8_000),
    "П2 Бизнес-поводы": dict(phrases=["презентация компании", "презентация для инвестора", "презентация стартапа",
                                      "коммерческое предложение презентация"],
                             brief={"pess": 0.04, "base": 0.07, "opt": 0.10}, tier="b2b", cash=8_000),
    "П3 Оформить (смешанный DIY)": dict(phrases=["оформить презентацию"],
                                        brief={"pess": 0.04, "base": 0.07, "opt": 0.10}, tier="b2c", cash=4_000),
}
NOT_BUY = {  # фразы прогноза, которые НЕ покупаем, и почему
    "презентация цена": "≈99 % школьная математика и iPhone (Wordstat-подфразы)",
    "дизайн презентаций": "скачать шаблоны/фоны, школьный предмет",
    "презентация для защиты диплома": "п. 10 ст. 7 38-ФЗ, запрет Директа",
    "презентация к вкр": "п. 10 ст. 7 38-ФЗ, запрет Директа",
    "нейросеть для презентаций": "ищут бесплатный генератор, CR ≪ C3",
    "создать презентацию онлайн": "ищут бесплатный генератор",
    "ии презентации онлайн": "ищут бесплатный генератор",
}
CPC_COL = {"pess": "100", "base": "85", "opt": "62"}
OTHER_CASH = {"V1 VK Реклама (МСБ + ретаргетинг)": 4_000, "Р1 РСЯ-ретаргетинг": 3_000, "Резерв → лучшая группа": 3_000}
CPC_SCEN = (30, 80, 150)  # чувствительность (сетка), не основной расчёт
VK_B2B = {"cpc": {"pess": 90, "base": 60, "opt": 40}, "brief": {"pess": 0.03, "base": 0.05, "opt": 0.08},
          "pay": {"pess": 0.06, "base": 0.10, "opt": 0.15}, "tier": "b2b"}  # МСБ [оценка]
VK = {"cpc": {"pess": 55, "base": 35, "opt": 20}, "brief": {"pess": 0.05, "base": 0.08, "opt": 0.12},
      "pay": {"pess": 0.04, "base": 0.07, "opt": 0.10}, "tier": "b2c"}  # студенты 18+ (только если юрист разрешит) [оценка]
RSYA_RT = {"cpc": {"pess": 25, "base": 15, "opt": 10}, "pay": {"pess": 0.01, "base": 0.02, "opt": 0.035}}


def forecast_rows():
    rows = {}
    with DIRECT_CSV.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["id"] == "P23":
                rows[r["phrase"].strip().lower()] = r
    return rows


def group_cpc(rows, phrases, col):
    cl = sum(float(rows[x][f"clicks_{col}"]) for x in phrases if x in rows)
    bu = sum(float(rows[x][f"budget_{col}"]) for x in phrases if x in rows)
    return (bu / cl if cl else None), cl


def c3_cpc(cr, ltv):
    return cr * ltv / VAT


def binom_cdf(k, n, p):
    if k < 0:
        return 0.0
    s, term = 0.0, (1 - p) ** n
    for i in range(0, k + 1):
        if i > 0:
            term *= (n - i + 1) / i * p / (1 - p)
        s += term
    return min(s, 1.0)


def n_needed(p0, p1, za=1.645, zb=0.842):
    return math.ceil(((za * math.sqrt(p0 * (1 - p0)) + zb * math.sqrt(p1 * (1 - p1))) / (p1 - p0)) ** 2)


def power(n, p0, p1, za=1.645):
    if n <= 0:
        return 0.0
    se0, se1 = math.sqrt(p0 * (1 - p0) / n), math.sqrt(p1 * (1 - p1) / n)
    z = (p1 - p0 - za * se0) / se1
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def wilson(x, n, z=1.96):
    if n == 0:
        return (0, 0)
    p = x / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def fmt(x, d=0):
    s = f"{x:,.{d}f}".replace(",", " ")
    return s.replace(".", ",") if d else s


def main():
    out = []
    p = out.append
    clusters, ex = core()
    edu = seasonality()

    p("== 1. Семантическое ядро (Wordstat P23/P23x, РФ, 30 дней)")
    tot = 0
    for k, c in clusters.items():
        tot += c["demand"]
        p(f"  {k:4s} {c['name']}: {fmt(c['demand'])} /мес | интент: {c['intent']} | платная реклама: {c['paid']}")
        for n, v in c["parts"].items():
            p(f"        - {n}: {fmt(v)}")
    p(f"  Итого в модели SEO: {fmt(tot)} /мес; K6 полный (учительский инфо, вне модели) = {fmt(ex['k6_full'])}")
    p(f"  «презентация цена»: всего {fmt(ex['price_total'])}, коммерческих подфраз вне K1 «на заказ» — "
      f"{fmt(clusters['K1']['parts']['презентация цена: «за слайд», «разработка … цена»'])}"
      f" ({clusters['K1']['parts']['презентация цена: «за слайд», «разработка … цена»'] / ex['price_total']:.1%})")
    p(f"  «купить презентацию»: {fmt(ex['buy'])} = шум {fmt(ex['buy_noise'])} + готовые/шаблоны {fmt(ex['buy_ready'])}"
      f" + «на заказ» 102 + остаток {fmt(ex['buy_net'])}")
    p(f"  «на заказ»: исполнители ищут работу = {fmt(ex['naz_supply'])}: "
      + "; ".join(f"{a} {b}" for a, b in ex["naz_sup_parts"]))
    p(f"  K2 «сделать/создать презентацию компании» (смешанный, внутри K2) = {fmt(ex['k2_service'])}")
    p(f"  бренды в «нейросеть для презентаций» = {fmt(ex['nh_brand'])}; школьная тема в «по тексту» = {fmt(ex['txt_school'])};"
      f" «презентация онлайн»: ИИ {fmt(ex['po_ai'])}, утилиты {fmt(ex['po_util'])}; дизайн-школа {fmt(ex['des_school'])};"
      f" компания-шум {fmt(ex['comp_noise'])}")
    k1s = ex["k1_strict"]
    paid_pool = k1s + clusters["K1b"]["demand"] * BUY_CUSTOM_SHARE["base"]
    p(f"  STRICT-коммерческий спрос K1 = {fmt(k1s)}; + «купить» × 0,3/0,5/0,7 = "
      + " / ".join(fmt(k1s + clusters['K1b']['demand'] * BUY_CUSTOM_SHARE[s]) for s in SCEN))
    allp = sum(c["demand"] for c in clusters.values()) + ex["k6_full"] - clusters["K6"]["demand"]
    p(f"  Strict-доля K1 во всём ядре (с K6 полным) = {k1s / allp:.2%}; с «купить» base = {paid_pool / allp:.2%}")

    p("\n== 2. Сезонность (индекс «презентация онлайн» 09.2025–08.2026 к среднему)")
    p("  " + " · ".join(f"{m:02d}: {edu[m]:.2f}" for m in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12)))
    p(f"  мин/макс = {min(edu.values()):.2f}/{max(edu.values()):.2f} → провал в {max(edu.values()) / min(edu.values()):.1f} раза;"
      f" июль+август к среднему = {(edu[7] + edu[8]) / 2:.2f}")
    p("  K2 (B2B) — 30 % учебной амплитуды, K1 — 70 %, K1b — 80 % [оценка]: "
      + " · ".join(f"{m:02d}: {season_for('K2', m, edu):.2f}/{season_for('K1', m, edu):.2f}" for m in (1, 5, 7, 8, 10)))

    res = {s: seo(s, clusters, edu) for s in SCEN}
    p("\n== 2b. SEO-прогноз (поисковые визиты/мес, Яндекс + Google; мес. 1 = 12.2026)")
    p("  мес | период | стр. | pess | base | opt | base: K1+K1b | K2 | K3 | base: из Яндекса | потолок (base)")
    for i in (0, 1, 2, 3, 5, 7, 8, 9, 11, 17, 19, 23):
        b = res["base"][i]
        p(f"  {b['m']:>3} | {b['period']} | {fmt(b['pages'])} | {fmt(res['pess'][i]['visits'])} | {fmt(b['visits'])} | "
          f"{fmt(res['opt'][i]['visits'])} | {fmt(b['by_cl']['K1'] + b['by_cl']['K1b'])} | {fmt(b['by_cl']['K2'])} | "
          f"{fmt(b['by_cl']['K3'])} | {fmt(b['visits'] * YANDEX_SHARE)} | {','.join(b['capped']) or '—'}")
    b1 = res["base"][0]
    p(f"  Калибровка мес. 1: {fmt(b1['visits'])} визитов на {fmt(b1['pages'])} стр. = {b1['visits'] / b1['pages']:.1f}/стр."
      f" (бенчмарк 7,1; декабрь — индекс {edu[12]:.2f})")
    for s in SCEN:
        y1 = sum(r["visits"] for r in res[s][:12])
        y2 = sum(r["visits"] for r in res[s][12:])
        p(f"  {s}: год 1 = {fmt(y1)} визитов, год 2 = {fmt(y2)}; без потолков мес.12 = {fmt(res[s][11]['raw'])}")
    p("  Структура base мес. 12: " + ", ".join(
        f"{k} {res['base'][11]['by_cl'][k] / res['base'][11]['visits']:.0%}" for k in clusters))
    # Доля спроса (Яндекс-часть визитов / спрос) для проверки C9
    p("  Доля спроса кластера, base мес. 12 (визиты×0,59/спрос с сезонностью): " + ", ".join(
        f"{k} {res['base'][11]['by_cl'][k] * YANDEX_SHARE / (clusters[k]['demand'] * season_for(k, cal(12)[1], edu) * (1 + TREND['base']) ** (11 / 12)):.1%}"
        for k in clusters))

    with OUT_CSV.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["month", "period", "pages", "pess", "base", "opt"] + [f"base_{k}" for k in clusters])
        for i in range(HORIZON):
            b = res["base"][i]
            w.writerow([b["m"], b["period"], round(b["pages"]), round(res["pess"][i]["visits"]), round(b["visits"]),
                        round(res["opt"][i]["visits"])] + [round(b["by_cl"][k]) for k in clusters])

    p("\n== 3. Воронка SEO: визит → бриф (превью) → оплата")
    p("  LTV90 по тирам (чек × (1 + повтор)): " + "; ".join(
        f"{t}: " + "/".join(fmt(ltv90(t, s)) for s in SCEN) for t in TIERS))
    for s in SCEN:
        for label, rng in (("мес. 6", [5]), ("мес. 12", [11]), ("мес. 24", [23]), ("год 1", range(12)), ("24 мес.", range(24))):
            vis = briefs = pays = rev = 0.0
            for i in rng:
                for k, c in clusters.items():
                    v = res[s][i]["by_cl"][k]
                    vb, tier = SEO_FUNNEL[k]
                    br = v * vb * FUNNEL_K[s]
                    py = br * BRIEF_TO_PAY[s]
                    vis += v
                    briefs += br
                    pays += py
                    rev += py * ltv90(tier, s)
            p(f"  {s:4s} {label:8s}: визиты {fmt(vis)} | брифы {fmt(briefs)} | оплаты {fmt(pays, 1)} | выручка ≈ {fmt(rev)} ₽"
              f" | CR визит→оплата {pays / vis:.2%}")
    i = 11
    tb = sum(res["base"][i]["by_cl"][k] * SEO_FUNNEL[k][0] * BRIEF_TO_PAY["base"] for k in clusters)
    tk = {k: res["base"][i]["by_cl"][k] * SEO_FUNNEL[k][0] * BRIEF_TO_PAY["base"] for k in clusters}
    p("  Оплаты base мес. 12 по кластерам: " + ", ".join(f"{k} {v:.1f} ({v / tb:.0%})" for k, v in tk.items()))

    rows = forecast_rows()
    p("\n== 4. Директ: прогноз 2026-11-09 по группам (CPC без НДС; pess = объём 100 %, base = 85 %, opt = 62 %)")
    G = {}
    for camp, c in CAMPS.items():
        cpc = {s: group_cpc(rows, c["phrases"], CPC_COL[s])[0] for s in SCEN}
        clicks = group_cpc(rows, c["phrases"], "85")[1]
        G[camp] = cpc
        p(f"  {camp}: CPC {cpc['pess']:.1f}/{cpc['base']:.1f}/{cpc['opt']:.1f} ₽; кликов/мес (85 %) {fmt(clicks)}; фразы: "
          + "; ".join(f"{x} {float(rows[x]['cpc_85']):.1f} ₽/{float(rows[x]['clicks_85']):.0f} кл." for x in c["phrases"]))
        for s in SCEN:
            cr = c["brief"][s] * BRIEF_TO_PAY[s]
            L = ltv90(c["tier"], s)
            c3 = c3_cpc(cr, L)
            be = c3 * MARGIN[s] - c["brief"][s] * PREVIEW_COST[s] / VAT
            cac = cpc[s] * VAT / cr
            p(f"    {s}: клик→бриф {c['brief'][s]:.0%} × бриф→оплата {BRIEF_TO_PAY[s]:.0%} = {cr:.2%}; LTV90 {fmt(L)};"
              f" C3-предел CPC {c3:.0f} ₽, безубыточный {be:.0f} ₽; CAC при CPC {cpc[s]:.0f} = {fmt(cac)} ₽ →"
              f" {'PASS' if cac < L else 'FAIL'}; нужная клик→оплата для C3 {cpc[s] * VAT / L:.2%}")
    tot_b = sum(float(r["budget_85"]) for r in rows.values()); tot_c = sum(float(r["clicks_85"]) for r in rows.values())
    p(f"  Все {len(rows)} фраз P23: CPC (85 %) {tot_b / tot_c:.1f} ₽ — среднее тянут генераторы и DIY, для экономики не годится")
    p("  Не покупаем: " + "; ".join(f"{k} ({float(rows[k]['cpc_85']):.1f} ₽) — {v}" for k, v in NOT_BUY.items() if k in rows))
    p("  Сетка CAC (касса), ₽ — чувствительность: строки CPC, столбцы клик→оплата")
    crs = (0.005, 0.0072, 0.01, 0.015, 0.02, 0.03, 0.045, 0.06)
    p("    CPC \\ CR | " + " | ".join(f"{c:.2%}" for c in crs))
    for cpc in (12, 20, 30, 40, 46, 55, 80, 88, 150):
        p(f"    {cpc:>4} | " + " | ".join(fmt(cpc * VAT / c) for c in crs))

    p("\n== 5. Чувствительность: весь бюджет 50 000 ₽ в П1a при CPC 30 / 80 / 150 ₽ и по факту")
    c = CAMPS["П1a Заказ strict"]
    for cpc in list(CPC_SCEN) + [round(G["П1a Заказ strict"]["base"], 1)]:
        n = TEST_BUDGET / VAT / cpc
        for s in SCEN:
            cr = c["brief"][s] * BRIEF_TO_PAY[s]; L = ltv90("mix", s); pays = n * cr; cac = TEST_BUDGET / pays
            p(f"  CPC {cpc:>5} | {s:4s} | кликов {fmt(n)} | брифов {fmt(n * c['brief'][s])} | оплат {pays:.1f} | CAC {fmt(cac)} ₽"
              f" | LTV90 {fmt(L)} | C3 {'PASS' if cac < L else 'FAIL'}")

    p("\n== 6. План теста 50 000 ₽ (касса) по фактическим CPC")
    for k, v in list({k: c["cash"] for k, c in CAMPS.items()}.items()) + list(OTHER_CASH.items()):
        p(f"  {k}: {fmt(v)} ₽")
    for s in SCEN:
        tb = tp = rev = cl = 0.0
        line = []
        for camp, c in CAMPS.items():
            n = c["cash"] / VAT / G[camp][s]
            br = n * c["brief"][s]; py = br * BRIEF_TO_PAY[s]
            tb += br; tp += py; rev += py * ltv90(c["tier"], s); cl += n
            line.append(f"{camp.split()[0]} {fmt(n)} кл./{fmt(br)} бр./{py:.1f} опл. (CAC {fmt(c['cash'] / py)})")
        nv = OTHER_CASH["V1 VK Реклама (МСБ + ретаргетинг)"] / VAT / VK_B2B["cpc"][s]
        bv = nv * VK_B2B["brief"][s]; pv = bv * VK_B2B["pay"][s]
        nr = OTHER_CASH["Р1 РСЯ-ретаргетинг"] / VAT / RSYA_RT["cpc"][s]; pr = nr * RSYA_RT["pay"][s]
        res_cash = OTHER_CASH["Резерв → лучшая группа"]
        c = CAMPS["П1a Заказ strict"]; nres = res_cash / VAT / G["П1a Заказ strict"][s]
        bres = nres * c["brief"][s]; pres = bres * BRIEF_TO_PAY[s]
        tb += bv + bres; tp += pv + pr + pres
        rev += pv * ltv90("b2b", s) + pr * ltv90("mix", s) + pres * ltv90("mix", s)
        p(f"  {s}: " + "; ".join(line) + f"; VK {fmt(nv)} кл./{pv:.1f} опл.; РСЯ-рт {fmt(nr)} кл./{pr:.1f} опл.; резерв→П1a {pres:.1f} опл.")
        p(f"     ИТОГО: брифов {fmt(tb)}, оплат {tp:.1f}, CAC {fmt(TEST_BUDGET / tp)} ₽, выручка LTV90 {fmt(rev)} ₽"
          f" (GO продакта ≥ 25 оплат, STOP ≤ 15)")
    p("  Мощность по П1a+резерв (одностороннее α 5 %, мощность 80 %), p* = CPC×1,22/LTV90 base:")
    L = ltv90("mix", "base")
    c = CAMPS["П1a Заказ strict"]
    for s_cpc in SCEN:
        cpc = G["П1a Заказ strict"][s_cpc]
        n1 = round((c["cash"] + OTHER_CASH["Резерв → лучшая группа"]) / VAT / cpc)
        pst = cpc * VAT / L
        line = f"    CPC {cpc:.1f} ({s_cpc}): n = {n1} кликов; p* = {pst:.2%}"
        for s in SCEN:
            p1 = c["brief"][s] * BRIEF_TO_PAY[s]
            line += (f" | {s} {p1:.2%}: нужно {n_needed(pst, p1)}, мощность {power(n1, pst, p1):.0%}" if p1 > pst
                     else f" | {s} {p1:.2%} ≤ p*")
        for nn in (100, 200, 300):
            k = -1
            while binom_cdf(k + 1, nn, pst) < 0.10:
                k += 1
            line += f" | стоп после {nn} кл.: оплат ≤ {k}" if k >= 0 else f" | после {nn} кл. стоп-порога нет"
        p(line)
        lo, hi = wilson(round(n1 * 0.02), n1)
        p(f"      95 % ДИ клик→оплата при факте 2,0 % на {n1} кликах: {lo:.2%}–{hi:.2%}")
    for nn, kk in ((50, 4), (100, 11)):
        p(f"  Стоп по брифам П1a: после {nn} кликов ≤ {kk} брифов — P при истинных 20 % = {binom_cdf(kk, nn, 0.20):.1%},"
          f" при 12 % = {binom_cdf(kk, nn, 0.12):.1%}")
    for nb, kb in ((40, 1), (60, 2), (92, 4)):
        p(f"  Стоп по оплатам брифов: после {nb} брифов ≤ {kb} оплат — P при 10 % = {binom_cdf(kb, nb, 0.10):.1%},"
          f" при 6 % = {binom_cdf(kb, nb, 0.06):.1%}")
    p(f"  клик→бриф 8 % vs 20 %: нужно {n_needed(0.08, 0.20)} кликов; бриф→оплата 4 % vs 10 %: нужно {n_needed(0.04, 0.10)} брифов")

    p("\n== 7. Ёмкость поиска (прогноз Директа, кликов/мес при объёме 85 %)")
    for camp, c in CAMPS.items():
        cl = group_cpc(rows, c["phrases"], "85")[1]
        p(f"  {camp}: {fmt(cl)} кл./мес; бюджет на весь объём (касса) {fmt(cl * G[camp]['base'] * VAT)} ₽;"
          f" наш тестовый бюджет выбирается за {c['cash'] / VAT / G[camp]['base'] / cl * 30:.0f} дн. (без сезонности)")
    p(f"  Сезонность ёмкости K1 (вес 0,7): июль {season_for('K1', 7, edu):.2f}, декабрь {season_for('K1', 12, edu):.2f}, "
      f"февраль {season_for('K1', 2, edu):.2f}, март {season_for('K1', 3, edu):.2f}")
    p("\n== 8. VK Реклама и РСЯ-ретаргетинг")
    for s in SCEN:
        cr = VK["brief"][s] * VK["pay"][s]
        L = ltv90("b2c", s)
        p(f"  VK {s}: CPC {VK['cpc'][s]} ₽, клик→бриф {VK['brief'][s]:.0%}, бриф→оплата {VK['pay'][s]:.0%} = {cr:.2%};"
          f" C3-предел CPC {c3_cpc(cr, L):.1f} ₽; CAC при своём CPC {fmt(VK['cpc'][s] * VAT / cr)} ₽ vs LTV90 {fmt(L)}")
        crb = VK_B2B["brief"][s] * VK_B2B["pay"][s]
        Lb = ltv90("b2b", s)
        p(f"  VK-B2B {s}: CPC {VK_B2B['cpc'][s]} ₽, клик→оплата {crb:.2%}; C3-предел CPC {c3_cpc(crb, Lb):.1f} ₽;"
          f" CAC {fmt(VK_B2B['cpc'][s] * VAT / crb)} ₽ vs LTV90 {fmt(Lb)}")
        crr = RSYA_RT["pay"][s]
        p(f"  РСЯ-рт {s}: CPC {RSYA_RT['cpc'][s]} ₽, клик→оплата {crr:.1%}; CAC {fmt(RSYA_RT['cpc'][s] * VAT / crr)} ₽;"
          f" C3-предел {c3_cpc(crr, ltv90('mix', s)):.0f} ₽")

    text = "\n".join(out)
    print(text)


if __name__ == "__main__":
    main()
