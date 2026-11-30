#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A07 + P06b: замер спроса по кластерам «ИИ-сервис для селлеров маркетплейсов» через Букварикс
(ключа Wordstat API в окружении нет; см. docs/TOOLS.md, уроки §38–39 lessons.md).

Букварикс = архивная база Wordstat, регион «Весь мир» -> калибруем по якорям Wordstat РФ
из data/wordstat/summary.csv (съём 2026-09-29).

На каждый сид:
  broad_seed  — широкая частотность сида (Букварикс, «Весь мир»);
  exact_seed  — «!точная» частотность сида;
  rows        — число подфраз в выдаче (до NUM);
  exact_sum   — сумма «!точных» по всем подфразам (нижняя граница объёма кластера);
  comm_*      — подфразы с коммерческими/сервисными маркерами.
Запуск: python3 -I scripts/a07_bukvarix.py [кластер ...]   (только stdlib, пути относительно файла)
"""
import csv, io, math, sys, time, urllib.parse, urllib.request, urllib.error
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
NUM = 1000
PAUSE = 2.0
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"
OUT.mkdir(parents=True, exist_ok=True)

# Якоря Wordstat РФ (30 дней, 2026-09-29), data/wordstat/summary.csv
ANCHORS = {"1с озон": 14678, "1с маркетплейсы": 9242, "1с яндекс маркет": 3189,
           "аналитика wildberries": 530, "1с wildberries": 504, "инфографика для wildberries": 139,
           "расширение для wildberries": 54}

COMM = ["сервис", "программа", "приложени", "бот", "нейросет", "ии ", "gpt", "автомат", "цена", "стоимост",
        "купить", "заказ", "услуг", "под ключ", "бесплатно", "тариф", "платн", "онлайн", "калькулятор",
        "юрист", "помощь", "агентств", "менеджер"]

CLUSTERS = {
    "anchors": list(ANCHORS),
    "A_reviews": ["ответы на отзывы вб", "ответ на отзыв вайлдберриз", "ответы на отзывы wildberries",
                  "ответы на отзывы озон", "автоответ на отзывы", "автоответчик на отзывы вб",
                  "нейросеть для ответов на отзывы", "как отвечать на отзывы покупателей",
                  "шаблоны ответов на отзывы", "ответ на негативный отзыв"],
    "B_seo_cards": ["seo карточки вб", "seo оптимизация карточки", "описание товара для вб",
                    "описание товара нейросеть", "описание карточки товара", "ключевые слова для вб",
                    "подбор ключевых слов для вб", "создание карточки товара вб", "заполнение карточек вб",
                    "карточка товара озон", "rich контент вб", "инфографика для маркетплейсов"],
    "C_analytics": ["аналитика вб", "аналитика озон", "аналитика маркетплейсов", "аналитика wb",
                    "mpstats", "moneyplace", "маяк аналитика", "сервис аналитики маркетплейсов",
                    "анализ конкурентов вб", "аналитика яндекс маркет"],
    "D_marking_cert": ["маркировка для вб", "маркировка товаров для маркетплейсов", "честный знак вайлдберриз",
                       "честный знак озон", "сертификат для вб", "декларация соответствия для вб",
                       "декларация соответствия для маркетплейсов", "сертификация для маркетплейсов",
                       "отказное письмо для вб", "документы для продажи на вб", "какие товары подлежат маркировке",
                       "маркировка одежды для вб", "маркировка косметики", "состав в карточке товара",
                       "тр тс маркировка", "блокировка карточки вб"],
    "E_unit": ["юнит экономика вб", "юнит экономика маркетплейс", "калькулятор вб", "калькулятор озон",
               "калькулятор маркетплейсов", "отчет вб", "финансовый отчет вб", "опиу для селлера",
               "расчет прибыли вб", "себестоимость вб"],
    "F_repricer": ["репрайсер", "репрайсер вб", "репрайсер озон", "управление ценами на маркетплейсах",
                   "автоматическое изменение цен вб", "биддер вб", "управление рекламой вб", "реклама на вб"],
    "G_supplies": ["поставка на вб", "поставки вб", "планирование поставок вб", "расчет поставки вб",
                   "автобронирование поставок", "слоты вб", "бот поставок вб", "поставка на озон",
                   "коэффициент приемки вб"],
    "H_fines_disputes": ["штрафы вб", "штраф вайлдберриз", "штрафы озон", "оспорить штраф вб",
                         "претензия вайлдберриз", "подмена товара вб", "потерянный товар вб",
                         "компенсация вб", "суд с вайлдберриз", "юрист по маркетплейсам",
                         "юрист для селлеров", "споры с маркетплейсом", "заблокировали кабинет вб",
                         "жалоба на вайлдберриз", "штраф за маркировку"],
    "I_service_34": ["сервис для селлеров", "сервисы для селлеров", "ии для селлеров", "нейросеть для селлеров",
                     "ии помощник селлера", "менеджер маркетплейса", "менеджер вб", "ведение кабинета вб",
                     "ведение магазина на вб", "автоматизация вб", "программа для селлеров", "ии агент для маркетплейса",
                     "нейросеть для маркетплейсов", "ведение маркетплейсов"],
    "J_brands": ["sellego", "sellerfox", "анабар", "хамстер вб", "eggheads", "sellmonitor", "маяк вб",
                 "mpstats цена", "wildbox", "селлер эксперт"],
    "K_platforms": ["продавец вайлдберриз", "кабинет продавца вб", "селлер озон", "озон селлер",
                    "яндекс маркет для продавцов", "как продавать на вб", "селлер"],
}


def fetch(q):
    params = urllib.parse.urlencode({"q": q, "api_key": "free", "format": "csv", "num": NUM})
    for i in range(4):
        try:
            with urllib.request.urlopen(API + "?" + params, timeout=60) as r:
                return r.read().decode("utf-8-sig")
        except (urllib.error.URLError, TimeoutError) as e:
            print("retry", q, e, file=sys.stderr)
            time.sleep(5 * (i + 1))
    return ""


def parse(text):
    rows = []
    for rec in csv.reader(io.StringIO(text), delimiter=";"):
        if len(rec) < 5 or not rec[3].isdigit():
            continue
        rows.append((rec[0], int(rec[3]), int(rec[4])))
    return rows


def main():
    summary = []
    only = set(sys.argv[1:])
    for cl, seeds in CLUSTERS.items():
        if only and cl not in only:
            continue
        for s in seeds:
            rows = parse(fetch(s))
            time.sleep(PAUSE)
            with open(OUT / f"{cl}__{s.replace(' ', '_').replace('/', '_')}.csv", "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["phrase", "broad", "exact"])
                w.writerows(rows)
            seed = next((r for r in rows if r[0] == s), None)
            comm = [r for r in rows if any(m in r[0] + " " for m in COMM)]
            summary.append({"cluster": cl, "seed": s, "broad_seed": seed[1] if seed else 0,
                            "exact_seed": seed[2] if seed else 0, "rows": len(rows),
                            "exact_sum": sum(r[2] for r in rows),
                            "comm_rows": len(comm), "comm_exact": sum(r[2] for r in comm),
                            "comm_broad_top": "; ".join(f"{r[0]}={r[1]}" for r in sorted(comm, key=lambda x: -x[1])[:6])})
            print(cl, s, summary[-1]["broad_seed"], summary[-1]["exact_seed"], len(rows), flush=True)
    name = "summary.csv" if not only else "summary_" + "_".join(sorted(only)) + ".csv"
    with open(OUT / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0]))
        w.writeheader()
        w.writerows(summary)
    ks = []
    for a, ws in ANCHORS.items():
        b = next((x["broad_seed"] for x in summary if x["seed"] == a and x["cluster"] == "anchors"), 0)
        if b:
            ks.append(ws / b)
            print(f"anchor {a}: wordstat {ws} / bukvarix {b} = k {ws / b:.2f}")
    if ks:
        print("k geomean", round(math.exp(sum(map(math.log, ks)) / len(ks)), 2))


if __name__ == "__main__":
    main()
