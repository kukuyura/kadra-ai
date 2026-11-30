"""P23: прикидка теста Директа на 50 000 ₽ и SOM от SEO-трафика (C2, C3, C9).

Запуск из корня репозитория:
    python3 -I docs/02-research/P23-ai-presentations/scripts/som_test.py

Все входы — из 01-market.md / 02-competitors.md (источники там). Это рыночная
прикидка исследователя, а не финмодель (её делает financier через tools/unit_economics.py).
"""

BUDGET = 50_000
# CPC из data/direct/forecast.csv (P23, «нейросеть для презентаций»): 100 % / 85 % / 62 % объёма
CPC = {"100%": 27.1, "85%": 20.7, "62%": 17.6}
# Конверсия клик -> оплата. 1 % — бенчмарк SlidePoint (≈4 000 премиум-покупателей / 410 633 пользователей,
# главная slidepoint.online, 2026-11-09; это доля от зарегистрированных, от кликов будет ниже) [оценка]
CR = {"pess": 0.005, "base": 0.01, "opt": 0.03}
# Чек первой оплаты / LTV 90 дней, ₽ (цены конкурентов, 02-competitors.md) [оценка]
CHECKS = {
    "B2C разовый (99–149 ₽)": 149,
    "B2C подписка 399 ₽, 1,5 мес. жизни": 600,
    "B2C подписка 690 ₽, 1,5 мес.": 1_035,
    "Учитель, годовая 2 490 ₽": 2_490,
    "B2B 1 490 ₽/мес, 3 мес.": 4_470,
}

# SEO по C9: 500 стр. блога × 7 поисковых визитов/стр./мес в 1-й месяц (бенчмарк Резюмейк),
# рост к 12-му мес. ×2 [оценка]; потолок — 10–20 % спроса кластера.
PAGES, V_PER_PAGE, GROWTH_12M = 500, 7, 2.0
CLUSTER = 150_000  # AI-ядро запросов/мес, нижняя граница [оценка] (01-market.md §1.3)


def main() -> None:
    print("== Тест Директа 50 000 ₽ (CPC × CR → оплаты, CAC)")
    for vol, cpc in CPC.items():
        clicks = BUDGET / cpc
        line = [f"объём {vol}: CPC {cpc} ₽, кликов {clicks:,.0f}"]
        for sc, cr in CR.items():
            pays = clicks * cr
            line.append(f"{sc}: оплат {pays:,.0f}, CAC {BUDGET / pays:,.0f} ₽")
        print("  " + " | ".join(line))

    print("\n== C3: чек/LTV90 vs CAC (CPC 85 % = 20,7 ₽)")
    for name, chk in CHECKS.items():
        res = []
        for sc, cr in CR.items():
            cac = CPC["85%"] / cr
            ok = "OK" if (chk > cac and chk > 1000) else "нет"
            res.append(f"{sc} CAC {cac:,.0f} → {ok}")
        print(f"  {name:38s} чек {chk:>6,} ₽ | " + " | ".join(res))

    m1 = PAGES * V_PER_PAGE
    m12 = m1 * GROWTH_12M
    avg = (m1 + m12) / 2
    cap10, cap20 = CLUSTER * 0.10, CLUSTER * 0.20
    print(f"\n== SEO (C9): мес.1 = {m1:,} визитов, мес.12 ≈ {m12:,.0f}, среднее ≈ {avg:,.0f}/мес;"
          f" потолок 10–20 % кластера = {cap10:,.0f}–{cap20:,.0f} (не ограничивает)")
    yearly = avg * 12
    for sc, cr in CR.items():
        pays = yearly * cr
        print(f"  {sc}: оплат/год {pays:,.0f}; выручка при ARPU 400 ₽ = {pays * 400:,.0f} ₽,"
              f" при 1 490 ₽ = {pays * 1490:,.0f} ₽")
    # РСЯ как альтернатива: медиана RPM 110 ₽ / 1000 визитов (lessons §20)
    print(f"  РСЯ на том же трафике: {yearly / 1000 * 110:,.0f} ₽/год")


if __name__ == "__main__":
    main()
