#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A03 «ИИ-скаут локации (2ГИС MCP)»: спрос по кластерам без свежего Wordstat.

Источник: бесплатный API Букварикса (архивный снимок Wordstat, регион «Весь мир»).
Калибровка: якоря с известной частотностью Wordstat РФ из data/wordstat/summary.csv (A03).
k = Wordstat_РФ / Букварикс_широкая по каждому якорю, геометрическое среднее.

Для каждого кластера:
  broad_seeds   — сумма широких частот сидов (пересекаются → верхняя граница);
  exact_sum     — сумма «!точных» частот уникальных фраз (нижняя граница);
  service_exact — «!точные» во фразах с интентом «купить услугу/сервис» (§34/§40);
  brand_exact   — фразы с брендами конкурентов (яндекс/сбер/мтс/2гис/билайн/мегафон/геоинтеллект…).

Запуск:  python3 -I scripts/a03_bukvarix.py
Выход:   data/bukvarix/<cluster>.csv, data/bukvarix/summary.json
Только stdlib, пути относительно Path(__file__).
"""

import csv
import io
import json
import math
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
NUM = 1000
PAUSE = 2.0
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"

# Wordstat РФ, 30 дн., съём 2026-10-06 (data/wordstat/summary.csv, широкая частота)
ANCHORS = {
    "геоаналитика": 1973,
    "где открыть магазин": 4713,
    "трафик локации": 332,
    "анализ локации для бизнеса": 35,
}

CLUSTERS = {
    "01_location_choice": ["выбор локации", "выбор места для бизнеса", "анализ локации", "оценка локации",
                           "выбор помещения для бизнеса", "оценка помещения", "где открыть бизнес",
                           "место для бизнеса", "выбор места для магазина", "локация для бизнеса"],
    "02_geoanalytics": ["геоаналитика", "геомаркетинг", "геомаркетинговое исследование", "геоаналитика бизнеса",
                        "пешеходный трафик", "трафик локации", "подсчет трафика", "замер трафика",
                        "проходимость", "анализ проходимости", "трафик у помещения"],
    "03_where_open": ["где открыть магазин", "где открыть кофейню", "где открыть салон красоты",
                      "где открыть пвз", "где открыть аптеку", "где открыть стоматологию",
                      "где открыть шаурму", "где открыть парикмахерскую", "где открыть магазин продуктов",
                      "где лучше открыть", "в каком районе открыть"],
    "04_maps_data": ["конкуренты на карте", "карта конкурентов", "анализ конкурентов на карте",
                     "плотность населения карта", "карта плотности населения", "изохроны", "изохрона",
                     "тепловая карта населения", "население района", "численность населения района"],
    "05_pvz": ["открыть пвз", "открыть пвз wildberries", "открыть пвз озон", "место для пвз",
               "карта открытия пвз", "как выбрать место для пвз", "помещение под пвз",
               "открыть пункт выдачи", "пвз яндекс маркет открыть"],
    "06_niche_open": ["открыть кофейню", "открыть салон красоты", "открыть аптеку", "открыть стоматологию",
                      "открыть магазин у дома", "открыть пекарню", "открыть барбершоп", "открыть цветочный магазин"],
    "07_premises": ["помещение под кофейню", "помещение под салон красоты", "помещение под магазин",
                    "помещение под аптеку", "помещение под стоматологию", "помещение под общепит"],
    "08_franchise": ["выбор помещения для франшизы", "франшиза локация", "подбор помещения под франшизу",
                     "подбор локации", "подбор помещения", "поиск помещения под бизнес"],
}

SERVICE_RE = re.compile(
    r"заказ|цен[аы]|стоимост|услуг|сервис|программ|платформ|отч[её]т|исследован|консульт|агентств|"
    r"компани|под ключ|купить|тариф|подписк|онлайн|бесплатн|приложени|аналитик"
)
BRAND_RE = re.compile(
    r"яндекс|сбер|мтс|2гис|2 гис|дубль ?гис|билайн|мегафон|геоинтеллект|бестплейс|bestplace|"
    r"втб|теле2|т2|ozon|озон|wildberries|вб|вайлдберриз|циан|авито|мегамаркет|маркет"
)


def fetch(q):
    url = API + "?" + urllib.parse.urlencode(
        {"q": q, "api_key": "free", "format": "csv", "num": NUM})
    err = None
    for a in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    url, headers={"User-Agent": "research-client/1.0"}), timeout=60) as r:
                raw = r.read().decode("utf-8-sig", errors="replace")
            break
        except Exception as e:  # noqa: BLE001
            err = repr(e)
            time.sleep(8 * (a + 1))
    else:
        return [], err
    rows = []
    for i, r in enumerate(csv.reader(io.StringIO(raw), delimiter=";")):
        if i == 0 or len(r) < 5:
            continue
        try:
            rows.append({"phrase": r[0].strip(), "broad": int(r[3]), "exact": int(r[4])})
        except ValueError:
            pass
    return rows, None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    summary, errors, seed_broad, seed_exact = {}, [], {}, {}
    clusters = dict(CLUSTERS)
    clusters["Z_anchors"] = list(ANCHORS)
    for cl, seeds in clusters.items():
        allr, sb = {}, 0
        for s in seeds:
            rows, err = fetch(s)
            if err:
                errors.append([cl, s, err])
            hit = next((r for r in rows if r["phrase"] == s), None)
            b = hit["broad"] if hit else 0
            seed_broad[s] = b
            seed_exact[s] = hit["exact"] if hit else 0
            sb += b
            for r in rows:
                allr.setdefault(r["phrase"], r)
            time.sleep(PAUSE)
        ex = sum(r["exact"] for r in allr.values())
        svc = sum(r["exact"] for r in allr.values() if SERVICE_RE.search(r["phrase"]))
        br = sum(r["exact"] for r in allr.values() if BRAND_RE.search(r["phrase"]))
        with (OUT / f"{cl}.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["phrase", "broad_world", "exact_world", "service_intent", "brand"])
            for r in sorted(allr.values(), key=lambda x: -x["exact"]):
                w.writerow([r["phrase"], r["broad"], r["exact"],
                            int(bool(SERVICE_RE.search(r["phrase"]))), int(bool(BRAND_RE.search(r["phrase"])))])
        summary[cl] = {"seeds": {s: [seed_broad[s], seed_exact[s]] for s in seeds}, "broad_seeds": sb,
                       "phrases": len(allr), "exact_sum": ex, "service_exact": svc,
                       "service_share": round(svc / ex, 4) if ex else 0, "brand_exact": br}
        print(f"{cl:20s} фраз={len(allr):5d} Σширок(сиды)={sb:8d} Σ!точн={ex:7d} "
              f"сервис={svc:6d} ({summary[cl]['service_share']:.1%}) бренды={br}")
    ks = {a: ANCHORS[a] / seed_broad[a] for a in ANCHORS if seed_broad.get(a)}
    k = math.exp(sum(math.log(v) for v in ks.values()) / len(ks)) if ks else None
    print("Калибровка k по якорям:", {a: round(v, 2) for a, v in ks.items()}, "геом.ср.", round(k, 2) if k else k)
    json.dump({"k": k, "k_anchors": ks, "clusters": summary, "errors": errors},
              (OUT / "summary.json").open("w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
