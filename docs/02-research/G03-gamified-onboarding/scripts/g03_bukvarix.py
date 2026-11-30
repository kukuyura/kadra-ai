#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
G03 «Геймифицированный онбординг линейного персонала»: спрос по кластерам без свежего Wordstat.
Источник: бесплатный API Букварикса (архив Wordstat, «Весь мир»); калибровка k по якорям
из data/wordstat/summary.csv (Wordstat РФ, 30 дн.). Логика — как в A03 (a03_bukvarix.py).
Запуск: python3 -I scripts/g03_bukvarix.py  -> data/bukvarix/<cluster>.csv, summary.json
"""
import csv, io, json, math, re, time, urllib.parse, urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
NUM = 1000
PAUSE = 2.0
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"

ANCHORS = {
    "адаптация новых сотрудников": 3248,
    "онбординг сотрудников": 464,
    "микрообучение": 651,
    "корпоративное обучение онлайн": 153,
    "массовый подбор персонала": 705,
}

CLUSTERS = {
    "01_lms_buy": ["система дистанционного обучения", "сдо для обучения персонала", "lms система", "lms платформа",
                   "платформа для обучения сотрудников", "система обучения персонала", "программа для обучения сотрудников",
                   "lms для бизнеса", "сдо купить", "lms цена", "корпоративная система обучения", "сдо для бизнеса"],
    "02_retail_horeca": ["обучение персонала ресторана", "обучение официантов", "обучение продавцов",
                         "обучение продавцов консультантов", "обучение персонала магазина", "обучение кассиров",
                         "стандарты обслуживания ресторана", "обучение бариста", "обучение линейного персонала",
                         "обучение персонала общепита", "обучение персонала розничной сети", "обучение поваров"],
    "03_onboarding": ["адаптация новых сотрудников", "онбординг сотрудников", "онбординг",
                      "программа адаптации персонала", "чек лист адаптации", "адаптация персонала",
                      "наставничество на предприятии", "система адаптации персонала"],
    "04_gamification": ["геймификация обучения", "геймификация персонала", "геймификация в обучении сотрудников",
                        "геймификация для бизнеса", "игровое обучение сотрудников", "геймификация в hr",
                        "геймификация платформа"],
    "05_micro_mobile": ["микрообучение", "мобильное обучение сотрудников", "обучение сотрудников в телеграм",
                        "бот для обучения сотрудников", "тестирование сотрудников онлайн", "аттестация персонала онлайн",
                        "мобильное приложение для обучения сотрудников"],
    "06_brands": ["ispring", "teachbase", "mirapolis", "битрикс24 обучение", "websoft hcm", "getcourse",
                  "edvibe", "антитренинги", "skillspace", "ispring learn", "unicraft", "гипербатон",
                  "skillbox для бизнеса", "eto platform", "coreapp"],
}

SERVICE_RE = re.compile(
    r"купить|цен[аы]|стоимост|тариф|заказ|сервис|программ|платформ|систем|сдо|lms|лмс|приложени|"
    r"бот|под ключ|внедрен|для бизнеса|для компании|для ресторан|для магазин|разработ")
BRAND_RE = re.compile(
    r"ispring|испринг|teachbase|тичбейс|mirapolis|мираполис|битрикс|websoft|вебсофт|getcourse|геткурс|"
    r"edvibe|антитренинг|skillspace|unicraft|юникрафт|гипербатон|skillbox|eto|coreapp|iiko|айко|r.keeper|moodle|мудл")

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
