"""S04b/S04c «день 0»: спрос со стороны клиента агентства (Букварикс, калибровка по Wordstat).
Запуск: python3 -I scripts/s04_bukvarix.py [--fetch]
Сырые выгрузки -> data/bukvarix/<seed>.csv; итог -> data/s04_demand.csv
"""
import csv, re, subprocess, sys, pathlib, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "bukvarix"
SEEDS = {
 "S04b": ["реклама стоматологии", "продвижение стоматологии", "маркетинг стоматологии",
          "маркетинг для клиники", "продвижение клиники", "продвижение медицинского центра",
          "директ для клиники", "реклама клиники", "пациенты для стоматологии",
          "привлечение пациентов", "маркетолог стоматологии", "smm стоматологии"],
 "S04c": ["маркетинг для оконной компании", "продвижение оконной компании", "реклама окон",
          "продвижение ремонтной компании", "реклама ремонта квартир", "лиды на ремонт",
          "заявки на ремонт квартир", "продвижение строительной компании",
          "реклама строительной компании", "клиенты на ремонт", "заявки на окна",
          "реклама ремонтной компании"],
}
# якоря Wordstat (data/wordstat/summary.csv, широкое, РФ, 30 дн.)
ANCHORS = {"реклама стоматологии": 1550, "продвижение стоматологии": 260, "маркетинг для клиники": 62,
           "реклама ремонта квартир": 593, "лиды на ремонт": 186, "продвижение ремонтной компании": 1}
NOISE = re.compile(r"пример|картин|фото|смешн|видео|баннер|текст|слоган|образец|своими|бесплатн|макет|"
                   r"листовк|визитк|презентац|курс|вакан|работа |обучен|книг|скачать|реферат|диплом|"
                   r"курсов|статья|идеи|креатив|ролик|плакат|улыбк|песн|шаблон|отзыв|вывеск|как назвать|название|"
                   r"калинингр|ульяновск|броненосн|официальн|\bлид[еаы]\b|синерги|анкет|большие перемены|"
                   r"на окн|подать заявку|реабилит|телефон|компьютер|техник|машин|часов|авто|наркол|бесплатн|"
                   r"газет|радио|тв |телевиз|мосгаз|жкх|управляющ|капремонт|капитальн|фонд")
NICHE_B = re.compile(r"стомат|клиник|медицин|медцентр|пациент|врач|зуб")
NICHE_C = re.compile(r"окон|окна|ремонт|строит|отделк|натяжн|балкон|кухн|дом")
SERVICE = re.compile(r"продвиж|маркет|реклам|директ|таргет|smm|смм|seo|сео|лид|заявк|клиент|пациент|"
                     r"привлеч|трафик|раскрут|агентств")
BUY = re.compile(r"агентств|заказать|услуг|цена|стоимост|под ключ|ведение|настройк|компания по|"
                 r"купить|лиды|заявки на|кто занимается|специалист|маркетолог|подрядчик")

def fetch(q):
    f = RAW / (re.sub(r"\W+", "_", q) + ".csv")
    if not f.exists() or "--fetch" in sys.argv:
        subprocess.run(["curl", "-sS", "-G", "http://api.bukvarix.com/v1/keywords/", "--data-urlencode", f"q={q}",
                        "--data-urlencode", "api_key=free", "--data-urlencode", "format=csv",
                        "--data-urlencode", "num=1000", "-o", str(f)], check=True)
        time.sleep(1)
    rows = list(csv.reader(f.read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))[1:]
    return {r[0]: (int(r[3]), int(r[4])) for r in rows if len(r) >= 5}

def main():
    RAW.mkdir(parents=True, exist_ok=True)
    allp, ks = {}, []
    for vid, seeds in SEEDS.items():
        for s in seeds:
            d = fetch(s)
            for p, v in d.items():
                allp.setdefault(vid, {})[p] = v
            if s in ANCHORS and s in d and ANCHORS[s] >= 50:
                ks.append((s, ANCHORS[s] / d[s][0]))
    k = sorted(x for _, x in ks)[len(ks) // 2]
    print("якоря:", [(s, round(x, 2)) for s, x in ks], "k (медиана) =", round(k, 2))
    out = []
    for vid, d in allp.items():
        niche = NICHE_B if vid == "S04b" else NICHE_C
        agg = {"шум/информ.": 0, "сервис (сторона бизнеса)": 0, "покупка услуги": 0, "прочее": 0}
        top = []
        seen = set()
        for p, (broad, exact) in d.items():
            key = tuple(sorted(p.split()))
            if not niche.search(p) or key in seen:
                continue
            seen.add(key)
            e = exact * k
            if NOISE.search(p):
                c = "шум/информ."
            elif SERVICE.search(p) and BUY.search(p):
                c = "покупка услуги"
            elif SERVICE.search(p):
                c = "сервис (сторона бизнеса)"
            else:
                c = "прочее"
            agg[c] += e
            out.append((vid, c, p, broad, exact, round(e)))
            if c != "шум/информ.":
                top.append((e, p, c))
        tot = sum(agg.values())
        print(f"\n{vid}: !точная×k всего {tot:.0f}; " + "; ".join(f"{a} {v:.0f} ({v/tot*100:.0f}%)" for a, v in agg.items()))
        for e, p, c in sorted(top, reverse=True)[:25]:
            print(f"   {e:6.0f}  {p}  [{c}]")
    with open(ROOT / "data" / "s04_demand.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["id", "class", "phrase", "bx_broad", "bx_exact", "exact_x_k"]); w.writerows(sorted(out))

if __name__ == "__main__":
    main()
