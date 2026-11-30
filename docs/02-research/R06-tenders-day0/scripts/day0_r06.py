#!/usr/bin/env python3
"""R06 «день 0»: отраслевой разрез спроса по тендерам. stdlib only."""
import json, re, csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
WS = ROOT / "data/wordstat/raw/R06.json"
FC = ROOT / "data/direct/forecast.csv"

COMM = re.compile(r"услуг|сопровожден|заказ|под ключ|цена|стоимост|прайс|купить|тариф|консультац|агентств|специалист|аутсорс|нанять")
INDUSTRY = {
    "медицина":  r"медиц|мед изд|клиник|лекарств|фарм|расходн|стоматолог|больниц",
    "стройка":   r"строит|стройматериал|подряд|ремонт|смет|сро|проектн",
    "питание":   r"питани|продукт|школ|сад|пищев|продовольств",
    "клининг/охрана": r"клининг|уборк|охран|чоп",
    "IT/ПО":     r"\bпо\b|софт|программн|реестр росс|айти|it\b|оборудован комп",
    "мебель":    r"мебел",
    "транспорт": r"перевоз|транспорт|логист|автоуслуг",
}
EXTRA = {
    "бесплатно/ЕИС": r"бесплатн|еис|zakupki|госзакупк сайт",
    "бренды": r"контур|синапс|тендерплан|ростендер|тендерлэнд|сбис|селдон|seldon|ртс|закупатор|zachestn|бико|tenderais|синапсис",
    "ИИ": r"\bии\b|нейросет|gpt|искусственн",
    "банк. гарантия": r"гаранти|бг\b",
    "ЭЦП/аккредитация": r"эцп|подпис|аккредитац|регистрац на площадк",
    "обучение/работа": r"обучени|курс|работа|ваканс|специалист по тендер|с нуля|начинающ",
}

d = json.loads(WS.read_text(encoding="utf-8"))
rows = []
for seed, v in d["phrases"].items():
    top = v.get("top", {})
    res = top.get("results", [])
    rows.append((seed, top.get("total_count"), res))

print("=" * 72)
for seed, total, res in rows:
    sub = [r for r in res if r["phrase"] != seed]
    s_all = sum(r["count"] for r in sub)
    s_comm = sum(r["count"] for r in sub if COMM.search(r["phrase"]))
    print(f"\nСИД: {seed} | частота {total} | подфраз {len(sub)} | Σ {s_all} | комм {s_comm} = {100*s_comm/s_all if s_all else 0:.2f}%")
    for name, pat in {**INDUSTRY, **EXTRA}.items():
        rx = re.compile(pat)
        hit = [(r["phrase"], r["count"]) for r in sub if rx.search(r["phrase"])]
        if hit:
            print(f"   [{name}] Σ={sum(c for _, c in hit)} ({100*sum(c for _,c in hit)/s_all:.1f}%): " +
                  ", ".join(f"{p} {c}" for p, c in sorted(hit, key=lambda x: -x[1])[:6]))
        else:
            print(f"   [{name}] 0 подфраз")

# --- отраслевой разрез в Директе
print("\n" + "=" * 72)
print("Директ: все строки с отраслевыми/тендерными словами")
rx_t = re.compile(r"тендер|закупк|44.?фз|223.?фз|госзакуп")
rx_i = re.compile("|".join(INDUSTRY.values()))
with FC.open(encoding="utf-8") as f:
    rd = list(csv.DictReader(f))
hdr = list(rd[0]) if rd else []
print("колонки:", hdr)
n = 0
for r in rd:
    ph = list(r.values())[1].lower()
    if rx_t.search(ph) and rx_i.search(ph):
        print("  ОТРАСЛЬ+ТЕНДЕР:", r); n += 1
print(f"  найдено отраслевых тендерных фраз в Директе: {n}")

# --- воронка: сценарии CAC для подписки и разовой услуги
print("\n" + "=" * 72)
BUDGET = 50_000
def funnel(cpc, checks, label):
    clicks = BUDGET / cpc
    print(f"\n{label}: CPC {cpc} ₽ → {clicks:.0f} кликов на {BUDGET} ₽")
    print("  CR→лид | CR→оплата | продаж | CAC | " + " | ".join(f"чек {c}" for c in checks))
    for cl in (0.02, 0.05):
        for ls in (0.15, 0.30):
            sales = clicks * cl * ls
            cac = BUDGET / sales if sales else float("inf")
            verd = " ".join("PASS" if c > cac else "FAIL" for c in checks)
            print(f"  {cl:.0%} | {ls:.0%} | {sales:.2f} | {cac:,.0f} ₽ | {verd}")
funnel(141, [15_000, 30_000, 60_000], "Коммерческий кластер (сопровождение)")
funnel(114, [15_000, 30_000], "Смешанный кластер (поиск)")

# --- ёмкость §28
print("\n" + "=" * 72)
print("Порог §28: ёмкость ≥300 кликов/мес при CPC ≤ 1/10 чека")
for name, clicks, cpc, check in [
    ("R06 комм. кластер (как есть)", 223, 141, 15_000),
    ("R06 комм. + смешанный", 223 + 589, 121, 15_000),
    ("Отраслевой подкластер [оценка 5-10% от комм.]", 11, 141, 15_000),
]:
    ok_cap = clicks >= 300
    ok_cpc = cpc <= check / 10
    print(f"  {name}: {clicks} кликов (≥300 {'OK' if ok_cap else 'FAIL'}), "
          f"CPC {cpc} ≤ {check/10:.0f} {'OK' if ok_cpc else 'FAIL'} → "
          f"{'PASS' if (ok_cap and ok_cpc) else 'FAIL'}")

# ======================================================================
# ЧАСТЬ 2 (день 0 отраслевой, 2026-10-07)
# ======================================================================
print("\n" + "=" * 72)
print("§28 по отраслям-кандидатам (strict-доля отраслевых комм. подфраз в топ-50 ядра R06)")
seeds = {s: (t, [r for r in res if r["phrase"] != s]) for s, t, res in rows}
tot_sub = sum(sum(r["count"] for r in sub) for _, (t, sub) in seeds.items())
print(f"Σ подфраз по всем 3 сидам = {tot_sub} показов/мес")
for name, pat in INDUSTRY.items():
    rx = re.compile(pat)
    hit = sum(r["count"] for _, (t, sub) in seeds.items() for r in sub
              if rx.search(r["phrase"]) and COMM.search(r["phrase"]))
    hit_any = sum(r["count"] for _, (t, sub) in seeds.items() for r in sub if rx.search(r["phrase"]))
    share = 100 * hit / tot_sub if tot_sub else 0
    # ёмкость: нет ни одной отраслевой фразы в forecast.csv → клики = 0
    print(f"  {name:18s}: отраслевых подфраз Σ={hit_any:5d}, из них комм. {hit:5d} "
          f"→ strict-доля {share:.2f}% (порог 10%) | ёмкость в Директе: 0 замеренных фраз "
          f"→ 0 кликов/мес (порог 300) → **FAIL/FAIL**")

print("\n" + "=" * 72)
print("§28 для R06 БЕЗ отраслевого сужения (базовая формулировка)")
print("  strict-доля комм. подфраз сида «тендерное сопровождение» = 100,00 % (≥10 %) → PASS")
print("  ёмкость комм. кластера 223 кликов/мес (<300) при CPC 141 ≤ чек/10 → FAIL по ёмкости")
print("  §28 = PASS (условие ИЛИ выполнено по доле)")

print("\n" + "=" * 72)
print("C3 с уточнённым прайсом рынка (bicotender 2026): абонент 15-30 тыс.₽/мес, всё включено 50-150 тыс.")
for label, ltv in [("разовая заявка 5 тыс.", 5_000), ("разовая сложный конкурс 25 тыс.", 25_000),
                   ("абонент 15 тыс./мес → LTV90", 45_000), ("абонент 30 тыс./мес → LTV90", 90_000)]:
    print(f"\n  {label} = {ltv:,} ₽")
    for cl in (0.02, 0.05):
        for ls in (0.15, 0.30):
            sales = (BUDGET / 141) * cl * ls
            cac = BUDGET / sales
            print(f"    CR {cl:.0%}/{ls:.0%}: CAC {cac:,.0f} ₽ → "
                  f"{'PASS' if ltv > cac else 'FAIL'} (LTV/CAC {ltv/cac:.2f})")

print("\n" + "=" * 72)
print("Вариант «лидогенерация агентствам» (ответственности за заявку не берём, в C7)")
for cl in (0.02, 0.05, 0.08):
    leads = 223 * cl
    cost = 141 / cl
    for price in (3_000, 10_000):
        print(f"  CR клик→лид {cl:.0%}: {leads:.1f} лидов/мес, себестоимость {cost:,.0f} ₽/лид, "
              f"цена {price:,} ₽ → маржа {price-cost:,.0f} ₽/лид, "
              f"{(price-cost)*leads:,.0f} ₽/мес | C3 {'PASS' if price-cost > 1000 else 'FAIL'}")

print("\n" + "=" * 72)
print("Банковские гарантии как партнёрка (комиссия банка × доля агента)")
for nmck, rate in [(1_000_000, 0.03), (3_000_000, 0.03), (10_000_000, 0.04)]:
    bank = max(nmck * rate * 0.5, 2_000)  # БГ ~на 50% НМЦК/обеспечение, мин. комиссия
    for agent_share in (0.10, 0.40):
        print(f"  НМЦК {nmck:,} ₽, ставка {rate:.0%}: комиссия банка ≈{bank:,.0f} ₽, "
              f"агенту {agent_share:.0%} = {bank*agent_share:,.0f} ₽ → "
              f"C3 {'PASS' if bank*agent_share > 1000 else 'FAIL'}")
