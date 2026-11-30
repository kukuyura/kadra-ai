#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
S01+P02b «Таблички и визитки QR/NFC»: спрос по кластерам без свежего Wordstat.

Источник: бесплатный API Букварикса (архивный снимок Wordstat, регион «Весь мир»).
Калибровка: якоря с известной частотностью Wordstat РФ из data/wordstat/summary.csv (S01, P02b).
k = Wordstat_РФ / Букварикс_широкая по каждому якорю, геометрическое среднее.

Для каждого кластера:
  broad_seeds   — сумма широких частот сидов (пересекаются → верхняя граница);
  exact_sum     — сумма «!точных» частот уникальных фраз (нижняя граница);
  service_exact — «!точные» во фразах с интентом «купить услугу/сервис» (§34/§40);
  brand_exact   — «сделай сам / бесплатно / платформа» (DIY, бренды бесплатных сервисов) — в столбце brand.

Запуск:  python3 -I scripts/s01_bukvarix.py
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

# Wordstat РФ, 30 дн., съём 2026-09-29 (data/wordstat/summary.csv, широкая частота)
ANCHORS = {
    "qr код для отзывов": 1177,
    "табличка с qr кодом": 645,
    "nfc визитка": 942,
    "электронная визитка": 3237,
    "цифровая визитка": 606,
}

CLUSTERS = {
    "01_reviews": ["qr код для отзывов", "табличка для отзывов", "nfc метка для отзывов", "nfc табличка",
                   "nfc наклейка для отзывов", "наклейка для отзывов", "табличка яндекс карты",
                   "табличка 2гис", "nfc для отзывов"],
    "02_tips": ["табличка для чаевых", "qr код для чаевых", "чаевые по qr коду", "табличка чаевые",
                "нетмонет", "cloudtips", "чаевые т банк", "чаевые сбербанк"],
    "03_menu": ["qr меню", "электронное меню для ресторана", "меню по qr коду", "qr меню для кафе",
                "qr меню бесплатно"],
    "04_wifi": ["табличка wifi", "табличка вай фай", "qr код wifi", "qr код вай фай"],
    "05_plates": ["табличка с qr кодом", "таблички с qr кодом на стол", "наклейка с qr кодом",
                  "nfc метки купить", "nfc наклейки", "тейбл тент", "табличка с nfc"],
    "06_nfc_card": ["nfc визитка", "визитка с nfc", "умная визитка", "металлическая визитка",
                    "nfc визитки заказать", "nfc брелок"],
    "07_e_card": ["электронная визитка", "цифровая визитка", "qr визитка", "визитка с qr кодом",
                  "онлайн визитка", "визитка taplink"],
}

SERVICE_RE = re.compile(
    r"купит|заказ|изготовл|цен[аы]|стоимост|под ключ|оптом|производ|магазин|москв|спб|петербург|"
    r"металлич|дерев|акрил|с логотип|корпоратив|для компани|для сотрудник"
)
BRAND_RE = re.compile(
    r"бесплатн|сделать|создать|как |распечат|сгенер|своими|самому|шаблон|скачать|онлайн|приложени|"
    r"яндекс бизнес|нетмонет|netmonet|cloudtips|клаудтипс|т банк|тинькофф|сбер|taplink|таплинк"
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
