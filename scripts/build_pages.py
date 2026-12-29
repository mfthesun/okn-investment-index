"""Генератор обезличенного бандла данных для статического стенда GitHub Pages (docs/).

Запуск:
    python3 scripts/build_pages.py          # собрать docs/data/nir3_site_data.js
    python3 scripts/build_pages.py --check  # проверить целостность и отсутствие ПДн
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import nir3

RESULTS = ROOT / "results"
REF = ROOT / "data" / "reference"
OUT_JS = ROOT / "docs" / "data" / "nir3_site_data.js"
PREFIX = "window.NIR3_SITE_DATA = "

FORBIDDEN_PATTERNS = (
    (r"(?<![а-яёa-z])инн(?![а-яёa-z])", "инн"),
    (r"(?<![а-яёa-z])телефон[а-яё]*", "телефон"),
    (r"(?<![а-яёa-z])email(?![а-яёa-z])", "email"),
    (r"uber", "uber"),
)

GROUP_SHORT_LABELS = {
    "G1": "Техническое состояние",
    "G2": "Правовая готовность",
    "G3": "Экономика проекта",
    "G4": "Городской контекст и транспорт",
    "G5": "Гибкость приспособления",
}

DISTRICT_FALLBACK_BY_ID = {
    "490": "Адмиралтейский",
    "1574": "Василеостровский",
    "2110": "Выборгский",
    "2200": "Выборгский",
}


def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def _load_existing_bundle() -> dict | None:
    if not OUT_JS.exists():
        return None
    raw = OUT_JS.read_text(encoding="utf-8").strip()
    if not raw.startswith(PREFIX) or not raw.endswith(";"):
        return None
    try:
        return json.loads(raw[len(PREFIX) : -1])
    except json.JSONDecodeError:
        return None


def _slim_spb_points(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        try:
            lat = round(float(r["lat"]), 5)
            lon = round(float(r["lon"]), 5)
        except (KeyError, TypeError, ValueError):
            continue
        metro_km = None
        if r.get("metro_straight_km") not in (None, ""):
            try:
                metro_km = round(float(r["metro_straight_km"]), 2)
            except ValueError:
                metro_km = None
        out.append(
            {
                "id": r.get("kgiop_id", ""),
                "name": r.get("name", ""),
                "addr": r.get("address", ""),
                "dist": r.get("district", ""),
                "zone": r.get("urban_zone", ""),
                "cat": r.get("category", ""),
                "lat": lat,
                "lon": lon,
                "metro": r.get("nearest_metro", ""),
                "m_km": metro_km,
                "pilot": r.get("is_pilot") == "да",
                "cohort": r.get("cohort", "НИР 2 → НИР 3"),
            }
        )
    return out


def _slim_route(coords: list) -> list[list[float]]:
    if not coords:
        return []
    step = max(1, len(coords) // 45)
    pts = coords[::step]
    if coords[-1] != pts[-1]:
        pts.append(coords[-1])
    return [[round(float(c[0]), 5), round(float(c[1]), 5)] for c in pts]


def check_bundle_text(text: str) -> tuple[bool, list[str]]:
    errors: list[str] = []
    s = text.strip()
    if not s.startswith(PREFIX) or not s.endswith(";"):
        errors.append("Ожидалась обёртка window.NIR3_SITE_DATA = {...};")
        return False, errors
    low = s.lower()
    for pat, label in FORBIDDEN_PATTERNS:
        if re.search(pat, low):
            errors.append(f"Обнаружен запрещённый токен: {label!r}")
    try:
        data = json.loads(s[len(PREFIX) : -1])
    except json.JSONDecodeError as exc:
        errors.append(f"Некорректный JSON: {exc}")
        return False, errors
    for key in ("meta", "pilots", "scenarios", "threshold", "procurement", "sensitivity", "portfolio_evolution", "spb_points"):
        if key not in data:
            errors.append(f"Отсутствует ключ верхнего уровня: {key}")
    if len(data.get("pilots", [])) != 4:
        errors.append(f"Ожидалось 4 пилота, найдено {len(data.get('pilots', []))}")
    if len(data.get("scenarios", [])) != 8:
        errors.append(f"Ожидалось 8 сценариев, найдено {len(data.get('scenarios', []))}")
    if len(data.get("sensitivity", [])) != 108:
        errors.append(f"Ожидалось 108 строк чувствительности, найдено {len(data.get('sensitivity', []))}")
    if len(data.get("spb_points", [])) < 156:
        errors.append(f"Слишком мало точек СПб: {len(data.get('spb_points', []))}")
    return len(errors) == 0, errors


def build_data() -> dict:
    # Гарантируем наличие пересчитываемых выходов НИР 3
    if not (RESULTS / "nir3_human_cards.json").exists() or not (RESULTS / "nir3_sensitivity.csv").exists():
        import run_nir3

        run_nir3.main()
    if not (RESULTS / "nir3_spb_156_classified.csv").exists():
        from scripts import analyze_spb_portfolio

        analyze_spb_portfolio.main()

    existing = _load_existing_bundle() or {}
    rules = nir3.load_json("nir3_rules.json")
    scenarios_raw = nir3.load_json("adaptation_scenarios.json")["scenarios"]
    pilots_raw = nir3.load_json("pilot_objects.json")["objects"]
    walk = nir3.load_walkability()
    proc_raw = nir3.load_json("procurement_contracts.json")
    evo = nir3.load_json("spb_portfolio_evolution.json")
    criteria = nir3.load_json("criteria.json")

    group_meta = [
        {"id": g["id"], "name": g["name"], "short": GROUP_SHORT_LABELS.get(g["id"], g["name"])}
        for g in criteria["groups"]
    ]

    walk_comp_rows = _read_csv(RESULTS / "nir3_walkability_comparison.csv")
    walk_comp_by_id = {r.get("ID КГИОП", ""): r for r in walk_comp_rows}

    spb_173_rows = _read_csv(RESULTS / "nir3_spb_173_classified.csv")
    spb_156_rows = _read_csv(RESULTS / "nir3_spb_156_classified.csv")
    if spb_173_rows:
        spb_points = _slim_spb_points(spb_173_rows)
        spb_cutoff_count = len(spb_points)
    elif existing.get("spb_points") and len(existing["spb_points"]) >= 173:
        spb_points = existing["spb_points"]
        spb_cutoff_count = len(spb_points)
    else:
        spb_points = _slim_spb_points(spb_156_rows)
        spb_cutoff_count = len(spb_points)

    district_by_id = {pt["id"]: pt["dist"] for pt in spb_points if pt.get("pilot")}

    # Сборка 4 пилотных объектов со всеми 8 сценариями и декомпозицией по 5 группам
    pilots_out = []
    for obj in pilots_raw:
        pid = obj["kgiop_id"]
        evals = [
            nir3.evaluate_object_for_scenario(obj, sc, rules=rules, walkability=walk, use_osm_walkability=True)
            for sc in scenarios_raw
        ]
        evals_sorted = sorted(evals, key=lambda r: -r["score_100"])
        best = evals_sorted[0]
        wrec = walk.get("objects", {}).get(pid, {})
        rapid = wrec.get("nearest_rapid_transit") or {}
        surf = wrec.get("nearest_surface_stop") or {}
        wcomp = walk_comp_by_id.get(pid, {})
        market = (evo.get("pilots_market_2026") or {}).get(pid, {})

        scenario_evals = {}
        for r in evals:
            cf = r["cashflow"]
            scenario_evals[r["scenario_id"]] = {
                "score_100": r["score_100"],
                "groups": r["groups"],
                "capex_mln": cf["restoration_capex_mln"],
                "capex_low_mln": round(cf["restoration_capex_mln"] * 0.85),
                "capex_high_mln": round(cf["restoration_capex_mln"] * 1.15),
                "capex_k_sqm": round(cf["restoration_capex_mln"] * 1000.0 / float(obj["area_sqm"]), 1),
                "acquisition_mln": cf["acquisition_mln"],
                "total_inv_mln": cf["total_investment_mln"],
                "loan_mln": cf["loan_amount_mln"],
                "equity_mln": cf["equity_mln"],
                "loan_rate_pct": cf["loan_rate_pct"],
                "post_grace_rate_pct": cf["post_grace_rate_pct"],
                "grace_years_op": cf["grace_years_applied"],
                "loan_exceeds_limit": cf["loan_exceeds_limit"],
                "zone_mult": cf["zone_revenue_multiplier"],
                "rev_mln": cf["annual_revenue_mln"],
                "opex_mln": cf["annual_opex_mln"],
                "land_rent_mln": cf["annual_land_rent_mln"],
                "noi_mln": cf["annual_noi_mln"],
                "prop_tax_mln": cf["annual_property_tax_base_mln"],
                "prop_tax_fed_exempt": cf["property_tax_federal_exempt"],
                "prop_tax_holiday_yrs": cf["property_tax_holiday_years"],
                "exit_cap_pct": cf["exit_cap_rate_pct"],
                "tv_mln": cf["terminal_value_mln"],
                "npv_mln": cf["npv_mln"],
                "npv_tv_mln": cf["npv_with_tv_mln"],
                "npv_tv_1rub_mln": cf["npv_with_tv_1rub_entry_mln"],
                "npv_market_mln": cf["npv_market_mln"],
                "subsidy_gain_mln": cf["subsidy_npv_gain_mln"],
                "irr_tv_pct": cf["irr_with_tv_pct"],
                "pp_years": cf["simple_payback_years"],
                "min_dscr": cf["min_dscr"],
                "risk_mult_phys": cf["risk_multiplier_uncapped"],
                "land_use_match": r["land_use_match"],
                "area_fit": r["area_fit"],
                "notes": r["plain_notes"],
            }

        cat_key = obj.get("indicators", {}).get("5.2", "")
        cat_label = "Федерального значения" if cat_key == "federal" else "Регионального значения"
        elig = best["eligibility"]
        pilots_out.append(
            {
                "id": pid,
                "egrokn": obj.get("egrokn", ""),
                "name": obj["name"],
                "address": obj["address"],
                "district": district_by_id.get(pid) or DISTRICT_FALLBACK_BY_ID.get(pid, "Санкт-Петербург"),
                "urban_zone": obj.get("urban_zone", ""),
                "category": cat_label,
                "category_key": cat_key,
                "area_sqm": float(obj["area_sqm"]),
                "site_area_sqm": float(obj.get("site_area_sqm") or 0),
                "floors": obj.get("floors"),
                "cadastral_building": obj.get("cadastral_number_building", ""),
                "cadastral_plot": obj.get("cadastral_number_plot", ""),
                "cad_value_bld_mln": round(float(obj.get("cadastral_value_building_rub") or 0) / 1e6, 2),
                "cad_value_plot_mln": round(float(obj.get("cadastral_value_plot_rub") or 0) / 1e6, 2),
                "land_use": obj.get("land_use", ""),
                "criteria_confirmed": obj.get("criteria_confirmed", 0),
                "criteria_undetermined": obj.get("criteria_undetermined", 0),
                "latest_doc_date": obj.get("latest_condition_document", ""),
                "photo": f"assets/photos/{pid}.webp",
                "lat": round(float(wrec.get("lat", 0)), 5) if wrec.get("lat") else None,
                "lon": round(float(wrec.get("lon", 0)), 5) if wrec.get("lon") else None,
                "best_scenario_id": best["scenario_id"],
                "ranking_order": [r["scenario_id"] for r in evals_sorted],
                "eligibility": {
                    "status": elig["status"],
                    "status_note": elig["status_note"],
                    "eligible": elig["eligible"],
                    "loan_limit_mln": elig["loan_limit_mln_rub"],
                    "months_needed": elig["months_needed"],
                    "months_left": elig["months_left"],
                    "fits_deadline_2030": elig["fits_deadline_2030"],
                },
                "walkability": {
                    "manual_min": wcomp.get("НИР 2 вручную, мин", ""),
                    "station": rapid.get("name", ""),
                    "station_type": rapid.get("type", ""),
                    "minutes": rapid.get("minutes"),
                    "route_m": rapid.get("route_m"),
                    "detour_ratio": rapid.get("detour_ratio"),
                    "station_lat": round(float(rapid["lat"]), 5) if rapid.get("lat") else None,
                    "station_lon": round(float(rapid["lon"]), 5) if rapid.get("lon") else None,
                    "route_coords": _slim_route(rapid.get("route_coords", [])),
                    "surface_stop": surf.get("name", ""),
                    "surface_min": surf.get("minutes"),
                },
                "market_2026": {
                    "domrf_id": market.get("domrf_id", ""),
                    "portal_status": market.get("portal_status", ""),
                    "realization_status": market.get("realization_status", ""),
                    "restoration_status": market.get("restoration_status", ""),
                    "in_domrf_agency": market.get("in_domrf_agency", ""),
                    "program_1000_okn": market.get("program_1000_okn", ""),
                    "preferential_credit": market.get("preferential_credit", ""),
                    "ownership": market.get("ownership", ""),
                    "auction_form": market.get("auction_form"),
                    "auction_date": market.get("auction_date"),
                    "auction_status": market.get("auction_status"),
                    "start_price_rub": market.get("start_price_rub"),
                    "final_price_rub": market.get("final_price_rub"),
                    "investor_role": market.get("investor_role"),
                },
                "evaluations": scenario_evals,
            }
        )

    scenarios_out = [
        {
            "id": sc["id"],
            "name": sc["name"],
            "motive": sc["motive"],
            "examples": sc.get("examples", []),
            "loan_rate_pct": sc["loan_rate_pct"],
            "useful_area_ratio": sc["useful_area_ratio"],
            "rev_k_sqm_year": sc["assumed_revenue_thousand_rub_sqm_year"],
            "opex_share": sc["opex_share"],
            "exit_cap_pct": sc["exit_cap_rate_pct"],
            "weights": sc["weights"],
            "area_min": sc["ideal_area_min"],
            "area_max": sc["ideal_area_max"],
            "market_source": sc.get("market_source", ""),
        }
        for sc in scenarios_raw
    ]

    # Пороговый эксперимент на пилоте 1574 (бутик-отель 6%)
    hotel_sc = next(sc for sc in scenarios_raw if sc["id"] == "boutique_hotel")
    pilot_1574 = next(obj for obj in pilots_raw if obj["kgiop_id"] == "1574")
    threshold_out = nir3.criteria_threshold_experiment(pilot_1574, hotel_sc, rules=rules)

    # Калибровка по 12 проектам СПб
    proc_rows = _read_csv(RESULTS / "nir3_procurement_calibration.csv")
    proc_items = []
    for r in proc_rows:
        try:
            cost_2026 = float(r.get("В ценах конца 2026, тыс./м²", 0) or 0)
            area_val = float(r.get("Площадь, м²", 0) or 0)
        except ValueError:
            continue
        proc_items.append(
            {
                "name": r.get("Объект", ""),
                "year": r.get("Год", ""),
                "mechanism": r.get("Механизм", ""),
                "area_sqm": area_val,
                "cost_2026_k_sqm": cost_2026,
                "status_group": r.get("Группа статуса", ""),
                "status": r.get("Статус", ""),
                "source": r.get("Источник", ""),
            }
        )
    proc_items.sort(key=lambda x: -x["cost_2026_k_sqm"])

    # Стресс-тест 108 сценариев
    sens_rows = _read_csv(RESULTS / "nir3_sensitivity.csv")
    sens_out = [
        {
            "id": r.get("ID КГИОП", ""),
            "name": r.get("Объект", ""),
            "sc_id": r.get("Код сценария", ""),
            "sc_name": r.get("Сценарий", ""),
            "cost_case": r.get("Кейс стоимости", ""),
            "base_k": float(r.get("База, тыс./м²", 0) or 0),
            "disc_pct": float(r.get("Ставка дисконт., %", 0) or 0),
            "credit_share": float(r.get("Доля кредита", 0) or 0),
            "capex_mln": float(r.get("Реставрация, млн руб.", 0) or 0),
            "npv_mln": float(r.get("NPV без TV, млн руб.", 0) or 0),
            "npv_tv_mln": float(r.get("NPV с TV, млн руб.", 0) or 0),
            "irr_tv_pct": float(r["IRR с TV, %"]) if r.get("IRR с TV, %") not in (None, "") else None,
            "pp_years": float(r["Окупаемость, лет"]) if r.get("Окупаемость, лет") not in (None, "") else None,
        }
        for r in sens_rows
    ]

    # Сверка с Urbanomy (при отсутствии локального файла сохраняем закоммиченный блок)
    ur_path = RESULTS / "nir3_urbanomy_summary.json"
    if ur_path.exists():
        urbanomy_out = json.loads(ur_path.read_text(encoding="utf-8"))
    else:
        urbanomy_out = existing.get("urbanomy")

    return {
        "meta": {
            "version": rules.get("version", "2.2"),
            "as_of": rules.get("as_of", "2026-12-29"),
            "macro": rules["macro"],
            "inflation_target_pct": rules["inflation_indexation"]["long_term_target_inflation_pct"],
            "base_unit_cost_k_sqm": rules["finance_defaults"]["base_unit_cost_thousand_rub_per_sqm"],
            "vat_pct": rules["taxes_spb_2026"].get("vat_pct", 22.0),
            "profit_tax_pct": rules["taxes_spb_2026"]["corporate_profit_tax_pct"],
            "horizon_years": rules["finance_defaults"]["horizon_years"],
            "acceptance_deadline": rules["domrf_lending_2026"]["acceptance_act_deadline"],
            "spb_points_count": spb_cutoff_count,
            "repository_url": "https://github.com/mfthesun/okn-investment-index",
        },
        "groups": group_meta,
        "pilots": pilots_out,
        "scenarios": scenarios_out,
        "threshold": threshold_out,
        "procurement": {
            "summary": proc_raw.get("derived_summary", {}),
            "items": proc_items,
            "pilot_capex_k_range": [
                min(p["evaluations"][p["best_scenario_id"]]["capex_k_sqm"] for p in pilots_out),
                max(p["evaluations"][p["best_scenario_id"]]["capex_k_sqm"] for p in pilots_out),
            ],
        },
        "sensitivity": sens_out,
        "portfolio_evolution": evo,
        "urbanomy": urbanomy_out,
        "spb_points": spb_points,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Сборка и проверка бандла GitHub Pages для НИР 3")
    parser.add_argument("--check", action="store_true", help="Только проверить существующий docs/data/nir3_site_data.js")
    args = parser.parse_args()

    if args.check:
        if not OUT_JS.exists():
            print(f"ERROR: не найден {OUT_JS}", file=sys.stderr)
            raise SystemExit(1)
        ok, errs = check_bundle_text(OUT_JS.read_text(encoding="utf-8"))
        if not ok:
            for e in errs:
                print("ERROR:", e, file=sys.stderr)
            raise SystemExit(1)
        print(f"OK: {OUT_JS.relative_to(ROOT)} ({OUT_JS.stat().st_size // 1024} КБ) прошёл проверки целостности и приватности.")
        return

    payload = build_data()
    serialized = PREFIX + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n"
    ok, errs = check_bundle_text(serialized)
    if not ok:
        for e in errs:
            print("ERROR:", e, file=sys.stderr)
        raise SystemExit(1)

    OUT_JS.parent.mkdir(parents=True, exist_ok=True)
    OUT_JS.write_text(serialized, encoding="utf-8")
    print(
        f"OK: собран {OUT_JS.relative_to(ROOT)} ({OUT_JS.stat().st_size // 1024} КБ): "
        f"pilots={len(payload['pilots'])}, scenarios={len(payload['scenarios'])}, "
        f"sensitivity={len(payload['sensitivity'])}, spb_points={len(payload['spb_points'])}"
    )


if __name__ == "__main__":
    main()
