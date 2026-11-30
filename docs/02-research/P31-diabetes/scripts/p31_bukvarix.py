#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
P31 «Сервис для людей с диабетом»: спрос по кластерам фич/JTBD без свежего Wordstat.

Источник: бесплатный API Букварикса (архивный снимок Wordstat, регион «Весь мир").
Калибровка: якоря с известной частотностью Wordstat РФ из data/wordstat/summary.csv (P31).
k = Wordstat_РФ / Букварикс_широкая по каждому якорю, берётся геометрическое среднее.

Для каждого кластера:
  broad_seeds  — сумма широких частот сидов (пересекаются → верхняя граница);
  exact_sum    — сумма «!точных» частот уникальных фраз (нижняя граница);
  app_share    — доля «!точных» в фразах с продуктовым интентом (приложение/программа/
                 калькулятор/онлайн/сервис/скачать/купить/цена/бесплатно) — проверка §34/§40.

Запуск:  python3 -I scripts/p31_bukvarix.py   (из папки идеи или откуда угодно)
Выход:   data/bukvarix/<cluster>.csv, data/bukvarix/summary.json
Только stdlib, пути относительно Path(__file__).
"""

import csv
import io
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
NUM = 1000
PAUSE = 2.0
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"

# Wordstat РФ, 30 дн., 30.09.2026 (data/wordstat/summary.csv, широкая частота)
ANCHORS = {
    "дневник диабетика": 1752,
    "приложение для диабетиков": 630,
    "таблица хлебных единиц": 2156,
    "подсчет хлебных единиц": 608,
    "мониторинг глюкозы": 29627,
    "дневник самоконтроля при сахарном диабете": 674,
}

CLUSTERS = {
    "01_diary": ["дневник диабетика", "дневник самоконтроля", "дневник сахара", "дневник глюкозы"],
    "02_xe_carbs": ["хлебные единицы", "хлебная единица", "подсчет углеводов", "углеводный коэффициент",
                    "гликемический индекс продуктов"],
    "03_apps": ["приложение для диабетиков", "приложение диабет", "приложение для глюкометра",
                "приложение для подсчета хлебных единиц", "программа для диабетиков"],
    "04_cgm": ["мониторинг глюкозы", "freestyle libre", "либре", "либра датчик", "dexcom", "декском",
               "lumiflex", "люмифлекс", "ottai", "датчик сахара", "сенсор глюкозы", "датчик глюкозы", "syai", "ican"],
    "05_diy_cgm": ["xdrip", "juggluco", "androidaps", "nightscout", "диабокс", "diabox", "glimp"],
    "06_pump": ["инсулиновая помпа", "помпа для диабетиков", "медтроник помпа", "помпа medtronic", "омнипод"],
    "07_dose": ["расчет инсулина", "расчет дозы инсулина", "калькулятор инсулина", "болюс инсулина",
                "как рассчитать инсулин", "чувствительность к инсулину"],
    "08_food": ["рецепты для диабетиков", "меню для диабетиков", "питание при сахарном диабете",
                "что можно есть при диабете", "можно ли при сахарном диабете", "стол 9", "продукты для диабетиков"],
    "09_school": ["школа диабета", "школа сахарного диабета", "обучение диабету"],
    "10_kids": ["диабет у детей", "сахарный диабет у ребенка", "ребенок диабетик", "диабет в школе",
                "ребенок с диабетом в садик", "диабет 1 типа у детей"],
    "11_benefits": ["инвалидность при сахарном диабете", "льготы диабетикам", "льготы при сахарном диабете",
                    "бесплатные тест полоски", "либре бесплатно", "датчик бесплатно диабет",
                    "инвалидность ребенку с диабетом", "пособие на ребенка диабетика", "льготные лекарства диабет"],
    "12_travel_sport": ["диабет и спорт", "диабет путешествие", "инсулин в самолет", "инсулин в самолете",
                        "диабет армия", "диабет беременность"],
    "13_gestational": ["гестационный диабет", "гестационный сахарный диабет", "гсд"],
    "14_prediabetes": ["преддиабет", "инсулинорезистентность", "индекс homa"],
    "15_hba1c": ["гликированный гемоглобин"],
    "16_meters": ["глюкометр", "тест полоски", "ланцеты"],
    "17_consult": ["эндокринолог онлайн", "консультация эндокринолога", "диабетолог"],
    "18_hypo": ["гипогликемия", "гипергликемия", "кетоацидоз"],
    "19_supplies": ["иглы для шприц ручек", "расходники для помпы", "пластыри для либре", "катетеры для помпы",
                    "чехол для инсулина", "термочехол для инсулина"],
    "20_type1_2": ["сахарный диабет 1 типа", "сахарный диабет 2 типа"],
    "Z_anchors": list(ANCHORS.keys()),
}

APP_RE = re.compile(
    r"приложени|программ|калькулятор|онлайн|сервис|скачать|купить|цена|стоимост|бесплатн|заказать|подписк|андроид|android|айфон|iphone|телефон|смартфон"
)


def fetch(q):
    url = API + "?" + urllib.parse.urlencode(
        {"q": q, "api_key": "free", "format": "csv", "num": NUM})
    for a in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    url, headers={"User-Agent": "p31-research/1.0"}), timeout=60) as r:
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
    summary, errors, seed_broad = {}, [], {}
    for cl, seeds in CLUSTERS.items():
        allr = {}
        sb = 0
        for s in seeds:
            rows, err = fetch(s)
            if err:
                errors.append([cl, s, err])
            b = next((r["broad"] for r in rows if r["phrase"] == s), 0)
            if not b and rows:
                b = max(r["broad"] for r in rows)
            seed_broad[s] = b
            sb += b
            for r in rows:
                allr.setdefault(r["phrase"], r)
            time.sleep(PAUSE)
        ex = sum(r["exact"] for r in allr.values())
        app = sum(r["exact"] for r in allr.values() if APP_RE.search(r["phrase"]))
        with (OUT / f"{cl}.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["phrase", "broad_world", "exact_world", "product_intent"])
            for r in sorted(allr.values(), key=lambda x: -x["exact"]):
                w.writerow([r["phrase"], r["broad"], r["exact"], int(bool(APP_RE.search(r["phrase"])))])
        summary[cl] = {"seeds": {s: seed_broad[s] for s in seeds}, "broad_seeds": sb,
                       "phrases": len(allr), "exact_sum": ex, "product_exact": app,
                       "product_share": round(app / ex, 4) if ex else 0}
        print(f"{cl:16s} фраз={len(allr):5d} Σширок(сиды)={sb:9d} Σ!точн={ex:8d} продукт={app:6d} ({summary[cl]['product_share']:.1%})")
    ks = {a: ANCHORS[a] / seed_broad[a] for a in ANCHORS if seed_broad.get(a)}
    k = math.exp(sum(math.log(v) for v in ks.values()) / len(ks)) if ks else None
    print("Калибровка k по якорям:", {a: round(v, 2) for a, v in ks.items()}, "геом.ср.", round(k, 2) if k else k)
    json.dump({"k": k, "k_anchors": ks, "clusters": summary, "errors": errors},
              (OUT / "summary.json").open("w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
