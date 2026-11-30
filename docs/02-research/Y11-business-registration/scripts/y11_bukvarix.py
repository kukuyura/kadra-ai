#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Y11 + X04a: дозамер кластеров «регистрация бизнеса», которых нет в выгрузках Wordstat
R15x (2026-10-07) и X04x (2026-11-06): налоговые режимы, РКО, бухгалтерия/эквайринг,
документы и формы, подбор ОКВЭД по виду деятельности, коммерческий интент.

Источник: бесплатный API Букварикса (http://api.bukvarix.com/v1/keywords/, api_key=free),
регион «Весь мир», архивная база -> калибровка по якорям Wordstat РФ (урок 39).

Запуск:  python3 -I docs/02-research/Y11-business-registration/scripts/y11_bukvarix.py [кластер ...]
Выход:   docs/02-research/Y11-business-registration/data/bukvarix/<cluster>.csv, summary.csv, seeds.json
Только stdlib, пути от Path(__file__). Нейтральный выход при сбое поставщика (урок 37).
"""

import csv
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
API_KEY = "free"
NUM = 1000
PAUSE_SEC = 2.0
RETRIES = 4

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "bukvarix"

# Якоря: фраза -> Wordstat РФ, 30 дней (data/wordstat/summary.csv, R15x 2026-10-07, X04x 2026-11-06)
ANCHORS = {
    "регистрация ип": 96004,
    "регистрация ооо": 45418,
    "как зарегистрировать ип": 13382,
    "открыть расчетный счет ип": 13113,
    "как открыть ооо": 7242,
    "регистрация ип госуслуги": 4152,
    "заявление р11001": 2643,
    "заявление р21001": 2505,
    "устав ооо образец": 2446,
    "что нужно для открытия ип": 2167,
    "калькулятор патента": 13269,
}

CLUSTERS = {
    # K1. ОКВЭД-справочник и подбор кода по виду деятельности (голова «оквэд» уже в R15x)
    "K1_okved": [
        "оквэд для",
        "код оквэд для",
        "оквэд на",
        "какой оквэд выбрать",
        "оквэд расшифровка",
        "оквэд торговля",
        "оквэд услуги",
        "оквэд для ип",
        "добавить оквэд",
        "оквэд по инн",
    ],
    # K2. Регистрация ИП/ООО (сверх R15x)
    "K2_registration": [
        "открыть ип",
        "открыть ооо",
        "регистрация ип онлайн",
        "регистрация ооо онлайн",
        "регистрация ип бесплатно",
        "регистрация ооо бесплатно",
        "открыть ип бесплатно",
        "регистрация бизнеса",
        "госпошлина за регистрацию ип",
        "госпошлина за регистрацию ооо",
        "ип или ооо",
        "регистрация ип через банк",
        "регистрация ооо через банк",
        "регистрация ооо под ключ",
        "регистрация ип под ключ",
        "регистрация ооо цена",
        "закрыть ип",
        "ликвидация ооо",
    ],
    # K3. Документы и формы
    "K3_documents": [
        "р21001",
        "р11001",
        "р24001",
        "р13014",
        "р26001",
        "решение о создании ооо образец",
        "устав ооо",
        "уведомление о переходе на усн",
        "форма 26.2-1",
        "заявление на патент",
        "гарантийное письмо юридический адрес",
    ],
    # K4. Налоговые режимы
    "K4_tax": [
        "усн",
        "упрощенная система налогообложения",
        "патент для ип",
        "аусн",
        "автоматизированная упрощенная система налогообложения",
        "какую систему налогообложения выбрать",
        "налоговый режим для ип",
        "налоги ип",
        "усн 6 или 15",
        "ндс при усн",
        "осно",
        "переход на усн",
        "налоги ооо",
        "енс",
    ],
    # K5. РКО (расчётный счёт) — CPA
    "K5_rko": [
        "расчетный счет для ип",
        "расчетный счет для ооо",
        "открыть расчетный счет",
        "рко для ип",
        "рко для ооо",
        "где открыть расчетный счет",
        "лучший банк для ип",
        "тарифы рко",
        "сравнение рко",
        "бесплатный расчетный счет",
        "банк для бизнеса",
        "нужен ли расчетный счет ип",
    ],
    # K6. Бухгалтерия, эквайринг, касса, ЭП — смежные CPA
    "K6_services": [
        "бухгалтерия для ип",
        "онлайн бухгалтерия",
        "бухгалтерское обслуживание ип",
        "эквайринг для ип",
        "торговый эквайринг",
        "онлайн касса для ип",
        "электронная подпись для ип",
        "отчетность ип",
        "декларация усн",
    ],
    "Z_anchors": list(ANCHORS.keys()),
}


def fetch(phrase):
    qs = urllib.parse.urlencode(
        {"q": phrase, "api_key": API_KEY, "format": "csv", "num": NUM, "header": 1}
    )
    url = API + "?" + qs
    last = None
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "y11-research/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8-sig", errors="replace")
            break
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            if e.code in (429, 500, 502, 503):
                time.sleep(10 * (attempt + 1))
                continue
            return [], last
        except Exception as e:  # noqa: BLE001
            last = repr(e)
            time.sleep(10 * (attempt + 1))
    else:
        return [], last or "retries exhausted"
    rows = []
    for i, r in enumerate(csv.reader(io.StringIO(raw), delimiter=";")):
        if i == 0 or len(r) < 5:
            continue
        try:
            rows.append({"phrase": r[0].strip(), "words": int(r[1]), "chars": int(r[2]),
                         "broad": int(r[3]), "exact": int(r[4])})
        except ValueError:
            continue
    return rows, None


def norm_key(p):
    return " ".join(sorted(p.split()))


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[1:])
    summary, errors = [], []
    for cluster, seeds in CLUSTERS.items():
        if only and cluster not in only:
            continue
        all_rows, per_seed = {}, []
        for seed in seeds:
            rows, err = fetch(seed)
            if err:
                errors.append((cluster, seed, err))
            seed_broad = 0
            for r in rows:
                if r["phrase"] == seed:
                    seed_broad = r["broad"]
                all_rows.setdefault(r["phrase"], r)
            if not seed_broad and rows:
                cand = [r["broad"] for r in rows if norm_key(r["phrase"]) == norm_key(seed)]
                seed_broad = max(cand) if cand else 0
            per_seed.append({"seed": seed, "broad_seed": seed_broad, "rows": len(rows)})
            time.sleep(PAUSE_SEC)
        exact_sum = sum(r["exact"] for r in all_rows.values())
        broad_sum = sum(s["broad_seed"] for s in per_seed)
        with (OUT_DIR / ("%s.csv" % cluster)).open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["phrase", "words", "chars", "broad_world", "exact_world"])
            for r in sorted(all_rows.values(), key=lambda x: -x["broad"]):
                w.writerow([r["phrase"], r["words"], r["chars"], r["broad"], r["exact"]])
        summary.append({"cluster": cluster, "seeds": len(seeds), "unique_phrases": len(all_rows),
                        "exact_sum": exact_sum, "broad_sum_seeds": broad_sum, "per_seed": per_seed})
        print("%-16s сидов=%d фраз=%5d Σ!точных=%9d Σширокая(сиды)=%10d"
              % (cluster, len(seeds), len(all_rows), exact_sum, broad_sum), flush=True)
    prev = []
    sp = OUT_DIR / "seeds.json"
    if only and sp.exists():
        prev = [c for c in json.loads(sp.read_text(encoding="utf-8")) if c["cluster"] not in only]
    summary = prev + summary
    with sp.open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    with (OUT_DIR / "summary.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["cluster", "seeds", "unique_phrases", "exact_sum", "broad_sum_seeds"])
        for s in summary:
            w.writerow([s["cluster"], s["seeds"], s["unique_phrases"], s["exact_sum"], s["broad_sum_seeds"]])
    if errors:
        print("Ошибки (%d):" % len(errors), file=sys.stderr)
        for c, s, e in errors:
            print("  %s / %s: %s" % (c, s, e), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
