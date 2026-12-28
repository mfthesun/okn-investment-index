"""Интеграция неагентной библиотеки Urbanomy (ИДУ ИТМО) в расчётный пайплайн НИР 3.

Запускается в окружении с установленной библиотекой Urbanomy:
    /home/mfthesun/Projects/primorsk/.venv-urbanomy/bin/python scripts/run_urbanomy_nir3.py

Выполняет два независимых расчёта для 4 пилотных ОКН Санкт-Петербурга
(490, 1574, 2110, 2200) на реальных площадях и кадастровой стоимости ЗУ:
1. Режим A («urbanomy_spb_demo») — исходные демо-бенчмарки Urbanomy
   (examples/investment_metrics.ipynb: BUSINESS, RECREATION, SPECIAL).
   Показывает, как обычный девелоперский расчёт переоценивает окупаемость ОКН,
   если не учитывать износ, предмет охраны и реальные сметы реставрации.
2. Режим B («okn_calibrated_2026») — те же классы Urbanomy, но с нашими
   откалиброванными ставками 2026 г. (CAPEX реставрации с учётом износа/ПрО/риска,
   рыночная выручка/OPEX лучшего коммерческого сценария пилота, ставка 16%).
   Выступает независимой кросс-проверкой модуля src/nir3.py.

Дополнительно оценивает социально-экономический эффект (SEREstimator)
по базовым параметрам Санкт-Петербурга (Петростат 2025: население 5 645 943,
занятые 3 214 700, средняя номинальная начисленная зарплата 121 475 руб.).

Примечание по LandPriceEstimator (catboost_land_value_no_services.cbm):
модель требует 102 признака квартальной сетки (BlocksNet) и пространственные
лаги из отсутствующего файла spb_bloks_price.parquet. Поэтому для пилотов
использована реальная кадастровая стоимость ЗУ из ЕГРН/dataset.xlsx.

Выход:
- results/nir3_urbanomy_comparison.csv
- results/nir3_urbanomy_summary.json
"""

from __future__ import annotations

import csv
import json
import math
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import geopandas as gpd  # noqa: E402
import pandas as pd  # noqa: E402
from shapely.geometry import Point  # noqa: E402

from urbanomy.methods.investment_potential import InvestmentAttractivenessAnalyzer  # noqa: E402
from urbanomy.methods.socio_economic_indicators.constants import DEFAULT_SER_PARAMETERS  # noqa: E402
from urbanomy.methods.socio_economic_indicators.sei_calculate import SEREstimator  # noqa: E402

from src import finance, nir3  # noqa: E402

RESULTS = ROOT / "results"
TARGET_CRS = 32636  # UTM zone 36N (Санкт-Петербург)

# Базовые макропоказатели Санкт-Петербурга (Петростат / Росстат, 2025 г.)
SPB_SER_CONTEXT = {
    "population": 5_645_943,
    "employment_base": 3_214_700,
    "avg_wage_base": 121_475.0,
    "source": "Петростат / Росстат (итоги 2025 г.): постоянное население 5,65 млн, занятые в экономике 3,21 млн, среднемесячная номинальная начисленная зарплата 121 475 руб.",
}

# Исходные демо-бенчмарки Urbanomy для СПб (examples/investment_metrics.ipynb)
URBANOMY_SPB_DEMO_BENCHMARKS = {
    "BUSINESS": {"cost_build": 55_000, "rent_annual": 34_000, "rent_years": 12, "construction_years": 3, "opex_rate": 1_300},
    "RECREATION": {"cost_build": 20_000, "rent_annual": 8_500, "rent_years": 15, "construction_years": 3, "opex_rate": 1_000},
    "SPECIAL": {"cost_build": 35_000, "rent_annual": 11_000, "rent_years": 15, "construction_years": 3, "opex_rate": 1_500},
}

# Соответствие лучших коммерческих сценариев НИР 3 типам землепользования Urbanomy.
# Для 2110 (Дача Фаберже — загородный спа-отель/ретрит) здание 2 143 м² классифицируется
# как BUSINESS (гостиничная эксплуатация создаёт реальные рабочие места; в дефолтах Urbanomy
# для RECREATION норма рабочих мест жёстко равна 0).
PILOT_TARGET_USE = {
    "490": ("boutique_hotel", "BUSINESS"),      # Дом Челищева (центр) -> отель / бизнес
    "1574": ("gastro_event", "BUSINESS"),       # Особняк Мессонье -> гастродом / бизнес
    "2110": ("wellness_retreat", "BUSINESS"),   # Дача Фаберже (спа-отель в парке 7,95 га)
    "2200": ("headquarters", "BUSINESS"),       # Детский сад Батенинского ж/м -> офис / штаб-квартира
}


def build_pilot_gdf(pilots: list[dict], coords: dict) -> gpd.GeoDataFrame:
    """Строит GeoDataFrame пилотных ОКН в EPSG:32636 с реальными площадями ЗУ."""
    rows = []
    for obj in pilots:
        oid = obj["kgiop_id"]
        pt = coords["points"][oid]
        site_area = float(obj.get("site_area_sqm") or obj["area_sqm"])
        # Эквивалентный круг для геометрии участка вокруг координаты объекта
        r_m = math.sqrt(site_area / math.pi)
        _, lu = PILOT_TARGET_USE[oid]
        rows.append(
            {
                "kgiop_id": oid,
                "name": obj["name"],
                "land_use": lu,
                "site_area": site_area,
                "price_pred": float(obj.get("cadastral_value_plot_rub") or 0.0),
                "living_area": 0.0,
                "non_living_area": float(obj["area_sqm"]),
                "build_floor_area": float(obj["area_sqm"]),
                "share": 1.0,
                "geometry": Point(pt["lon"], pt["lat"]),
            }
        )
    gdf = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326).to_crs(TARGET_CRS)
    gdf["geometry"] = [
        geom.buffer(math.sqrt(area / math.pi)) for geom, area in zip(gdf.geometry, gdf["site_area"])
    ]
    return gdf


def safe_float(val) -> float | None:
    try:
        v = float(val)
        return round(v, 4) if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def main() -> None:
    rules = nir3.load_json("nir3_rules.json")
    scenarios = {s["id"]: s for s in nir3.load_json("adaptation_scenarios.json")["scenarios"]}
    pilots = nir3.load_json("pilot_objects.json")["objects"]
    coords = nir3.load_json("coordinates.json")
    coeff = finance.load_coefficients()
    walk = nir3.load_walkability()

    gdf_base = build_pilot_gdf(pilots, coords)

    # 1. Режим A: исходные демо-бенчмарки Urbanomy (без поправок на ОКН)
    an_demo = InvestmentAttractivenessAnalyzer(benchmarks=URBANOMY_SPB_DEMO_BENCHMARKS, discount_rate=0.16)
    demo_out, demo_summary = an_demo.calculate_investment_metrics(
        gdf_base.drop(columns=["kgiop_id", "name"]).reset_index(drop=True)
    )

    # 2. Режим B: откалиброванные под каждый пилотный ОКН параметры 2026 г. (индивидуальный расчёт)
    # Важно: в Urbanomy land_use задаётся строкой, поэтому каждому объекту передаём свой профиль.
    comp_rows = []
    calibrated_records = []
    all_ser_inputs = []

    for i, obj in enumerate(pilots):
        oid = obj["kgiop_id"]
        sc_id, ur_lu = PILOT_TARGET_USE[oid]
        sc = scenarios[sc_id]
        area = float(obj["area_sqm"])

        # Наш расчёт НИР 3 (FCFE с льготным кредитом ПП № 175)
        nir3_res = nir3.evaluate_object_for_scenario(
            obj, sc, rules=rules, walkability=walk, use_osm_walkability=True, use_preferential_loan=True
        )
        cf = nir3_res["cashflow"]

        # Параметры для неагентного Urbanomy (без потолка риска 1,60, нелевериджированный расчёт)
        k_wear = nir3.extended_wear_multiplier(obj.get("criteria_confirmed"), bool(obj.get("has_critical_criteria", False)), rules)
        k_prot = finance.protection_coefficient(obj["indicators"]["5.1"], coeff)
        k_risk = nir3.uncapped_risk_coefficient(obj.get("risk_flags", {}), coeff)
        cost_build_okn = float(rules["finance_defaults"]["base_unit_cost_thousand_rub_per_sqm"]) * 1000.0 * k_wear * k_prot * k_risk
        useful_ratio = float(sc["useful_area_ratio"])
        z_mult = nir3.resolve_zone_multiplier(obj, sc, rules)
        rent_annual_eff = float(sc["assumed_revenue_thousand_rub_sqm_year"]) * 1000.0 * useful_ratio * z_mult
        opex_rate_eff = rent_annual_eff * float(sc["opex_share"])
        work_years = max(2, round(nir3.work_months_for_area(area, rules) / 12))
        rent_years = max(1, 15 - work_years)

        bench_okn = {
            ur_lu: {
                "cost_build": cost_build_okn,
                "rent_annual": rent_annual_eff,
                "opex_rate": opex_rate_eff,
                "construction_years": work_years,
                "rent_years": rent_years,
                "occupancy": 1.0,
                "discount_rate": 0.16,
            }
        }
        row_gdf = gdf_base.iloc[[i]].drop(columns=["kgiop_id", "name"]).reset_index(drop=True)
        an_okn = InvestmentAttractivenessAnalyzer(benchmarks=bench_okn, discount_rate=0.16)
        okn_out, _ = an_okn.calculate_investment_metrics(row_gdf)

        d_row = demo_out.iloc[i]
        o_row = okn_out.iloc[0]

        all_ser_inputs.append(pd.DataFrame(okn_out.drop(columns="geometry")).assign(kgiop_id=oid))

        demo_npv_mln = round(float(d_row["NPV"]) / 1e6, 1)
        demo_irr_pct = round(float(d_row["IRR"]) * 100.0, 1) if pd.notna(d_row["IRR"]) else None
        demo_pp = round(float(d_row["PP_years"]), 1) if pd.notna(d_row["PP_years"]) else None
        demo_inv_mln = round(float(d_row["investment_need"]) / 1e6, 1)

        okn_npv_mln = round(float(o_row["NPV"]) / 1e6, 1)
        okn_irr_pct = round(float(o_row["IRR"]) * 100.0, 1) if pd.notna(o_row["IRR"]) else None
        okn_pp = round(float(o_row["PP_years"]), 1) if pd.notna(o_row["PP_years"]) else None
        okn_inv_mln = round(float(o_row["investment_need"]) / 1e6, 1)

        comp_rows.append(
            [
                oid,
                obj["name"],
                sc["name"],
                ur_lu,
                round(cost_build_okn / 1000.0, 1),
                demo_inv_mln,
                demo_npv_mln,
                demo_irr_pct if demo_irr_pct is not None else "",
                demo_pp if demo_pp is not None else "",
                okn_inv_mln,
                okn_npv_mln,
                okn_irr_pct if okn_irr_pct is not None else "",
                okn_pp if okn_pp is not None else "",
                cf["restoration_capex_mln"],
                cf["unlevered_npv_mln"],
                cf["npv_mln"],
                cf["npv_with_tv_mln"],
                cf["irr_with_tv_pct"] if cf["irr_with_tv_pct"] is not None else "",
                cf["subsidy_npv_gain_mln"],
            ]
        )
        calibrated_records.append(
            {
                "kgiop_id": oid,
                "name": obj["name"],
                "target_scenario_id": sc_id,
                "target_scenario_name": sc["name"],
                "urbanomy_land_use": ur_lu,
                "risk_multiplier_uncapped": round(k_risk, 3),
                "site_area_sqm": float(obj["site_area_sqm"]),
                "cadastral_plot_mln_rub": round(float(obj["cadastral_value_plot_rub"]) / 1e6, 2),
                "okn_unit_restoration_thousand_rub": round(cost_build_okn / 1000.0, 1),
                "urbanomy_demo": {
                    "investment_need_mln": demo_inv_mln,
                    "npv_mln": demo_npv_mln,
                    "irr_pct": demo_irr_pct,
                    "pp_years": demo_pp,
                },
                "urbanomy_okn_calibrated": {
                    "investment_need_mln": okn_inv_mln,
                    "npv_mln": okn_npv_mln,
                    "irr_pct": okn_irr_pct,
                    "pp_years": okn_pp,
                },
                "nir3_levered_pp175": {
                    "restoration_capex_mln": cf["restoration_capex_mln"],
                    "unlevered_npv_mln": cf["unlevered_npv_mln"],
                    "npv_mln": cf["npv_mln"],
                    "npv_with_tv_mln": cf["npv_with_tv_mln"],
                    "npv_with_tv_1rub_entry_mln": cf["npv_with_tv_1rub_entry_mln"],
                    "irr_with_tv_pct": cf["irr_with_tv_pct"],
                    "subsidy_npv_gain_mln": cf["subsidy_npv_gain_mln"],
                },
            }
        )

    # 3. Социально-экономический эффект (SEREstimator) для 4 пилотов
    df_ser = pd.concat(all_ser_inputs, ignore_index=True)
    est = SEREstimator(
        {
            "population": SPB_SER_CONTEXT["population"],
            "employment_base": SPB_SER_CONTEXT["employment_base"],
            "avg_wage_base": SPB_SER_CONTEXT["avg_wage_base"],
        }
    )
    ser_df = est.compute(df_ser, pretty=False)
    jobs_map = DEFAULT_SER_PARAMETERS["jobs_per_m2"]
    df_ser["jobs"] = df_ser["built_area"] * df_ser["land_use"].map(lambda lu: jobs_map.get(lu, jobs_map["default"]))
    jobs_total = float(df_ser["jobs"].sum())
    inv_total_mln = float(df_ser["investment_need"].sum()) / 1e6

    # Запись CSV
    RESULTS.mkdir(exist_ok=True)
    with open(RESULTS / "nir3_urbanomy_comparison.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(
            [
                "ID КГИОП",
                "Объект",
                "Целевой сценарий",
                "Класс Urbanomy",
                "CAPEX реставр., тыс./м²",
                "Demo INV, млн",
                "Demo NPV, млн",
                "Demo IRR, %",
                "Demo PP, лет",
                "OKN-Urbanomy INV, млн",
                "OKN-Urbanomy NPV, млн",
                "OKN-Urbanomy IRR, %",
                "OKN-Urbanomy PP, лет",
                "НИР 3 реставр., млн",
                "НИР 3 unlevered NPV (без TV), млн",
                "НИР 3 levered NPV (без TV), млн",
                "НИР 3 levered NPV (с TV), млн",
                "НИР 3 IRR (с TV), %",
                "Выигрыш льготы ПП 175, млн",
            ]
        )
        w.writerows(comp_rows)

    summary = {
        "library": "Urbanomy (ИДУ ИТМО, неагентные модули InvestmentAttractivenessAnalyzer и SEREstimator)",
        "runtime_python": sys.executable,
        "land_price_model_note": (
            "Обученная модель CatBoost (catboost_land_value_no_services.cbm) локально найдена, "
            "но не применялась к 4 пилотным ОКН, поскольку требует 102 квартальных признака BlocksNet "
            "и пространственные лаги из отсутствующего файла spb_bloks_price.parquet. "
            "Вместо неё использована реальная кадастровая стоимость ЗУ из ЕГРН/dataset.xlsx."
        ),
        "spb_ser_context": SPB_SER_CONTEXT,
        "demo_benchmarks_spb": URBANOMY_SPB_DEMO_BENCHMARKS,
        "pilots_comparison": calibrated_records,
        "ser_4_pilots": {
            "total_built_area_sqm": round(float(df_ser["built_area"].sum()), 1),
            "total_investment_need_mln": round(inv_total_mln, 1),
            "estimated_permanent_jobs": round(jobs_total, 0),
            "jobs_by_pilot": {
                row["kgiop_id"]: round(float(row["jobs"]), 0) for _, row in df_ser.iterrows()
            },
            "indicators": [
                {
                    "indicator": str(r["indicator"]),
                    "delta_build_year": safe_float(r["delta_build_year"]),
                    "delta_ops_year": safe_float(r["delta_ops_year"]),
                }
                for _, r in ser_df.iterrows()
            ],
        },
        "portfolio_extrapolation_note": (
            "Ориентир для оценки масштаба (по нормам Urbanomy BUSINESS): на 1 000 м² отреставрированных "
            f"общественно-деловых и гостинично-рекреационных площадей приходится около {round(jobs_total / (df_ser['built_area'].sum() / 1000.0), 1)} рабочих мест. "
            "Для Дачи Фаберже (2110) гостиничный корпус переведён в класс BUSINESS, чтобы учесть реальную занятость персонала спа-отеля."
        ),
    }
    (RESULTS / "nir3_urbanomy_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("Urbanomy расчёт завершён! Сравнение:")
    for rec in calibrated_records:
        d = rec["urbanomy_demo"]
        o = rec["urbanomy_okn_calibrated"]
        n = rec["nir3_levered_pp175"]
        print(
            f"  {rec['kgiop_id']:>4} ({rec['urbanomy_land_use']}, k_risk={rec['risk_multiplier_uncapped']}): "
            f"Demo NPV={d['npv_mln']:>7} | OKN-Urbanomy={o['npv_mln']:>8} | "
            f"НИР 3 unlev={n['unlevered_npv_mln']:>8} | lev={n['npv_mln']:>8} / TV={n['npv_with_tv_mln']:>8}"
        )
    print(f"SEREstimator (4 пилота): инвестиции {inv_total_mln:.1f} млн руб., постоянных рабочих мест: {jobs_total:.0f}")


if __name__ == "__main__":
    main()
