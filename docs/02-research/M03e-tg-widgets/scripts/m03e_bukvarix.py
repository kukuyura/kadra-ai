#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M03e «Конструктор TG-ботов с виджетами»: спрос без свежего Wordstat (§38–39, урок 11).
Источник: бесплатный API Букварикса (архивный снимок, «Весь мир»).
Калибровка: якоря M03 из data/wordstat/summary.csv (Wordstat РФ, 30 дн.), k = геом. среднее WS/Букв.(широкая).
Метрики кластера: сумма «!точных» частот уникальных фраз; buy — интент сервиса/покупки (§34).
Запуск: python3 -I scripts/m03e_bukvarix.py [--analyze]  → data/bukvarix/<кластер>.csv, summary.json
"""
import csv, io, json, math, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"
ANCHORS = {"магазин в телеграм": 1181, "бот для записи клиентов": 191, "платный канал телеграм": 982,
           "платная подписка телеграм": 495, "бот магазин телеграм": 196}
CLUSTERS = {
    "C1_tg_constructor": ["конструктор телеграм ботов", "конструктор ботов телеграм", "конструктор telegram ботов",
                          "конструктор бота в телеграм"],
    "C2_create_tg_bot": ["создать бота в телеграм", "создать телеграм бота", "как создать бота в телеграм",
                         "сделать бота в телеграм"],
    "C3_chatbot_constructor": ["конструктор чат ботов", "конструктор чат бота", "платформа для чат ботов"],
    "C4_order_bot": ["заказать телеграм бота", "разработка телеграм бота", "телеграм бот под ключ",
                     "создание телеграм бота цена", "чат бот для бизнеса"],
    "C5_brands": ["salebot", "bothelp", "puzzlebot", "leadteh", "sendpulse чат бот", "aimylogic"],
    "C6_max_bot": ["бот в max", "бот для max", "создать бота в max", "конструктор ботов max", "чат бот макс"],
    "C7_interactive": ["mini app телеграм", "мини приложение телеграм", "квиз в телеграм", "калькулятор в телеграм боте",
                       "виджет телеграм бот", "форма в телеграм боте"],
}
BUY_RE = re.compile(r"конструктор|заказ|купить|цен[аы]|стоимост|сколько стоит|сервис|платформ|под ключ|"
                    r"разработ|тариф|для бизнеса|без программ|без кода|no ?code|salebot|bothelp|puzzlebot|leadteh|"
                    r"sendpulse|aimylogic|услуг|агентств|фрилансер")
INFO_RE = re.compile(r"бесплатн|как |python|питон|aiogram|скачать|github|код |botfather|своими|самому|урок|курс")


def fetch(q):
    url = API + "?" + urllib.parse.urlencode({"q": q, "api_key": "free", "format": "csv", "num": 1000})
    err = ""
    for a in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"}),
                                        timeout=60) as r:
                raw = r.read().decode("utf-8-sig", errors="replace")
            break
        except Exception as e:  # noqa: BLE001
            err = repr(e); time.sleep(5 * (a + 1))
    else:
        return [], err
    rows = []
    for i, r in enumerate(csv.reader(io.StringIO(raw), delimiter=";")):
        if i and len(r) >= 5:
            try:
                rows.append((r[0].strip().lower(), int(r[3] or 0), int(r[4] or 0)))  # фраза, широкая, !точная
            except ValueError:
                pass
    return rows, ""


def cached(q):
    f = OUT / (re.sub(r"\W+", "_", q) + ".csv")
    if f.exists():
        return [(a, int(b), int(c)) for a, b, c in csv.reader(f.open())]
    if "--analyze" in sys.argv:
        return []
    rows, err = fetch(q); time.sleep(1.5)
    if err:
        print("ERR", q, err); return []
    csv.writer(f.open("w")).writerows(rows)
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ks = []
    for a, ws in ANCHORS.items():
        rows = cached(a)
        b = next((w for p, w, _ in rows if p == a), 0) or (rows[0][1] if rows else 0)
        if b:
            ks.append(ws / b)
        print(f"anchor {a}: WS={ws} Bx={b}")
    k = math.exp(sum(map(math.log, ks)) / len(ks)) if ks else 1.0
    res = {"k": round(k, 2), "k_range": [round(min(ks), 2), round(max(ks), 2)] if ks else None, "clusters": {}}
    for c, seeds in CLUSTERS.items():
        seen = {}
        heads = {}
        for s in seeds:
            rows = cached(s)
            heads[s] = next((w for p, w, _ in rows if p == s), rows[0][1] if rows else 0)
            for p, w, e in rows:
                seen[p] = e
        tot = sum(seen.values()); buy = sum(e for p, e in seen.items() if BUY_RE.search(p) and not INFO_RE.search(p))
        top = sorted(seen.items(), key=lambda x: -x[1])[:8]
        res["clusters"][c] = {"heads_broad_bx": heads, "heads_broad_rf": {s: round(v * k) for s, v in heads.items()},
                              "exact_sum_rf": round(tot * k), "buy_exact_rf": round(buy * k),
                              "buy_share": round(buy / tot, 2) if tot else 0, "n_phrases": len(seen),
                              "top_exact": [(p, round(e * k)) for p, e in top]}
    (OUT / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
