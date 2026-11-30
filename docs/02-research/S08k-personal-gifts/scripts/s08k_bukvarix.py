#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
S08k «Персональные ИИ-подарки»: спрос по 12 форматам без свежего Wordstat (§38–39).

Источник: бесплатный API Букварикса (архивный снимок Wordstat, регион «Весь мир»).
Калибровка: якоря S08a–S08k из data/wordstat/summary.csv (Wordstat РФ, 30 дн., съём 2026-09-29).
k = Wordstat_РФ / Букварикс_широкая, геометрическое среднее.

Для каждого формата:
  exact_sum  — сумма «!точных» частот уникальных фраз выдачи (объём кластера, без двойного счёта);
  buy_exact  — фразы с интентом покупки (заказ/купить/цена/студия/сервис/доставка/сертификат…) §34/§40;
  ai_exact   — фразы с «ии/нейросеть»; diy_exact — «своими руками/бесплатно/скачать/шаблон/сценарий…».
Запуск:  python3 -I scripts/s08k_bukvarix.py [--analyze]  (--analyze — без запросов, по кешу) → data/bukvarix/<формат>.csv, data/bukvarix/summary.json
"""
import csv, io, json, math, re, time, urllib.parse, urllib.request
from pathlib import Path

API = "http://api.bukvarix.com/v1/keywords/"
NUM, PAUSE = 1000, 1.5
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bukvarix"

ANCHORS = {  # Wordstat РФ, широкая, data/wordstat/summary.csv
    "песня в подарок": 13395, "именная книга для ребенка": 1003, "книга где ребенок главный герой": 643,
    "квест в подарок": 3746, "квест в коробке": 462, "фильм на юбилей": 2328,
    "портрет по фото на холсте": 1934, "книга из переписки": 2148, "газета на юбилей": 495,
    "персональная сказка для ребенка": 172,
}
CLUSTERS = {
    "F01_song": ["песня в подарок", "заказать песню", "песня на заказ", "именная песня", "персональная песня",
                 "ии песня в подарок", "песня про мужа на заказ"],
    "F02_kids_book": ["именная книга", "персональная книга", "книга где ребенок главный герой",
                      "персональная сказка", "именная сказка", "сказка про ребенка на заказ"],
    "F03_life_book": ["книга о нас", "книга о любви в подарок", "книга про пару", "книга о маме в подарок",
                      "книга воспоминаний", "книга о жизни на заказ", "книга из переписки", "книга о семье на заказ",
                      "книга в подарок о человеке"],
    "F04_video": ["видео поздравление", "именное видео поздравление", "видеопоздравление на заказ",
                  "поздравление от деда мороза", "видео поздравление от звезды", "фильм на юбилей",
                  "слайд шоу на юбилей"],
    "F05_portrait": ["портрет по фото", "картина по фото", "шарж по фото", "портрет в подарок"],
    "F06_poster": ["карта звездного неба", "постер в подарок", "постер по фото", "постер карта",
                   "постер с историей", "постер метрика", "карта города постер"],
    "F07_quest": ["квест в подарок", "квест в коробке", "детективная игра в коробке", "детективный квест",
                  "квест на день рождения", "квест для мужа", "квест для девушки", "квест для парня"],
    "F08_comic": ["комикс по фото", "комикс в подарок", "комикс о паре", "комикс на заказ", "комикс про"],
    "F09_game": ["настольная игра о паре", "игра в подарок", "персональная настольная игра",
                 "викторина о юбиляре", "настольная игра на заказ", "монополия на заказ", "игра про пару"],
    "F10_newspaper": ["газета на юбилей", "журнал на юбилей", "газета в подарок", "журнал в подарок"],
    "F11_poems": ["стихи на заказ", "поздравление стихами на заказ", "стих в подарок", "поэма на заказ"],
    "F12_cartoon": ["мультфильм по фото", "мультик про ребенка", "мультфильм в подарок", "мультфильм на заказ"],
}
BUY_RE = re.compile(r"заказ|купить|куплю|цен[аы]|стоимост|сколько стоит|магазин|студи|сервис|доставк|"
                    r"изготов|сертификат|интернет|москв|спб|петербург|недорого|под ключ|где сделать|кто дела")
AI_RE = re.compile(r"(^| )(ии|ai)( |$)|нейросет|искусствен")
DIY_RE = re.compile(r"своими руками|бесплатн|скачать|шаблон|сценари|загадк|задани|записк|текст|как сделать|"
                    r"распечат|онлайн бесплатно|идеи|пример|минус|караоке|слушать|смотреть")
STOP = {"в", "на", "для", "о", "об", "про", "с", "по", "от", "где", "и", "к"}


def norm(p):
    return tuple(sorted(w for w in p.lower().split() if w not in STOP))


def fetch(q):
    url = API + "?" + urllib.parse.urlencode({"q": q, "api_key": "free", "format": "csv", "num": NUM})
    for a in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    url, headers={"User-Agent": "research-client/1.0"}), timeout=60) as r:
                raw = r.read().decode("utf-8-sig", errors="replace")
            break
        except Exception as e:  # noqa: BLE001
            err = repr(e); time.sleep(6 * (a + 1))
    else:
        return [], err
    rows = []
    for i, r in enumerate(csv.reader(io.StringIO(raw), delimiter=";")):
        if i and len(r) >= 5:
            try:
                rows.append({"phrase": r[0].strip(), "broad": int(r[3]), "exact": int(r[4])})
            except ValueError:
                pass
    return rows, None


def seed_hit(rows, s):
    for r in rows:
        if r["phrase"] == s:
            return r
    n = norm(s)
    cand = [r for r in rows if norm(r["phrase"]) == n]
    return max(cand, key=lambda r: r["broad"]) if cand else None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    summary, errors, seed_broad = {}, [], {}
    clusters = dict(CLUSTERS); clusters["Z_anchors"] = [a for a in ANCHORS if not any(a in v for v in CLUSTERS.values())]
    cache = {}
    for cl, seeds in clusters.items():
        allr = {}
        for s in seeds:
            if s not in cache:
                cache[s] = fetch(s); time.sleep(PAUSE)
            rows, err = cache[s]
            if err:
                errors.append([cl, s, err])
            hit = seed_hit(rows, s)
            seed_broad[s] = hit["broad"] if hit else 0
            for r in rows:
                allr.setdefault(r["phrase"], r)
        ex = sum(r["exact"] for r in allr.values())
        f = lambda rx: sum(r["exact"] for r in allr.values() if rx.search(r["phrase"]))
        buy, ai, diy = f(BUY_RE), f(AI_RE), f(DIY_RE)
        with (OUT / f"{cl}.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["phrase", "broad_world", "exact_world", "buy", "ai", "diy"])
            for r in sorted(allr.values(), key=lambda x: -x["exact"]):
                p = r["phrase"]
                w.writerow([p, r["broad"], r["exact"], int(bool(BUY_RE.search(p))),
                            int(bool(AI_RE.search(p))), int(bool(DIY_RE.search(p)))])
        top_buy = sorted((r for r in allr.values() if BUY_RE.search(r["phrase"])), key=lambda x: -x["exact"])[:8]
        summary[cl] = {"seeds": {s: seed_broad[s] for s in seeds}, "phrases": len(allr), "exact_sum": ex,
                       "buy_exact": buy, "buy_share": round(buy / ex, 4) if ex else 0, "ai_exact": ai,
                       "diy_exact": diy, "top_buy": [[r["phrase"], r["exact"]] for r in top_buy]}
        print(f"{cl:15s} фраз={len(allr):5d} Σ!точн={ex:7d} покупка={buy:6d} ({summary[cl]['buy_share']:.1%}) "
              f"ии={ai:5d} diy={diy:6d}")
    ks = {a: ANCHORS[a] / seed_broad[a] for a in ANCHORS if seed_broad.get(a)}
    k = math.exp(sum(math.log(v) for v in ks.values()) / len(ks)) if ks else None
    print("k по якорям:", {a: round(v, 2) for a, v in ks.items()}, "геом.ср.", round(k, 2) if k else k)
    for cl in CLUSTERS:
        s = summary[cl]
        s["exact_rf"] = round(s["exact_sum"] * k); s["buy_rf"] = round(s["buy_exact"] * k)
    json.dump({"k": k, "k_anchors": ks, "clusters": summary, "errors": errors},
              (OUT / "summary.json").open("w", encoding="utf-8"), ensure_ascii=False, indent=1)



# ---- Пост-обработка без повторных запросов: «подарочная» релевантность по формату ----
REL = {
    "F01_song": (r"песн.*(подар|заказ|ии|нейросет|именн|персонал|про (мужа|маму|жену|папу|сына|дочь)|юбиле|свадьб)|"
                 r"(подар|заказ|именн|персонал).*песн", r"работа|вакан|минус|караоке|слушать|текст"),
    "F02_kids_book": (r"(книг|сказк).*(именн|персонал|главн\w* геро|про ребенка|с фото)|(именн|персонал).*(книг|сказк)",
                      r"читать|скачать|своими руками"),
    "F03_life_book": (r"книг\w* .*(о нас|про нас|про пар|о любви в подар|о маме|о семье|о человеке|о жизни|история семьи|"
                      r"из переписки|воспоминан\w* (заказ|подар|напис|издат))", r"замятин|гогол|сталин|булгак|скачать|читать|автор|fb2|героев"),
    "F04_video": (r"(видео|фильм|слайд|ролик).*(поздрав|юбиле)|видеопоздрав|поздравлени\w* от (деда мороза|звезд)",
                  r"скачать|бесплатно|смотреть|футаж|нарезк|музык|песни на|прикол"),
    "F05_portrait": (r"(портрет|картин|шарж|арт).*(по фото|с фото|по фотограф|в подар)", r"своими руками|как нарисовать|онлайн бесплатно"),
    "F06_poster": (r"(постер|звездн\w* неб).*(подар|по дате|определенн|дат[уы] |купить|заказ|рожден|свадьб|знакомств)|"
                   r"постер.*(фото|метрик|карт)", r"онлайн|реальном|созвезд|скачать|бесплатн"),
    "F07_quest": (r"квест.*(подар|коробк|мужу|для мужа|парн|девушк|любим|жен|по дому|квартир|дома)|детективн\w* (игр|квест).*(коробк|дом|подар)",
                  r"москв|спб|петербург|построй корабль|мм2|роблокс|майнкрафт"),
    "F08_comic": (r"комикс.*(по фото|подар|о пар|про пар|заказ|о нас|про нас|персонал|именн)|(подар|заказ).*комикс",
                  r"купить комикс|магазин"),
    "F09_game": (r"игр.*(о пар|про пар|о нас|про нас|персонал|именн|на заказ|о семье)|викторин.*юбил|монополи.*заказ", r"скачать|онлайн бесплатно|роблокс"),
    "F10_newspaper": (r"(газет|журнал).*(юбиле|подар|дат\w* рожден|день рожден)", r"скачать|своими руками"),
    "F11_poems": (r"(стих|поэм).*(заказ|подар|персонал|именн)", r"работа|вакан|писать стихи|авито"),
    "F12_cartoon": (r"мульт.*(по фото|с ребенком|подар|заказ|именн|персонал|главн)", r"смотреть|скачать|онлайн бесплатно"),
}


def analyze():
    d = json.load((OUT / "summary.json").open(encoding="utf-8"))
    k = d["k"]; res = {}
    for cl, (inc, exc) in REL.items():
        ri, re_ = re.compile(inc), re.compile(exc)
        rows = list(csv.DictReader((OUT / f"{cl}.csv").open(encoding="utf-8"), delimiter=";"))
        rel = [r for r in rows if ri.search(r["phrase"]) and not re_.search(r["phrase"])]
        s = lambda rr: sum(int(r["exact_world"]) for r in rr)
        buy = [r for r in rel if r["buy"] == "1"]
        res[cl] = {"rel_rf": round(s(rel) * k), "buy_rf": round(s(buy) * k), "ai_rf": round(s([r for r in rel if r["ai"] == "1"]) * k),
                   "diy_rf": round(s([r for r in rel if r["diy"] == "1"]) * k),
                   "buy_share": round(s(buy) / s(rel), 3) if s(rel) else 0,
                   "top_buy": [[r["phrase"], r["exact_world"]] for r in sorted(buy, key=lambda x: -int(x["exact_world"]))[:5]]}
        print(f"{cl:15s} подарочн.={res[cl]['rel_rf']:6d} покупка={res[cl]['buy_rf']:5d} ({res[cl]['buy_share']:.0%}) "
              f"ии={res[cl]['ai_rf']:4d} diy={res[cl]['diy_rf']:5d}  {res[cl]['top_buy'][:3]}")
    json.dump(res, (OUT / "relevant.json").open("w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    import sys
    if "--analyze" not in sys.argv:
        main()
    analyze()
