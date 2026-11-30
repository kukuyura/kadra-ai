#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M04a «Управление отзывами на Яндекс Картах/2ГИС»: спрос по кластерам и интенту (до съёма сидов M04ax).

Источник: бесплатный API Букварикса (архивный снимок Wordstat, «Весь мир»).
Калибровка: k = Wordstat_РФ / Букварикс_широкая по якорям из data/wordstat/summary.csv, геом. среднее.
Чтобы отсечь шум широкого соответствия («управление образования отзывы»), считаем только «!точные»
частоты фраз, где есть гео-маркер (карт|2гис|гис|геосервис|репутац|serm|серм|бизнес) или фраза из сидов.

Интент (§34/§40):
  svc   — покупка сервиса/услуги легально: сервис, программа, платформа, управлен, мониторинг, агентств,
          цена/стоимость/тариф, продвижение, заказать/услуг (без «отзыв(ы) заказать/купить»);
  black — накрутка/покупка отзывов: накрут, купить отзыв, заказать отзыв, написание, деньги за, заработ;
  diy   — «как…», «бесплатно», «удалить», «оставить/написать отзыв» (потребитель), бренды бесплатных функций.
Запуск:  python3 -I scripts/m04a_bukvarix.py   → data/bukvarix/<cluster>.csv, summary.json
"""
import csv, io, json, math, re, time, urllib.parse, urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"
ANCHORS = {  # Wordstat РФ, 30 дн., съём 2026-09-29 / 2026-11-12, широкая
    "отзывы на яндекс картах": 18198, "накрутка отзывов яндекс карты": 814, "виджет отзывов на сайт": 325,
    "qr код для отзывов": 1177, "nfc карта для отзывов": 222, "аудит яндекс директ": 326,
}
CLUSTERS = {
    "01_manage": ["управление отзывами", "управление репутацией", "мониторинг отзывов", "сервис отзывов",
                  "работа с отзывами", "сервис управления отзывами", "serm", "управление репутацией в интернете"],
    "02_answers": ["ответы на отзывы", "ответить на отзыв", "ответ на отзыв", "нейросеть для ответов на отзывы"],
    "03_collect": ["сбор отзывов", "как получить отзывы", "больше отзывов", "как собрать отзывы",
                   "как увеличить количество отзывов", "рейтинг на яндекс картах"],
    "04_geo_promo": ["продвижение на яндекс картах", "продвижение в 2гис", "продвижение на картах",
                     "продвижение в геосервисах", "яндекс бизнес"],
    "05_removal": ["удаление отзывов", "удалить отзыв", "удалить негативный отзыв", "негативные отзывы"],
    "06_blackhat": ["накрутка отзывов", "купить отзывы", "заказать отзывы", "написание отзывов"],
    "07_2gis": ["отзывы 2гис", "отзыв в 2гис"],
    "08_brands": ["rocketdata", "рокетдата", "myreviews", "repometr", "revvy", "girafffe", "zoon",
                  "getloyalty", "2гис для бизнеса", "яндекс бизнес отзывы"],
}
GEO = re.compile(r"карт|2гис|гис|геосервис|репутац|serm|серм|бизнес|rocketdata|рокетдата|myreviews|repometr|revvy|girafffe|zoon|getloyalty|компани|организац|клиент")
BLACK = re.compile(r"накрут|купит.{0,15}отзыв|отзыв.{0,15}купит|заказат.{0,10}отзыв|отзыв.{0,10}заказ|написан|деньги за|заработ|за деньги|платн.{0,5} отзыв|биржа|нужны отзывы|сделать отзыв|положительн")
SVC = re.compile(r"сервис|программ|платформ|управлен|мониторинг|агентств|цен[аы]|стоимост|тариф|продвижен|услуг|заказат|под ключ|компани[яи] по|специалист|serm|серм|rocketdata|myreviews|repometr|revvy|girafffe|getloyalty")
DIY = re.compile(r"как |бесплатн|удалит|удален|оставить|написать|почему|где |не вид|не проход|модерац|правила|что делать|можно ли|самостоят")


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
    if BLACK.search(p):
        return "black"
    if SVC.search(p):
        return "svc"
    if DIY.search(p):
        return "diy"
    return "other"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    seen, summary, kk = set(), {}, []
    for a, ws in ANCHORS.items():
        hit = next((r for r in fetch(a) if r["phrase"] == a), None)
        if hit and hit["broad"]:
            kk.append((a, ws, hit["broad"], ws / hit["broad"]))
        time.sleep(2)
    k = math.exp(sum(math.log(x[3]) for x in kk) / len(kk)) if kk else 1.0
    for cl, seeds in CLUSTERS.items():
        allr = {}
        for s in seeds:
            for r in fetch(s):
                if r["phrase"] == s or GEO.search(r["phrase"]):
                    allr.setdefault(r["phrase"], r)
            time.sleep(2)
        rows = [dict(r, intent=intent(r["phrase"])) for p, r in allr.items() if p not in seen]
        seen.update(allr)
        rows.sort(key=lambda r: -r["exact"])
        with open(OUT / f"{cl}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["phrase", "broad", "exact", "intent"]); w.writeheader(); w.writerows(rows)
        agg = {i: sum(r["exact"] for r in rows if r["intent"] == i) for i in ("svc", "black", "diy", "other")}
        tot = sum(agg.values()) or 1
        summary[cl] = {"exact_total": tot, **agg, "svc_share": round(agg["svc"] / tot, 3),
                       "exact_total_rf": round(tot * k), "svc_rf": round(agg["svc"] * k),
                       "top_svc": [(r["phrase"], r["exact"]) for r in rows if r["intent"] == "svc"][:12]}
    summary["_k"] = {"k": round(k, 2), "anchors": kk}
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    for cl, v in summary.items():
        if cl != "_k":
            print(cl, v["exact_total"], "svc", v["svc"], v["svc_share"], "black", v["black"], "diy", v["diy"])
    print("k", summary["_k"])


if __name__ == "__main__":
    main()
