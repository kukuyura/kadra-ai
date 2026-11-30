#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M05d: замер спроса по кластерам A/B/C без Wordstat (авария Яндекса 13.10.2026).

Источник: бесплатный API Букварикса (http://api.bukvarix.com/v1/keywords/, api_key=free).
База Букварикса — архивный снимок частотностей Wordstat, регион «Весь мир»,
поэтому цифры калибруются по 4 якорям с известной частотностью Wordstat РФ
(выгрузка владельца, см. 01-market.md §1.1).

Что считает скрипт на каждый сид:
  broad_seed  — широкая частотность самой сид-фразы (включает все подфразы);
  exact_sum   — сумма «!точных» частотностей всех уникальных фраз кластера
                (не пересекается по построению → нижняя граница объёма кластера);
  rows        — число найденных фраз.

Запуск:  python3 -I scripts/m05d_bukvarix.py
Выход:   data/bukvarix/<cluster>.csv  +  data/bukvarix/summary.csv
Только stdlib. Пути — относительно Path(__file__).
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
PAUSE_SEC = 2.5
RETRIES = 4

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "bukvarix"

# --- якоря калибровки: фраза -> частотность Wordstat РФ, 30 дней (01-market §1.1) ---
ANCHORS = {
    "нормативы гто": 214750,              # пик сентября; среднемес. за год 149 933
    "нормативы для поступления в мвд": 1300,
    "нормативы по физподготовке для контракта": 39,
    "подготовка к физо": 35,
}

# --- кластеры замера ---
CLUSTERS = {
    # Блок A: ищут ли СЕРВИС/программу под нормативы (главная проверка §34)
    "A_service": [
        "программа подготовки к гто",
        "план тренировок для сдачи гто",
        "подготовка к гто онлайн",
        "подготовка к сдаче нормативов",
        "подготовка к поступлению в военное училище",
        "подготовка к поступлению в вуз мвд",
        "курсы подготовки к физо",
        "как подготовиться к сдаче нормативов",
        "тренировки для сдачи нормативов мвд",
    ],
    # Блок B: «боль по конкретному упражнению» — проверяемая развилка
    "B_pullups": [
        "как научиться подтягиваться",
        "программа подтягиваний",
        "как подтянуться 20 раз",
        "как увеличить количество подтягиваний",
        "подтягивания с нуля",
        "схема подтягиваний",
    ],
    "B_pushups": [
        "как научиться отжиматься",
        "программа отжиманий",
        "как увеличить количество отжиманий",
        "100 отжиманий программа",
    ],
    "B_running": [
        "как пробежать 3 км",
        "как пробежать 1 км",
        "как улучшить бег",
        "программа бега для начинающих",
        "бег 100 метров техника",
        "как быстро бегать",
    ],
    "B_core": [
        "подъем туловища норматив",
        "как накачать пресс за 2 минуты",
        "пресс норматив",
    ],
    # Блок C: контроль на нулевую коммерцию / околопродуктовое
    "C_control": [
        "индивидуальный план тренировок",
        "составить программу тренировок онлайн",
        "подготовка к профотбору мвд",
        "персональный тренер онлайн",
    ],
    # Якоря (для калибровки)
    "Z_anchors": list(ANCHORS.keys()),
}


def fetch(phrase):
    """Возвращает список словарей: phrase, words, chars, broad, exact."""
    qs = urllib.parse.urlencode(
        {"q": phrase, "api_key": API_KEY, "format": "csv", "num": NUM, "header": 1}
    )
    url = API + "?" + qs
    last = None
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "m05d-research/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8-sig", errors="replace")
            break
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            if e.code in (429, 500, 503):
                time.sleep(10 * (attempt + 1))  # пережить аварию/лимит поставщика
                continue
            return [], last
        except Exception as e:  # сетевые сбои
            last = repr(e)
            time.sleep(10 * (attempt + 1))
    else:
        return [], last or "retries exhausted"

    rows = []
    rdr = csv.reader(io.StringIO(raw), delimiter=";")
    for i, r in enumerate(rdr):
        if i == 0 or len(r) < 5:
            continue
        try:
            rows.append(
                {
                    "phrase": r[0].strip(),
                    "words": int(r[1]),
                    "chars": int(r[2]),
                    "broad": int(r[3]),
                    "exact": int(r[4]),
                }
            )
        except ValueError:
            continue
    return rows, None


def norm_key(p):
    """Ключ дедупликации широкой частотности: мультимножество слов без порядка."""
    return " ".join(sorted(p.split()))


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summary = []
    errors = []

    for cluster, seeds in CLUSTERS.items():
        all_rows = {}
        per_seed = []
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
                # сид-фраза не найдена дословно — берём максимум широкой по словоформам
                cand = [r["broad"] for r in rows if norm_key(r["phrase"]) == norm_key(seed)]
                seed_broad = max(cand) if cand else 0
            per_seed.append({"seed": seed, "broad_seed": seed_broad, "rows": len(rows)})
            time.sleep(PAUSE_SEC)

        exact_sum = sum(r["exact"] for r in all_rows.values())
        broad_sum_seeds = sum(s["broad_seed"] for s in per_seed)

        with (OUT_DIR / ("%s.csv" % cluster)).open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["phrase", "words", "chars", "broad_world", "exact_world"])
            for r in sorted(all_rows.values(), key=lambda x: -x["broad"]):
                w.writerow([r["phrase"], r["words"], r["chars"], r["broad"], r["exact"]])

        summary.append(
            {
                "cluster": cluster,
                "seeds": len(seeds),
                "unique_phrases": len(all_rows),
                "exact_sum": exact_sum,
                "broad_sum_seeds": broad_sum_seeds,
                "per_seed": per_seed,
            }
        )
        print(
            "%-12s сидов=%d фраз=%5d  Σ!точных=%8d  Σширокая(сиды)=%9d"
            % (cluster, len(seeds), len(all_rows), exact_sum, broad_sum_seeds)
        )

    # калибровка по якорям
    anchor_rows = {}
    zp = OUT_DIR / "Z_anchors.csv"
    if zp.exists():
        with zp.open(encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter=";"):
                anchor_rows[r["phrase"]] = int(r["broad_world"])

    print("\nКалибровка (Wordstat РФ / Букварикс «Весь мир»):")
    ks = []
    for phrase, ws in ANCHORS.items():
        bx = anchor_rows.get(phrase, 0)
        if bx:
            k = ws / bx
            ks.append(k)
            print("  %-45s WS=%8d  BX=%8d  k=%.2f" % (phrase, ws, bx, k))
        else:
            print("  %-45s WS=%8d  BX=     нет данных" % (phrase, ws))
    if ks:
        geo = 1.0
        for k in ks:
            geo *= k
        geo = geo ** (1.0 / len(ks))
        print("  k_геом.среднее = %.2f (диапазон %.2f–%.2f)" % (geo, min(ks), max(ks)))

    with (OUT_DIR / "summary.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["cluster", "seeds", "unique_phrases", "exact_sum", "broad_sum_seeds"])
        for s in summary:
            w.writerow(
                [s["cluster"], s["seeds"], s["unique_phrases"], s["exact_sum"], s["broad_sum_seeds"]]
            )
    with (OUT_DIR / "seeds.json").open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    if errors:
        print("\nОшибки сбора (%d):" % len(errors), file=sys.stderr)
        for c, s, e in errors:
            print("  %s / %s: %s" % (c, s, e), file=sys.stderr)
    # нейтральный выход даже при сбое поставщика (урок §37)
    return 0


if __name__ == "__main__":
    sys.exit(main())
