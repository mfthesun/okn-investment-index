"""Запуск расчётов НИР 3 и выгрузка таблиц для отчёта и презентации.

Формирует файлы в results/:
- nir3_scenarios_matrix.csv        (4 пилота x 8 сценариев приспособления)
- nir3_criteria_threshold.csv      (эксперимент по 0–6 критериям и порогу льготы)
- nir3_walkability_comparison.csv  (сравнение ручных оценок НИР 2 и расчёта OSM)
- nir3_procurement_calibration.csv (открытая выборка проектов СПб 2023–2026)
- nir3_human_cards.json            (понятные карточки объектов по 100-балльной шкале)
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src import nir3  # noqa: E402

RESULTS = ROOT / "results"


def write_csv(name: str, header: list[str], rows: list[list]) -> None:
    """Сохраняет таблицу в CSV с разделителем «;» для удобного открытия в Excel."""
    RESULTS.mkdir(exist_ok=True)
    with open(RESULTS / name, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(header)
        w.writerows(rows)


def main() -> None:
    rules = nir3.load_json("nir3_rules.json")
    scenarios = nir3.load_json("adaptation_scenarios.json")["scenarios"]
    pilots = nir3.load_json("pilot_objects.json")["objects"]
    contracts = nir3.load_json("procurement_contracts.json")
    walk = nir3.load_walkability()

    # 1. Матрица 4 пилота x 8 сценариев
    sc_rows = []
    human_cards = []
    for obj in pilots:
        per_obj = []
        for sc in scenarios:
            res = nir3.evaluate_object_for_scenario(
                obj,
                sc,
                rules=rules,
                walkability=walk,
                use_osm_walkability=True,
                use_preferential_loan=True,
            )
            per_obj.append(res)
            cf = res["cashflow"]
            sc_rows.append(
                [
                    obj["kgiop_id"],
                    obj["name"],
                    sc["id"],
                    sc["name"],
                    res["score_100"],
                    cf["restoration_capex_mln"],
                    cf["total_investment_mln"],
                    cf["loan_rate_pct"],
                    cf["npv_mln"],
                    cf["min_dscr"] if cf["min_dscr"] is not None else "",
                    res["land_use_match"],
                    res["walk_minutes_used"],
                    "; ".join(res["plain_notes"]),
                ]
            )
        human_cards.append(nir3.build_human_card(obj, per_obj))

    write_csv(
        "nir3_scenarios_matrix.csv",
        [
            "ID КГИОП",
            "Объект",
            "Код сценария",
            "Сценарий приспособления",
            "Оценка 0–100",
            "Реставрация, млн руб.",
            "Все вложения, млн руб.",
            "Ставка кредита, %",
            "NPV, млн руб.",
            "Мин. покрытие долга",
            "Совпадение ВРИ",
            "Пешком до узла, мин",
            "Замечания простым языком",
        ],
        sc_rows,
    )

    # 2. Эксперимент по порогу критериев 0–6 (на примере Особняка Мессонье 1574 и отеля 6%)
    hotel_sc = next(s for s in scenarios if s["id"] == "boutique_hotel")
    sample_obj = next(o for o in pilots if o["kgiop_id"] == "1574")
    thr_rows = nir3.criteria_threshold_experiment(sample_obj, hotel_sc, rules=rules)
    write_csv(
        "nir3_criteria_threshold.csv",
        [
            "Случай",
            "Критериев 1–6",
            "Есть 7–9",
            "В перечне МВРГ",
            "Льгота доступна",
            "Ставка с программой, %",
            "Реставрация, млн руб.",
            "NPV с программой, млн руб.",
            "NPV по рынку, млн руб.",
            "Выигрыш от льготы, млн руб.",
        ],
        [
            [
                r["case"],
                r["criteria_confirmed"],
                "да" if r["has_critical"] else "нет",
                "да" if r["in_interagency_list"] else "нет",
                "да" if r["eligible"] else "нет",
                r["rate_with_program_pct"],
                r["restoration_capex_mln"],
                r["npv_with_program_mln"],
                r["npv_market_mln"],
                r["npv_gain_from_subsidy_mln"],
            ]
            for r in thr_rows
        ],
    )

    # 3. Сверка пешей доступности (ручные оценки НИР 2 vs граф OSM)
    w_rows = []
    for obj in pilots:
        oid = obj["kgiop_id"]
        manual_min = obj["indicators"]["4.2"]
        rec = walk.get("objects", {}).get(oid, {})
        rapid = rec.get("nearest_rapid_transit") or {}
        surf = rec.get("nearest_surface_stop") or {}
        w_rows.append(
            [
                oid,
                obj["name"],
                manual_min,
                rapid.get("name", "не найден"),
                rapid.get("minutes", ""),
                rapid.get("route_m", ""),
                surf.get("name", "не найдена"),
                surf.get("minutes", ""),
            ]
        )
    write_csv(
        "nir3_walkability_comparison.csv",
        [
            "ID КГИОП",
            "Объект",
            "НИР 2 вручную, мин",
            "Ближайшее метро/ж/д (OSM)",
            "OSM путь, мин",
            "OSM путь, м",
            "Наземная остановка",
            "Наземная, мин",
        ],
        w_rows,
    )

    # 4. Калибровка стоимости по открытым проектам СПб 2023–2026
    write_csv(
        "nir3_procurement_calibration.csv",
        [
            "Объект",
            "Год",
            "Механизм",
            "Площадь, м²",
            "Бюджет (середина), млн руб.",
            "Удельная цена номинал, тыс./м²",
            "В ценах конца 2026, тыс./м²",
            "Статус",
            "Источник",
        ],
        [
            [
                c["name"],
                c["year"],
                c["mechanism"],
                c["area_sqm"],
                c["cost_mln_rub_mid"],
                c["unit_cost_nominal_thousand_rub"],
                c["unit_cost_2026_thousand_rub"],
                c["status"],
                c["source"],
            ]
            for c in contracts["full_restoration_and_adaptation_2023_2026"]
        ],
    )

    (RESULTS / "nir3_human_cards.json").write_text(
        json.dumps(human_cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("Готово! Сохранены таблицы НИР 3 в", RESULTS)
    print("\nКраткие карточки пилотов:")
    for card in human_cards:
        print(
            f"  {card['id']:>4}: {card['best_score_100']:>4}/100 | лучший сценарий: {card['best_scenario']} | "
            f"реставрация: {card['restoration_range_mln']} | льгота: {card['support_status']}"
        )


if __name__ == "__main__":
    main()
