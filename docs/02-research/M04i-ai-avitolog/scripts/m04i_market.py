#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M04i «ИИ-авитолог»: спрос по кластерам и интенту («день 0», до съёма сидов M04ix в Wordstat).

Источник: бесплатный API Букварикса (архивный снимок Wordstat, «Весь мир»).
Калибровка: k = Wordstat_РФ(30 дн.) / Букварикс_широкая по якорям из data/wordstat/summary.csv, геом. среднее.
Считаем «!точные» частоты фраз с маркером «авито/avito» (кроме кластеров-брендов).
Интент (§34/§40):
  svc  — покупка сервиса/услуги: сервис, программа, crm, бот, автозагрузк, массов, автоответ, цена, услуг, заказать,
         нанять, ведение, под ключ, агентство, нейросеть/ии для авито, бренды;
  job  — работа/обучение авитологом: курсы, обучение, вакансии, работа, зарплата, как стать, удалённо, заработ;
  diy  — «как…», бесплатно, самостоятельно, «что такое», «кто такой», «это».
Запуск: python3 -I scripts/m04i_market.py → data/bukvarix/<cluster>.csv, data/summary.json
"""
import csv, io, json, math, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"
ANCHORS = {  # Wordstat РФ, 30 дн., широкая; data/wordstat/summary.csv (M01e, A07x, M01a1)
    "аналитика авито": 3521, "расширение для авито": 349, "нейросеть для карточек маркетплейсов": 2467,
    "ответы на отзывы озон": 526, "ии агент для маркетплейса": 199, "1с озон": 14678,
}
CLUSTERS = {
    "01_avitolog": ["авитолог", "услуги авитолога", "авитолог цена", "ведение авито"],
    "02_promo": ["продвижение на авито", "продвижение объявлений на авито", "раскрутка на авито", "реклама на авито"],
    "03_autoload": ["автозагрузка авито", "массовая загрузка объявлений авито", "массовое размещение объявлений авито",
                    "автопостинг авито", "мультипостинг авито", "размещение объявлений на авито"],
    "04_tools": ["сервис для авито", "программа для авито", "crm для авито", "бот для авито", "автоответчик авито",
                 "автоответ авито", "чат бот авито"],
    "05_ai": ["нейросеть для авито", "нейросеть авито", "описание для авито", "текст объявления авито",
              "ии для авито", "фото для авито"],
    "06_brands": ["ави про", "avi pro", "авито про", "авито pro", "авито автозагрузка", "adviz", "aviforce",
                  "avi tool", "a5client", "markoos", "umnico", "lidfly"],
}
AV = re.compile(r"авито|avito|ави про|avi pro|авитолог")
BRANDS = re.compile(r"adviz|aviforce|avi.?tool|a5client|markoos|umnico|lidfly|unitxml|ayi")
JOB = re.compile(r"курс|обучен|ваканс|работ[аы]? |работа$|зарплат|как стать|удален|удалён|заработ|школ|профессия|резюме|научиться|стажир")
SVC = re.compile(r"сервис|программ|crm|црм|срм|бот|автозагрузк|массов|автопостинг|мультипостинг|автоответ|цен[аы]|стоимост|тариф|"
                 r"услуг|заказат|нанять|найти авитолог|ведени|под ключ|агентств|нейросет|\bии\b|chatgpt|gpt|парсер|"
                 r"скачать|купить программ|приложени|расширени|автоподнят|сколько стоит|прайс")
DIY = re.compile(r"как |бесплатн|самостоят|что такое|кто такой|это$|^как|отзыв")


def fetch(q):
    url = API + "?" + urllib.parse.urlencode({"q": q, "api_key": "free", "format": "csv", "num": 1000})
    for a in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"}), timeout=60) as r:
                raw = r.read().decode("utf-8-sig", errors="replace")
            break
        except Exception:  # noqa: BLE001
            time.sleep(8 * (a + 1))
    else:
        return []
    rows = []
    for i, r in enumerate(csv.reader(io.StringIO(raw), delimiter=";")):
        if i and len(r) >= 5:
            try:
                rows.append({"phrase": r[0].strip(), "broad": int(r[3]), "exact": int(r[4])})
            except ValueError:
                pass
    return rows


def intent(p):
    if JOB.search(p):
        return "job"
    if SVC.search(p) or BRANDS.search(p):
        return "svc"
    if DIY.search(p):
        return "diy"
    return "other"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ks = []
    for a, ws in ANCHORS.items():
        rows = fetch(a)
        hit = next((r for r in rows if r["phrase"] == a), None)
        if hit and hit["broad"]:
            ks.append(ws / hit["broad"]); print(f"якорь {a}: WS {ws} / Б {hit['broad']} = {ws/hit['broad']:.2f}")
        time.sleep(1)
    k = math.exp(sum(map(math.log, ks)) / len(ks)) if ks else 1.0
    print(f"k = {k:.2f} по {len(ks)} якорям")
    res, allrows = {}, {}
    for cl, seeds in CLUSTERS.items():
        for s in seeds:
            for r in fetch(s):
                if cl != "06_brands" and not AV.search(r["phrase"]):
                    continue
                if cl == "06_brands" and not (AV.search(r["phrase"]) or BRANDS.search(r["phrase"])):
                    continue
                allrows.setdefault(r["phrase"], dict(r, cluster=cl))
            time.sleep(1)
    for p, r in allrows.items():
        r["intent"] = intent(p)
        c = res.setdefault(r["cluster"], {"exact": 0, "svc": 0, "job": 0, "diy": 0, "other": 0, "n": 0})
        c["exact"] += r["exact"]; c[r["intent"]] += r["exact"]; c["n"] += 1
    tot = {x: sum(c[x] for c in res.values()) for x in ("exact", "svc", "job", "diy", "other")}
    with open(OUT / "all.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["cluster", "phrase", "broad", "exact", "intent", "exact_rf_est"])
        for p, r in sorted(allrows.items(), key=lambda x: -x[1]["exact"]):
            w.writerow([r["cluster"], p, r["broad"], r["exact"], r["intent"], round(r["exact"] * k)])
    summ = {"k": round(k, 2), "anchors": len(ks), "clusters": {c: {**v, "exact_rf": round(v["exact"] * k)} for c, v in res.items()},
            "total_exact_rf": round(tot["exact"] * k), "svc_rf": round(tot["svc"] * k), "job_rf": round(tot["job"] * k),
            "diy_rf": round(tot["diy"] * k), "svc_share": round(tot["svc"] / max(tot["exact"], 1), 3)}
    (ROOT / "data" / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1))
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
