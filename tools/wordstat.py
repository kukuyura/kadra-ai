#!/usr/bin/env python3
"""Клиент Yandex Wordstat API (Yandex Cloud Search API v2, WordstatService).

Переменные окружения:
    YANDEX_SEARCH_API_KEY   — API-ключ сервисного аккаунта (scope yc.search-api.execute,
                              роль search-api.webSearch.user на каталог)
    YANDEX_FOLDER_ID        — ID каталога Yandex Cloud

Использование:
    python3 tools/wordstat.py check                              # проверить доступ
    python3 tools/wordstat.py top "аренда ps5"                   # топ фраз за 30 дней (Россия)
    python3 tools/wordstat.py dynamics "аренда ps5" --months 24  # помесячная динамика
    python3 tools/wordstat.py seeds docs/01-backlog/wordstat-seeds.yaml [--ids S08,S04]
        → data/wordstat/raw/<ID>.json (кеш, дозапуск продолжает с места остановки)
          + сводка data/wordstat/summary.csv
    Квота API — 100 запросов/час; темп задаётся WORDSTAT_RPH (по умолчанию 95).
"""
import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

BASE = "https://searchapi.api.cloud.yandex.net/v2/wordstat"
RUSSIA = "225"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/wordstat"


class WordstatError(Exception):
    pass


RPH = float(os.environ.get("WORDSTAT_RPH", "95"))  # квота API: 100 запросов/час
_last_call = [0.0]


def call(method, body, retries=5, quota_wait_min=70):
    key = os.environ.get("YANDEX_SEARCH_API_KEY")
    folder = os.environ.get("YANDEX_FOLDER_ID")
    if not key or not folder:
        sys.exit("Нет YANDEX_SEARCH_API_KEY / YANDEX_FOLDER_ID в окружении.")
    body = {**body, "folderId": folder}
    data = json.dumps(body).encode()
    headers = {"Authorization": f"Api-Key {key}", "Content-Type": "application/json"}
    attempt = quota_waits = outage_waits = 0
    while True:
        gap = 3600 / RPH - (time.time() - _last_call[0])
        if gap > 0:
            time.sleep(gap)
        _last_call[0] = time.time()
        req = urllib.request.Request(f"{BASE}/{method}", data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="ignore")[:500]
            if e.code == 429 and "quota" in msg and quota_waits < quota_wait_min:
                quota_waits += 1  # часовая квота исчерпана — ждём, пока окно сдвинется
                print(f"  квота исчерпана, ожидание 60 с ({quota_waits}/{quota_wait_min})", flush=True)
                time.sleep(60)
                continue
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                attempt += 1
                time.sleep(2 ** attempt)
                continue
            if e.code in (500, 502, 503, 504) and outage_waits < OUTAGE_WAITS:
                # Длительная авария на стороне Яндекса (13.10.2026 — HTTP 500 «Internal» часами):
                # ждём по 10 минут, чтобы сбор продолжился сам, когда сервис вернётся.
                outage_waits += 1
                print(f"  сервис недоступен (HTTP {e.code}), ожидание 10 мин "
                      f"({outage_waits}/{OUTAGE_WAITS})", flush=True)
                time.sleep(600)
                attempt = 0
                continue
            raise WordstatError(f"HTTP {e.code} на {method}: {msg}")


def top(phrase, num=50, regions=(RUSSIA,)):
    r = call("topRequests", {"phrase": phrase, "numPhrases": num,
                             "regions": list(regions), "devices": ["DEVICE_ALL"]})
    conv = lambda xs: [{"phrase": x["phrase"], "count": int(x.get("count", 0))} for x in xs or []]
    return {"phrase": phrase, "total_count": int(r.get("totalCount", 0)),
            "results": conv(r.get("results")), "associations": conv(r.get("associations"))}


def dynamics(phrase, months=24, regions=(RUSSIA,)):
    today = dt.date.today().replace(day=1)
    y, m = today.year, today.month - months
    while m <= 0:
        y, m = y - 1, m + 12
    r = call("dynamics", {"phrase": phrase, "period": "PERIOD_MONTHLY",
                          "fromDate": f"{y:04d}-{m:02d}-01T00:00:00Z",
                          "regions": list(regions), "devices": ["DEVICE_ALL"]})
    return [{"date": x["date"][:10], "count": int(x.get("count", 0)), "share": float(x.get("share", 0))}
            for x in r.get("results", [])]


def seasonality(dyn):
    """Пик/минимум по месяцам и коэффициент сезонности (макс/среднее) за последние 12 мес."""
    last = dyn[-13:-1] if len(dyn) > 12 else dyn  # последний месяц обычно неполный
    if not last:
        return {}
    avg = sum(x["count"] for x in last) / len(last)
    mx = max(last, key=lambda x: x["count"])
    mn = min(last, key=lambda x: x["count"])
    yoy = None
    if len(dyn) >= 25:
        prev = sum(x["count"] for x in dyn[-25:-13])
        cur = sum(x["count"] for x in dyn[-13:-1])
        yoy = round(cur / prev - 1, 3) if prev else None
    return {"avg_month": round(avg), "peak": mx["date"][:7], "low": mn["date"][:7],
            "peak_to_avg": round(mx["count"] / avg, 2) if avg else None, "yoy": yoy}


RAW = OUT / "raw"
FRESH_DAYS = 25


def _fresh(entry):
    return entry and (dt.date.today() - dt.date.fromisoformat(entry["fetched"])).days <= FRESH_DAYS


def _commit_progress(note):
    """В GitHub Actions — промежуточный коммит, чтобы собранное не терялось."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    sync_push(note)


def sync_push(note):
    """Пуш собранного без конфликтов с параллельными запусками.

    Свои файлы raw/<ID>.json (изменённые относительно стартового коммита GITHUB_SHA)
    переносятся поверх свежей ветки, summary.csv пересобирается — rebase не нужен.
    """
    import subprocess
    run = lambda *c: subprocess.run(c, cwd=ROOT, capture_output=True, text=True)
    branch = os.environ.get("GITHUB_REF_NAME", "")
    base = os.environ.get("GITHUB_SHA", "HEAD")
    run("git", "rebase", "--abort")
    for _ in range(5):
        changed = run("git", "diff", "--name-only", base, "--", "data/wordstat/raw").stdout.split()
        changed += run("git", "ls-files", "--others", "--exclude-standard", "data/wordstat/raw").stdout.split()
        mine = {f: (ROOT / f).read_bytes() for f in set(changed) if (ROOT / f).exists()}
        if not mine:
            return
        if run("git", "fetch", "origin", branch).returncode != 0:
            time.sleep(5); continue
        run("git", "reset", "--hard", "FETCH_HEAD")
        for f, b in mine.items():
            (ROOT / f).write_bytes(b)
        write_summary()
        run("git", "add", "data/wordstat")
        if run("git", "diff", "--cached", "--quiet").returncode == 0:
            return
        run("git", "commit", "-m", f"data: Wordstat — {note}")
        if run("git", "push", "origin", f"HEAD:{branch}").returncode == 0:
            # следующий цикл сравнивает с уже запушенным
            os.environ["GITHUB_SHA"] = base = run("git", "rev-parse", "HEAD").stdout.strip()
            return
        time.sleep(5)


def _load_raw(iid):
    f = RAW / f"{iid}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"id": iid, "phrases": {}}


def _save_raw(iid, data):
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"{iid}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def write_summary():
    rows = []
    for f in sorted(RAW.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        for ph, e in data["phrases"].items():
            if "top" in e:
                rows.append({"id": data["id"], "phrase": ph, "total_30d": e["top"]["total_count"],
                             **(e.get("seasonality") or {})})
    fields = ["id", "phrase", "total_30d", "avg_month", "peak", "low", "peak_to_avg", "yoy"]
    with (OUT / "summary.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def run_seeds(path, ids=None, num=50, months=25, commit_every=25):
    """Этап 1: GetTop по всем фразам. Этап 2: динамика по самой частотной фразе каждой идеи.
    Результаты кешируются в data/wordstat/raw/<ID>.json; свежие (≤ 25 дней) не перезапрашиваются."""
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    ideas = [i for i in cfg["ideas"] if not ids or i["id"] in ids]
    OUT.mkdir(parents=True, exist_ok=True)
    calls = 0

    def tick(note):
        nonlocal calls
        calls += 1
        if calls % commit_every == 0:
            write_summary()
            _commit_progress(note)

    for idea in ideas:  # этап 1
        data = _load_raw(idea["id"])
        for ph in idea["phrases"]:
            e = data["phrases"].get(ph)
            if e and _fresh(e) and "top" in e:
                continue
            try:
                t = top(ph, num)
            except WordstatError as err:  # ошибка одной фразы не останавливает сбор
                print(f"{idea['id']:6} ОШИБКА  {ph}: {err}", flush=True)
                continue
            data["phrases"][ph] = {"fetched": dt.date.today().isoformat(), "top": t}
            _save_raw(idea["id"], data)
            print(f"{idea['id']:6} {t['total_count']:>9}  {ph}", flush=True)
            tick(f"частотности, {idea['id']}")
    for idea in ideas:  # этап 2
        data = _load_raw(idea["id"])
        have = {ph: e for ph, e in data["phrases"].items() if "top" in e and ph in idea["phrases"]}
        if not have:
            continue
        main_ph = max(have, key=lambda ph: have[ph]["top"]["total_count"])
        e = have[main_ph]
        if "dynamics" in e and _fresh(e):
            continue
        try:
            d = dynamics(main_ph, months)
        except WordstatError as err:
            print(f"{idea['id']:6} ОШИБКА динамики {main_ph}: {err}", flush=True)
            continue
        e["dynamics"], e["seasonality"] = d, seasonality(d)
        _save_raw(idea["id"], data)
        print(f"{idea['id']:6} динамика: {main_ph} → {e['seasonality']}", flush=True)
        tick(f"сезонность, {idea['id']}")
    n = write_summary()
    print(f"\nСводка: {OUT / 'summary.csv'} ({n} фраз)")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    p = sub.add_parser("top"); p.add_argument("phrase"); p.add_argument("--num", type=int, default=30)
    p = sub.add_parser("dynamics"); p.add_argument("phrase"); p.add_argument("--months", type=int, default=24)
    p = sub.add_parser("sync"); p.add_argument("note")
    p = sub.add_parser("seeds"); p.add_argument("path"); p.add_argument("--ids", default="")
    p.add_argument("--num", type=int, default=50); p.add_argument("--months", type=int, default=25)
    a = ap.parse_args()
    if a.cmd == "check":
        # check должен падать с ненулевым кодом, если доступа нет
        try:
            t = top("купить телефон", 3)
        except WordstatError as e:
            # Авария сервиса — не падаем красным, сбор просто откладывается до следующего запуска
            print(f"Wordstat недоступен: {e}")
            sys.exit(75)
        print(f"OK: «купить телефон» — {t['total_count']:,} запросов за 30 дней".replace(",", " "))
    elif a.cmd == "top":
        print(json.dumps(top(a.phrase, a.num), ensure_ascii=False, indent=1))
    elif a.cmd == "dynamics":
        d = dynamics(a.phrase, a.months)
        print(json.dumps({"dynamics": d, "seasonality": seasonality(d)}, ensure_ascii=False, indent=1))
    elif a.cmd == "sync":
        sync_push(a.note)
    elif a.cmd == "seeds":
        run_seeds(a.path, {x for x in a.ids.split(",") if x} or None, a.num, a.months)


if __name__ == "__main__":
    main()
