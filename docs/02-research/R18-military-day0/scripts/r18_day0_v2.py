"""R18 «день 0» v2 (2026-11-17): покупательский спрос на ПРОДУКТ + CAC.

1) Коммерческий спрос из Wordstat R18x (data/wordstat/raw/R18x.json) с очисткой B2C-подфраз.
2) Букварикс (архив, «Весь мир») по непокрытым продуктовым фразам (ПО/сервис, курсы, ИИ, шаблоны,
   бронирование-услуги) с калибровкой k по якорям Wordstat R18/R18x.
3) CAC на 50 000 ₽ по CPC Директа (data/direct/forecast.csv, «аутсорсинг воинского учета»).
Запуск: python3 -I docs/02-research/R18-military-day0/scripts/r18_day0_v2.py [--no-net]
"""
import csv, io, json, math, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parents[1] / "data" / "r18_day0_v2.json"
API = "http://api.bukvarix.com/v1/keywords/"

# --- 1. Wordstat R18x: коммерческие головы (широкая), минус B2C/нерелевантные подфразы
COMM = {
    "аутсорсинг воинского учета": [],
    "услуги по воинскому учету": ["услуги по постановке на воинский учет"],  # граждане
    "ведение воинского учета стоимость": ["стоимость услуг по ведению воинского учета"],  # дубль с «услуги»
    "воинский учет под ключ": [],
    "аудит воинского учета": [],
    "заказать воинский учет": ["как заказать выписку из реестра воинского учета", "как заказать справку о воинском учете",
                               "единый реестр воинского учета заказать выписку", "заказать стенд по воинскому учету"],
}
INFO_HEADS = ["воинский учет в организации", "ведение воинского учета", "документы по воинскому учету в организации",
              "штраф за воинский учет", "проверка воинского учета в организациях", "штраф организации за воинский учет",
              "бронирование граждан пребывающих в запасе"]

ANCHORS = {"воинский учет в организации": 26651, "ведение воинского учета": 18465,
           "проверка воинского учета в организациях": 1329, "штраф организации за воинский учет": 949,
           "аутсорсинг воинского учета": 281, "услуги по воинскому учету": 264}
PRODUCT = {
    "software": ["программа для воинского учета", "программа воинского учета", "воинский учет онлайн", "воинский учет в 1с"],
    "course": ["курсы по воинскому учету", "обучение воинскому учету", "повышение квалификации воинский учет"],
    "templates": ["документы по воинскому учету купить", "образцы документов по воинскому учету", "шаблоны документов воинский учет"],
    "ai": ["воинский учет нейросеть", "воинский учет консультация"],
    "booking_service": ["бронирование граждан пребывающих в запасе услуги", "бронирование сотрудников от мобилизации"],
}


def ws_heads():
    d = json.load(open(ROOT / "data/wordstat/raw/R18x.json", encoding="utf-8"))["phrases"]
    s = json.load(open(ROOT / "data/wordstat/raw/R18.json", encoding="utf-8"))["phrases"]
    get = lambda src, p: src.get(p, {}).get("top", {})
    comm = {}
    for h, minus in COMM.items():
        t = get(d, h)
        sub = {r["phrase"]: r["count"] for r in t.get("results", [])}
        comm[h] = t.get("total_count", 0) - sum(sub.get(m, 0) for m in minus)
    info = {h: (get(d, h) or get(s, h)).get("total_count", 0) for h in INFO_HEADS}
    return comm, info


def fetch(q):
    url = API + "?" + urllib.parse.urlencode({"q": q, "api_key": "free", "format": "csv", "num": 1000})
    for a in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"}), timeout=60) as r:
                raw = r.read().decode("utf-8-sig", errors="replace")
            break
        except Exception:  # noqa: BLE001
            time.sleep(5 * (a + 1))
    else:
        return None
    rows = []
    for i, r in enumerate(csv.reader(io.StringIO(raw), delimiter=";")):
        if i and len(r) >= 5:
            try:
                rows.append((r[0].strip(), int(r[3])))
            except ValueError:
                pass
    return rows


def head_broad(q):
    rows = fetch(q)
    if rows is None:
        return None
    return next((b for p, b in rows if p == q), 0)


def direct():
    for r in csv.DictReader(open(ROOT / "data/direct/forecast.csv", encoding="utf-8")):
        if r["id"] == "R18" and r["phrase"] == "аутсорсинг воинского учета":
            return {k: float(r[k]) for k in ("clicks_100", "clicks_62", "cpc_100", "cpc_62", "requests")}


def cac(cpc, cr1, cr2, budget=50000):
    clicks = budget / cpc
    sales = clicks * cr1 * cr2
    return round(clicks), round(sales, 2), round(budget / sales) if sales else None


def main():
    comm, info = ws_heads()
    res = {"wordstat_commercial": comm, "commercial_total": sum(comm.values()),
           "wordstat_info": info, "info_total": sum(info.values())}
    res["commercial_share"] = round(res["commercial_total"] / (res["commercial_total"] + res["info_total"]), 4)
    dr = direct()
    ctr = dr["clicks_100"] / dr["requests"]
    res["direct"] = dr
    res["commercial_clicks_100_est"] = round(res["commercial_total"] * ctr)  # [оценка]: CTR как у «аутсорсинг»
    res["cac"] = {f"{c1:.0%}/{c2:.0%}@{int(cpc)}": cac(cpc, c1, c2)
                  for cpc in (dr["cpc_62"], dr["cpc_100"]) for c1 in (0.03, 0.05, 0.08) for c2 in (0.15, 0.3)}
    if "--no-net" not in sys.argv:
        ratios = {}
        for a, ws in ANCHORS.items():
            b = head_broad(a)
            if b:
                ratios[a] = {"ws": ws, "bx": b, "k": round(ws / b, 3)}
            time.sleep(1)
        k = math.exp(sum(math.log(v["k"]) for v in ratios.values()) / len(ratios)) if ratios else None
        prod = {}
        for cl, qs in PRODUCT.items():
            prod[cl] = {}
            for q in qs:
                b = head_broad(q)
                prod[cl][q] = None if b is None else (b, round(b * k) if k else None)
                time.sleep(1)
        res["bukvarix"] = {"k": round(k, 3) if k else None, "anchors": ratios, "product": prod}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
