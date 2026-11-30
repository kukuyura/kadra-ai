#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
C01 «Авторский онлайн-курс по product management»: спрос по кластерам и интенту (до съёма сидов C01x).

Источник: бесплатный API Букварикса (архивный снимок Wordstat, «Весь мир»).
Калибровка: k = Wordstat_РФ / Букварикс_широкая по якорям из data/wordstat/summary.csv (геом. среднее).
Объём кластера = широкая частота головной фразы × k (головы не пересекаются);
интент — по сумме «!точных» частот всех фраз выдачи с PM-маркером.
Интент:  buy  — курс/обучение/школа/цена/стоимость/отзывы/записаться/лучшие/онлайн/с нуля/сертификат;
         free — бесплатн/скачать/торрент/слив;  info — кто такой/зарплата/вакансии/обязанности/книги/что такое.
Запуск:  python3 -I scripts/c01_market.py → data/bukvarix/*.csv, data/summary.json
"""
import csv, io, json, math, re, time, urllib.parse, urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"
ANCHORS = {  # Wordstat РФ, 30 дн., широкая, data/wordstat/summary.csv
    "рейтинг онлайн курсов": 935, "система обучения персонала": 2985, "программа для обучения сотрудников": 1109,
    "микрообучение": 945, "продвижение онлайн школы": 192, "документы для онлайн школы": 323,
    "обучение покеру": 1821, "курс финансовой грамотности для детей": 251,
}
CLUSTERS = {  # голова (для объёма) + доп. запросы (для интента)
    "01_pm_ru": ["продакт менеджер", "продакт менеджмент", "продакт менеджера", "курс продакт"],
    "02_pm_en": ["product manager", "product management", "продуктовый менеджер", "менеджер продукта"],
    "03_po_owner": ["product owner", "продакт овнер", "владелец продукта"],
    "04_skills": ["продуктовый подход", "продуктовая аналитика", "custdev", "jtbd", "cjm", "юнит экономика продукта",
                  "продуктовые метрики", "roadmap продукта", "гипотезы продукт"],
    "05_brands": ["productstar", "продакт стар", "product university", "gopractice", "go practice", "симулятор продакт",
                  "karpov courses", "яндекс практикум продакт", "skillbox продакт", "нетология продакт", "otus product"],
}
HEADS = {"01_pm_ru": ["продакт менеджер", "продакт менеджмент"], "02_pm_en": ["product manager", "product management", "продуктовый менеджер", "менеджер продукта"],
         "03_po_owner": ["product owner", "продакт овнер", "владелец продукта"],
         "04_skills": ["продуктовая аналитика", "custdev", "jtbd", "cjm", "продуктовые метрики"],
         "05_brands": ["productstar", "product university", "gopractice", "karpov courses"]}
PM = re.compile(r"продакт|product|продукт|custdev|кастдев|jtbd|cjm|юнит|gopractice|go practice|karpov|карпов|практикум|skillbox|нетолог|otus|отус")
FREE = re.compile(r"бесплатн|скачать|торрент|слив|free")
INFO = re.compile(r"кто так|зарплат|ваканс|обязанност|книг|что так|что делает|резюме|собеседован|чем занима|работа |hh|функци|отличи|это |википед|перевод|шаблон|пример")
BUY = re.compile(r"курс|обучен|школ|учит|научит|стать|цен[аы]|стоимост|отзыв|записат|лучш|онлайн|с нуля|сертиф|программ|тренинг|наставник|ментор|буткемп|интенсив|практикум|симулятор|productstar|продакт стар|university|karpov|skillbox|нетолог|otus")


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
    if FREE.search(p):
        return "free"
    if INFO.search(p):
        return "info"
    if BUY.search(p):
        return "buy"
    return "other"


def head_broad(q):
    for r in fetch(q):
        if r["phrase"] == q:
            return r["broad"]
    return 0


COURSE_HEADS = {  # головы курсового интента (широкая, не пересекаются) + инфо/бренды для сравнения
    "course": ["продакт курсы", "обучение продакт менеджер", "product manager курсы", "обучение product manager",
               "курсы менеджер продукта", "курсы product owner"],
    "course_adjacent": ["курс продуктовая аналитика", "курс юнит экономика"],
    "info": ["продакт менеджер это", "вакансии продакт менеджер", "продакт менеджер зарплата", "продакт менеджер собеседование"],
    "brands": ["go practice", "productstar", "product university", "яндекс практикум продакт", "karpov courses"],
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ratios = {}
    for a, ws in ANCHORS.items():
        b = head_broad(a)
        if b:
            ratios[a] = {"ws": ws, "bx": b, "k": round(ws / b, 3)}
        time.sleep(1)
    k = math.exp(sum(math.log(v["k"]) for v in ratios.values()) / len(ratios)) if ratios else 1.0
    summary = {"k": round(k, 3), "anchors": ratios, "clusters": {}}
    allrows = {}
    for cl, qs in CLUSTERS.items():
        seen, heads = {}, {}
        for q in qs:
            rows = fetch(q)
            time.sleep(1)
            for r in rows:
                if r["phrase"] == q and q in HEADS[cl]:
                    heads[q] = r["broad"]
                if PM.search(r["phrase"]):
                    seen[r["phrase"]] = r
        it = {"buy": 0, "free": 0, "info": 0, "other": 0}
        for p, r in seen.items():
            it[intent(p)] += r["exact"]
        tot = sum(it.values()) or 1
        with open(OUT / f"{cl}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["phrase", "broad", "exact", "intent"])
            for p, r in sorted(seen.items(), key=lambda x: -x[1]["broad"]):
                w.writerow([p, r["broad"], r["exact"], intent(p)])
        allrows.update(seen)
        summary["clusters"][cl] = {"heads_bx": heads, "volume_ws_est": round(sum(heads.values()) * k),
                                   "phrases": len(seen), "exact_sum": tot,
                                   "intent_share": {a: round(b / tot, 3) for a, b in it.items()}}
    summary["course_heads"] = {}
    for g, qs in COURSE_HEADS.items():
        vals = {}
        for q in qs:
            vals[q] = round(head_broad(q) * k); time.sleep(1)
        summary["course_heads"][g] = {"phrases": vals, "sum_ws_est": sum(vals.values())}
    top = sorted(allrows.values(), key=lambda r: -r["exact"])[:40]
    summary["top_exact"] = [[r["phrase"], r["broad"], r["exact"], intent(r["phrase"])] for r in top]
    (ROOT / "data" / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
