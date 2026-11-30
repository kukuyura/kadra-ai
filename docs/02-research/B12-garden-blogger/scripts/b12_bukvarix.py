"""B12 «день 0»: спрос на продукты B12a–c (Букварикс, «Весь мир», архив) с калибровкой k по якорям Wordstat
(avg_month из data/wordstat/summary.csv, тематика любая — k межтематический, урок §38–39).
Запуск: python3 -I docs/02-research/B12-garden-blogger/scripts/b12_bukvarix.py  → data/b12_bukvarix.json
"""
import csv, io, json, math, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parents[1] / "data" / "b12_bukvarix.json"
API = "http://api.bukvarix.com/v1/keywords/"
ANCHOR_PHRASES = ["меню на неделю для диабетика", "выставить счет самозанятому", "где открыть магазин", "продакт менеджер",
                  "адаптация новых сотрудников", "облако слов онлайн", "расширение 1с", "приоритизация задач"]
CLUSTERS = {
    "a_info": ["календарь посадок", "лунный календарь посадок", "календарь садовода", "календарь огородника",
               "когда сажать рассаду", "календарь посадки рассады"],
    "a_product": ["календарь садовода приложение", "приложение для садовода", "приложение для огорода", "приложение для дачи",
                  "календарь посадок по регионам", "календарь посадок для подмосковья", "календарь посадок для урала",
                  "календарь посадок для сибири", "дневник садовода", "мой сад приложение"],
    "b_info": ["болезни томатов", "болезни огурцов", "болезни комнатных растений", "болезни растений"],
    "b_product": ["болезни растений по фото", "определить болезнь растения по фото", "определить растение по фото",
                  "определитель растений по фото", "приложение для определения растений", "picturethis", "plantnet",
                  "консультация агронома", "агроном онлайн"],
    "c_info": ["планировка участка", "планировка дачного участка", "ландшафтный дизайн участка"],
    "c_product": ["планировщик участка", "план участка онлайн", "программа для ландшафтного дизайна",
                  "ландшафтный дизайн онлайн", "проект участка заказать", "ландшафтный дизайн проект цена",
                  "ландшафтный дизайн заказать"],
    "courses": ["курсы садоводства", "курс по огороду", "курсы ландшафтного дизайна"],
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
    ws = {r["phrase"]: int(r["avg_month"]) for r in csv.DictReader(open(ROOT / "data/wordstat/summary.csv", encoding="utf-8"))
          if r["phrase"] in ANCHOR_PHRASES and r["avg_month"]}
    anchors = {}
    for p, v in ws.items():
        b = fetch(p); time.sleep(1)
        if b and b[0]:
            anchors[p] = {"ws_avg": v, "bx": b[0], "k": round(v / b[0], 3)}
    k = math.exp(sum(math.log(a["k"]) for a in anchors.values()) / len(anchors))
    res = {"k": round(k, 3), "anchors": anchors, "clusters": {}}
    for cl, qs in CLUSTERS.items():
        rows = {}
        for q in qs:
            b = fetch(q); time.sleep(1)
            rows[q] = None if b is None else {"broad_bx": b[0], "exact_bx": b[1], "broad_ws_est": round(b[0] * k)}
        res["clusters"][cl] = rows
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
