"""X03a: частотности Букварикс (бесплатный API) по кластерам «корпоративная почта / импортозамещение офиса» + калибровка по якорям Wordstat РФ
+ интент подфраз (топ-50). Запуск из корня: python3 -I docs/02-research/X03a-vk-tech-partner/scripts/x03a_bukvarix.py [--offline]
Выход: data/bukvarix_raw/*.csv (кэш), data/x03a_bukvarix_summary.csv, data/x03a_calibration.json, stdout → data/x03a_bukvarix_output.txt
Регион Букварикса «Весь мир», база архивная → k = Wordstat / Букварикс (lessons §39).
"""
import csv, io, json, math, sys, time, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
RAW = DATA / "bukvarix_raw"
RAW.mkdir(parents=True, exist_ok=True)

# Якоря: широкая частотность Wordstat РФ, data/wordstat/summary.csv (набор X03y, 11.2026)
ANCHORS = {"яндекс облако": 59160, "vk cloud": 12477, "облако для 1с": 532, "переезд в облако": 36,
           "корпоративная почта для бизнеса": 131, "виртуальная атс для бизнеса": 301}

SEEDS = {
    "K1 Корпоративная почта (покупка)": ["корпоративная почта", "корпоративная почта для бизнеса", "корпоративная почта для компании",
        "создать корпоративную почту", "корпоративная почта цена", "почта для домена", "почта на своем домене",
        "корпоративная почта российская", "лучшая корпоративная почта"],
    "K2 Импортозамещение офиса (M365/Google/Outlook)": ["замена microsoft 365", "аналог microsoft 365", "замена microsoft office",
        "аналог outlook", "замена outlook", "переход с outlook", "аналог google workspace", "аналог exchange",
        "замена exchange", "импортозамещение офисного по", "российский офисный пакет", "отечественное офисное по",
        "импортозамещение microsoft", "российский аналог microsoft office"],
    "K3 Видеосвязь и мессенджер для бизнеса": ["замена zoom", "аналог zoom", "российский аналог zoom", "видеоконференции для бизнеса",
        "корпоративный мессенджер", "российский корпоративный мессенджер", "аналог slack", "аналог microsoft teams"],
    "K4 Офисный пакет / ПО (бренды-альтернативы)": ["мойофис", "р7 офис", "р7 офис купить", "мойофис купить", "мойофис цена",
        "яндекс 360 для бизнеса", "vk workspace", "vk teams", "контур толк", "мойофис или р7"],
    "K5 Цифровое рабочее место / коллаборация": ["облачный офис для компании", "цифровое рабочее место", "сервисы для совместной работы",
        "облачное хранилище для бизнеса", "корпоративный диск", "корпоративный портал", "российские облачные сервисы для бизнеса"],
}


COMMERCIAL = ("купить", "цена", "стоимост", "тариф", "сколько стоит", "заказать", "аренд", "услуг", "подключ", "выбрать",
              "сравнен", "рейтинг", "лучш", "топ", "для бизнеса", "для компании", "для организации", "под ключ", "аналог", "или ",
              " vs ", "отзыв", "какой", "провайдер", "дешев", "недорог", "москв", "россии", "миграц", "переезд", "перенос", "хостинг", "замен", "переход", "импортозамещ", "российск", "отечествен", "создать", "для домена", "на своем домене")
NAVIGATIONAL = ("вход", "войти", "личный кабинет", "консоль", "console", "скачать", "логин", "регистрац", "поддержк", "телефон",
                "статус", "status", "api", "панель", "my.", "промокод", "mail.ru", "почта ру", "outlook com", "web", "приложение")
INFO = ("что такое", "что это", "как ", "инструкц", "курс", "обучен", "вакан", "работа в", "реферат", "это ", "пример",
        "своими руками", "бесплатно", "сертификац", "акции", "документац", "terraform", "python", "ошибк", "настройк")


def fetch(q):
    f = RAW / (q.replace(" ", "_").replace("/", "_") + ".csv")
    if f.exists():
        return f.read_text(encoding="utf-8-sig")
    if "--offline" in sys.argv:
        return ""
    url = "http://api.bukvarix.com/v1/keywords/?" + urllib.parse.urlencode(
        {"q": q, "api_key": "free", "format": "csv", "num": 1000})
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                txt = r.read().decode("utf-8-sig")
            f.write_text(txt, encoding="utf-8")
            time.sleep(1.5)
            return txt
        except Exception as e:  # noqa
            print("retry", q, e, file=sys.stderr)
            time.sleep(5)
    return ""


def parse(txt):
    rows = []
    for r in csv.reader(io.StringIO(txt), delimiter=";"):
        if len(r) < 5 or not r[3].isdigit():
            continue
        rows.append((r[0], int(r[3]), int(r[4])))
    return rows


def own_freq(q, rows):
    for p, w, e in rows:
        if p == q:
            return w, e
    return (rows[0][1], rows[0][2]) if rows else (0, 0)


def intent(p):
    if any(m in p for m in NAVIGATIONAL):
        return "nav"
    if any(m in p for m in INFO):
        return "info"
    if any(m in p for m in COMMERCIAL):
        return "commercial"
    return "mixed"


def main():
    ks = []
    for q, ws in ANCHORS.items():
        b, _ = own_freq(q, parse(fetch(q)))
        if b:
            ks.append((q, ws, b, ws / b))
    k = math.exp(sum(math.log(x[3]) for x in ks) / len(ks)) if ks else 1.0
    print("Калибровка (Wordstat РФ / Букварикс «мир»):")
    for q, ws, b, kk in ks:
        print(f"  {q:<34} WS {ws:>6} / BX {b:>7} = {kk:.2f}")
    print(f"  геом. среднее k = {k:.2f}; min {min(x[3] for x in ks):.2f}, max {max(x[3] for x in ks):.2f}\n")
    out = []
    for cl, phrases in SEEDS.items():
        for q in phrases:
            rows = parse(fetch(q))
            b, e = own_freq(q, rows)
            sub = rows[1:50]
            tot = sum(w for _, w, _ in sub) or 1
            share = {t: round(sum(w for p, w, _ in sub if intent(p) == t) / tot, 3) for t in ("commercial", "info", "nav", "mixed")}
            out.append({"cluster": cl, "phrase": q, "bx_broad": b, "bx_exact": e, "ws_est": round(b * k),
                        "ws_exact_est": round(e * k), "n_sub": len(rows), "top50_commercial": share["commercial"],
                        "top50_info": share["info"], "top50_nav": share["nav"], "top50_mixed": share["mixed"]})
    with open(DATA / "x03a_bukvarix_summary.csv", "w", newline="", encoding="utf-8") as fo:
        w = csv.DictWriter(fo, fieldnames=list(out[0].keys()))
        w.writeheader(); w.writerows(out)
    cur = None
    for r in out:
        if r["cluster"] != cur:
            cur = r["cluster"]; print(f"\n## {cur}")
        print(f"  {r['phrase']:<36} BX {r['bx_broad']:>7} !{r['bx_exact']:>6} → WS≈{r['ws_est']:>7} (!{r['ws_exact_est']:>6})"
              f" | топ-50: ком {r['top50_commercial']:.0%} инфо {r['top50_info']:.0%} нав {r['top50_nav']:.0%}")
    json.dump({"k": k, "anchors": ks}, open(DATA / "x03a_calibration.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
