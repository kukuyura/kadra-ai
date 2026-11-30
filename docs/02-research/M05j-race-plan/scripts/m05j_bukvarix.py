"""M05j «день 0»: спрос на ИИ-план подготовки к забегу (Букварикс, «Весь мир», архив) с калибровкой k
по якорям Wordstat (avg_month/total_30d из data/wordstat/summary.csv; беговые + межтематические, урок §38–39).
Запуск: python3 -I docs/02-research/M05j-race-plan/scripts/m05j_bukvarix.py → data/m05j_bukvarix.json
"""
import csv, io, json, math, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parents[1] / "data" / "m05j_bukvarix.json"
API = "http://api.bukvarix.com/v1/keywords/"
ANCHOR_PHRASES = ["онлайн забег", "регистрация на забег", "программа подготовки к гто", "как пробежать 3 км за 12 минут",
                  "меню на неделю для диабетика", "продакт менеджер", "аренда теннисного корта", "любительская лига"]
CLUSTERS = {
    "info_plan": ["план подготовки к марафону", "подготовка к марафону", "план тренировок к полумарафону",
                  "подготовка к полумарафону", "как подготовиться к забегу 10 км", "подготовка к 10 км",
                  "план тренировок бег", "программа тренировок бег", "план беговых тренировок",
                  "бег для начинающих", "бег для начинающих программа", "как начать бегать", "подготовка к марафону с нуля"],
    "service": ["беговой тренер онлайн", "тренер по бегу онлайн", "тренер по бегу", "тренер по бегу цена",
                "онлайн тренер по бегу цена", "индивидуальный план тренировок бег", "план подготовки к марафону купить",
                "персональный план тренировок бег", "беговой клуб", "школа бега", "тренировки по бегу",
                "составить план тренировок бег"],
    "app": ["приложение для бега", "приложение для бега план", "приложение для бега с планом тренировок",
            "беговое приложение", "приложение для бега на русском", "runna", "garmin coach", "strava",
            "nike run club", "план тренировок garmin", "приложение для бега для начинающих"],
    "races": ["московский марафон", "белые ночи марафон", "казанский марафон", "полумарафон", "марафон", "забег 10 км"],
}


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
    for i, r in enumerate(csv.reader(io.StringIO(raw), delimiter=";")):
        if i and len(r) >= 5 and r[0].strip() == q:
            return int(r[3]), int(r[4])
    return (0, 0)


def main():
    ws = {}
    for r in csv.DictReader(open(ROOT / "data/wordstat/summary.csv", encoding="utf-8")):
        if r["phrase"] in ANCHOR_PHRASES:
            v = r["avg_month"] or r["total_30d"]
            if v and int(v) > 0:
                ws[r["phrase"]] = int(v)
    anchors = {}
    for p, v in ws.items():
        b = fetch(p); time.sleep(1)
        if b and b[0]:
            anchors[p] = {"ws": v, "bx": b[0], "k": round(v / b[0], 3)}
    k = math.exp(sum(math.log(a["k"]) for a in anchors.values()) / len(anchors))
    res = {"k": round(k, 3), "anchors": anchors, "clusters": {}}
    for cl, qs in CLUSTERS.items():
        rows = {}
        for q in qs:
            b = fetch(q); time.sleep(1)
            rows[q] = None if b is None else {"broad_bx": b[0], "exact_bx": b[1], "broad_ws_est": round(b[0] * k),
                                               "exact_ws_est": round(b[1] * k)}
        res["clusters"][cl] = rows
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
