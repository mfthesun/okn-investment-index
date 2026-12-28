"""Расчётный модуль НИР 3 для памятников, требующих работ по сохранению.

Расширяет подход НИР 2 без изменения старых файлов расчёта:
- учитывает объекты с 0, 1, 2, 3–6 и критическими 7–9 критериями;
- отделяет физический износ от права на льготный кредит ДОМ.РФ;
- выполняет погодовой расчёт доходов, расходов, кредита и земли;
- оценивает совместимость каждого здания с восемью типовыми сценариями
  приспособления и формирует понятное человеку объяснение оценки.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import finance, scoring

REFERENCE_DIR = Path(__file__).resolve().parent.parent / "data" / "reference"


def load_json(name: str) -> dict:
    """Читает JSON-справочник из data/reference/."""
    with open(REFERENCE_DIR / name, encoding="utf-8") as fh:
        return json.load(fh)


def load_walkability() -> dict:
    """Загружает офлайн-расчёт пешей доступности, если файл уже создан."""
    path = REFERENCE_DIR / "walkability.json"
    if not path.exists():
        return {"objects": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def loan_limit_mln_rub(area_sqm: float, rules: dict) -> float:
    """Предельный размер льготного кредита ДОМ.РФ по площади здания (млн руб.)."""
    for band in rules["domrf_lending_2026"]["limits_mln_rub_by_area"]:
        if band["max_area_sqm"] is None or area_sqm <= band["max_area_sqm"]:
            return float(band["limit_mln_rub"])
    return 2000.0


def work_months_for_area(area_sqm: float, rules: dict) -> int:
    """Нормативная длительность строительно-реставрационных работ в месяцах."""
    for band in rules["domrf_lending_2026"]["work_months_by_area"]:
        if band["max_area_sqm"] is None or area_sqm <= band["max_area_sqm"]:
            return int(band["months"])
    return 60


def check_domrf_eligibility(
    obj: dict,
    criteria_confirmed: int | None,
    has_critical: bool,
    rules: dict,
    in_interagency_list: bool = False,
    assessment_date: date = date(2026, 12, 28),
) -> dict:
    """Проверяет право на льготный кредит ДОМ.РФ по правилам конца 2026 года.

    Объект проходит по состоянию, если он официально признан неудовлетворительным
    (3–6 критериев подп. 1–6 или хотя бы 1 критический критерий подп. 7–9),
    либо имеет 2 критерия подп. 1–6 и включён в перечень межведомственной
    рабочей группы. Один критерий права на льготу не даёт.
    """
    cfg = rules["domrf_lending_2026"]
    reasons: list[str] = []

    if obj.get("is_mkd"):
        return {
            "eligible": False,
            "status": "не проходит",
            "status_note": "многоквартирные дома с несколькими собственниками не участвуют в кредитной программе",
            "fits_deadline_2030": False,
            "months_needed": None,
            "months_left": None,
            "loan_limit_mln_rub": loan_limit_mln_rub(obj["area_sqm"], rules),
        }

    design_m = int(cfg["design_months"])
    work_m = work_months_for_area(obj["area_sqm"], rules)
    months_needed = design_m + work_m
    deadline = date.fromisoformat(cfg["acceptance_act_deadline"])
    months_left = (deadline.year - assessment_date.year) * 12 + (
        deadline.month - assessment_date.month
    )
    fits_deadline = months_needed <= months_left

    if criteria_confirmed is None and not has_critical:
        return {
            "eligible": False,
            "status": "не проверено",
            "status_note": "нет акта с подсчитанными критериями состояния по статье 50.1",
            "fits_deadline_2030": fits_deadline,
            "months_needed": months_needed,
            "months_left": months_left,
            "loan_limit_mln_rub": loan_limit_mln_rub(obj["area_sqm"], rules),
        }

    c = int(criteria_confirmed or 0)
    is_unsatisfactory = has_critical or c >= int(cfg["unsatisfactory_threshold_regular"])
    passes_two_criteria = c == int(cfg["min_criteria_without_unsatisfactory_status"]) and in_interagency_list

    if not is_unsatisfactory and not passes_two_criteria:
        if c == 2 and not in_interagency_list:
            reasons.append("два критерия требуют включения объекта в перечень межведомственной рабочей группы")
            status = "условно"
        else:
            reasons.append("при 0–1 критерии состояния льготный кредит не предоставляется")
            status = "не проходит"
        eligible = False
    else:
        eligible = True
        status = "проходит"
        if is_unsatisfactory:
            reasons.append("подходит по статусу неудовлетворительного состояния")
        else:
            reasons.append("подходит по двум критериям и включению в перечень рабочей группы")

    if not fits_deadline:
        reasons.append(
            f"требуется {months_needed} мес. на проект и работы при остатке {months_left} мес. до 31.12.2030"
        )

    return {
        "eligible": eligible,
        "status": status,
        "status_note": "; ".join(reasons),
        "fits_deadline_2030": fits_deadline,
        "months_needed": months_needed,
        "months_left": months_left,
        "loan_limit_mln_rub": loan_limit_mln_rub(obj["area_sqm"], rules),
    }


def extended_wear_multiplier(criteria_confirmed: int | None, has_critical: bool, rules: dict) -> float:
    """Коэффициент объёма работ для шкалы 0–6 критериев и критических 7–9."""
    table = rules["wear_scale_extended"]["wear_multiplier"]
    if has_critical:
        return float(table["critical_7_9"])
    if criteria_confirmed is None:
        return 1.0
    key = str(max(0, min(6, int(criteria_confirmed))))
    return float(table[key])


def extended_1_1_score(criteria_confirmed: int | None, has_critical: bool, rules: dict) -> float | None:
    """Монотонная оценка физического состояния: меньше дефектов — выше балл."""
    table = rules["wear_scale_extended"]["scores_1_1_physical"]
    if has_critical:
        return float(table["critical_7_9"])
    if criteria_confirmed is None:
        return None
    key = str(max(0, min(6, int(criteria_confirmed))))
    return float(table[key])


@dataclass
class CashflowSummary:
    """Итоги погодового расчёта вложений, долга и окупаемости."""

    restoration_capex_mln: float
    acquisition_mln: float
    total_investment_mln: float
    loan_amount_mln: float
    equity_mln: float
    loan_rate_pct: float
    loan_exceeds_limit: bool
    annual_revenue_mln: float
    annual_opex_mln: float
    annual_land_rent_mln: float
    net_present_value_mln: float
    simple_payback_years: float | None
    discounted_payback_years: float | None
    min_debt_coverage_ratio: float | None
    work_years: int


def compute_cashflow(
    obj: dict,
    rules: dict,
    scenario: dict,
    base_unit_cost_thousand_rub: float | None = None,
    use_preferential_loan: bool = True,
    credit_share_of_restoration: float = 0.70,
    contest_privatization_land: bool = False,
    in_interagency_list: bool = False,
) -> CashflowSummary:
    """Строит упрощённый погодовой расчёт проекта приспособления на горизонте 15 лет.

    Отделяет затраты на реставрацию (могут кредитоваться в пределах лимита ДОМ.РФ)
    от цены покупки здания (финансируется из собственных средств), учитывает
    эксплуатационные расходы и аренду земли.
    """
    coeff = finance.load_coefficients()
    fin_def = rules["finance_defaults"]
    macro = rules["macro"]

    area = float(obj["area_sqm"])
    base_cost = float(
        base_unit_cost_thousand_rub
        if base_unit_cost_thousand_rub is not None
        else fin_def["base_unit_cost_thousand_rub_per_sqm"]
    )
    k_wear = extended_wear_multiplier(
        obj.get("criteria_confirmed"),
        bool(obj.get("has_critical_criteria", False)),
        rules,
    )
    k_prot = finance.protection_coefficient(obj["indicators"]["5.1"], coeff)
    k_risk = finance.risk_coefficient(obj.get("risk_flags", {}), coeff)
    restoration_mln = base_cost * k_wear * k_prot * k_risk * area / 1000.0

    # Цена покупки лота задаётся явно в объекте или берётся из ориентира по торгам 2026 г.
    lot_price_per_sqm = float(
        obj.get(
            "lot_acquisition_thousand_rub_per_sqm",
            fin_def["lot_acquisition_thousand_rub_per_sqm"],
        )
    )
    acquisition_mln = lot_price_per_sqm * area / 1000.0
    total_investment_mln = restoration_mln + acquisition_mln

    elig = check_domrf_eligibility(
        obj,
        obj.get("criteria_confirmed"),
        bool(obj.get("has_critical_criteria", False)),
        rules,
        in_interagency_list=in_interagency_list,
    )
    limit_mln = float(elig["loan_limit_mln_rub"])
    raw_loan_mln = restoration_mln * credit_share_of_restoration

    if use_preferential_loan and elig["eligible"]:
        loan_rate_pct = float(scenario["loan_rate_pct"])
        loan_amount_mln = min(raw_loan_mln, limit_mln)
        loan_exceeds_limit = raw_loan_mln > limit_mln
    else:
        loan_rate_pct = float(macro["market_credit_rate_pct"])
        loan_amount_mln = raw_loan_mln
        loan_exceeds_limit = False

    equity_mln = max(total_investment_mln - loan_amount_mln, 0.0)

    useful_ratio = float(scenario.get("useful_area_ratio", fin_def["useful_area_ratio"]))
    unit_rev = float(
        scenario.get(
            "assumed_revenue_thousand_rub_sqm_year",
            obj.get("revenue_per_sqm_year_thousand_rub", 12.0),
        )
    )
    annual_revenue_mln = area * useful_ratio * unit_rev / 1000.0
    opex_share = float(scenario.get("opex_share", fin_def["opex_share_of_revenue"]))
    annual_opex_mln = annual_revenue_mln * opex_share

    plot_cad_mln = float(obj.get("cadastral_value_plot_rub", 0.0)) / 1e6
    if contest_privatization_land:
        annual_land_rent_mln = rules["land_rules"]["contest_privatization_rent_rub_per_year"] / 1e6
    else:
        annual_land_rent_mln = plot_cad_mln * float(
            rules["land_rules"]["regular_land_rent_share_of_cadastral"]
        )

    horizon = int(fin_def["horizon_years"])
    work_months = work_months_for_area(area, rules)
    work_years = max(2, round(work_months / 12))
    discount = float(macro["discount_rate_pct"]) / 100.0
    r_debt = loan_rate_pct / 100.0
    repay_years = max(1, horizon - work_years)

    if loan_amount_mln > 0 and r_debt > 0:
        annuity = loan_amount_mln * (r_debt * (1 + r_debt) ** repay_years) / (
            (1 + r_debt) ** repay_years - 1
        )
    elif loan_amount_mln > 0:
        annuity = loan_amount_mln / repay_years
    else:
        annuity = 0.0

    npv = -equity_mln * 0.0  # стартовый отток распределяется по годам работ
    cum_simple = 0.0
    cum_disc = 0.0
    simple_pp: float | None = None
    disc_pp: float | None = None
    dscr_values: list[float] = []

    for year in range(1, horizon + 1):
        if year <= work_years:
            equity_out = equity_mln / work_years
            cf = -equity_out - annual_land_rent_mln
        else:
            op_cf = annual_revenue_mln - annual_opex_mln - annual_land_rent_mln
            if annuity > 0:
                dscr_values.append(op_cf / annuity)
            cf = op_cf - annuity

        disc_cf = cf / ((1 + discount) ** year)
        npv += disc_cf
        cum_simple += cf
        cum_disc += disc_cf

        if year > work_years and simple_pp is None and cum_simple >= 0:
            simple_pp = float(year)
        if year > work_years and disc_pp is None and cum_disc >= 0:
            disc_pp = float(year)

    # Если проект не окупился за горизонт 15 лет, оцениваем простой срок по
    # установившемуся годовому потоку после погашения кредита.
    if simple_pp is None:
        steady_op_cf = annual_revenue_mln - annual_opex_mln - annual_land_rent_mln
        if steady_op_cf > 0:
            simple_pp = round(horizon + (-cum_simple) / steady_op_cf, 1)

    return CashflowSummary(
        restoration_capex_mln=round(restoration_mln, 1),
        acquisition_mln=round(acquisition_mln, 1),
        total_investment_mln=round(total_investment_mln, 1),
        loan_amount_mln=round(loan_amount_mln, 1),
        equity_mln=round(equity_mln, 1),
        loan_rate_pct=round(loan_rate_pct, 2),
        loan_exceeds_limit=loan_exceeds_limit,
        annual_revenue_mln=round(annual_revenue_mln, 2),
        annual_opex_mln=round(annual_opex_mln, 2),
        annual_land_rent_mln=round(annual_land_rent_mln, 3),
        net_present_value_mln=round(npv, 1),
        simple_payback_years=simple_pp,
        discounted_payback_years=disc_pp,
        min_debt_coverage_ratio=round(min(dscr_values), 2) if dscr_values else None,
        work_years=work_years,
    )


def match_land_use(land_use_text: str, keywords: list[str]) -> str:
    """Оценивает совпадение фактического вида использования участка со сценарием."""
    low = (land_use_text or "").lower()
    if any(kw in low for kw in keywords):
        return "fits"
    return "change_needed"


def evaluate_object_for_scenario(
    obj: dict,
    scenario: dict,
    rules: dict | None = None,
    walkability: dict | None = None,
    use_osm_walkability: bool = True,
    base_unit_cost_thousand_rub: float | None = None,
    use_preferential_loan: bool = True,
    in_interagency_list: bool = False,
) -> dict:
    """Считает понятную оценку совместимости объекта с конкретным сценарием."""
    rules = rules or load_json("nir3_rules.json")
    base_criteria = scoring.load_criteria()
    criteria = copy.deepcopy(base_criteria)

    for g in criteria["groups"]:
        g["weight"] = scenario["weights"][g["id"]]
        if g["id"] == "G4" and scenario.get("score_4_1"):
            for ind in g["indicators"]:
                if ind["id"] == "4.1":
                    for b in ind["bands"]:
                        if b["key"] in scenario["score_4_1"]:
                            b["value"] = scenario["score_4_1"][b["key"]]
        if g["id"] == "G5":
            for ind in g["indicators"]:
                if ind["id"] == "5.1":
                    for b in ind["bands"]:
                        b["value"] = scenario["score_5_1"][b["key"]]

    cf = compute_cashflow(
        obj,
        rules,
        scenario,
        base_unit_cost_thousand_rub=base_unit_cost_thousand_rub,
        use_preferential_loan=use_preferential_loan,
        in_interagency_list=in_interagency_list,
    )
    elig = check_domrf_eligibility(
        obj,
        obj.get("criteria_confirmed"),
        bool(obj.get("has_critical_criteria", False)),
        rules,
        in_interagency_list=in_interagency_list,
    )

    values = copy.deepcopy(obj["indicators"])
    # Физическое состояние 1.1: монотонная оценка 0–6 критериев (отдельно от льготы!)
    phys_1_1 = extended_1_1_score(
        obj.get("criteria_confirmed"),
        bool(obj.get("has_critical_criteria", False)),
        rules,
    )
    if phys_1_1 is not None:
        # В базовом scoring.normalize() для 1.1 ожидается категориальный ключ;
        # подменяем шкалу внутри локальной копии criteria на числовую.
        for g in criteria["groups"]:
            if g["id"] == "G1":
                for ind in g["indicators"]:
                    if ind["id"] == "1.1":
                        ind["scale"] = "direct"
                        values["1.1"] = phys_1_1

    area = float(obj["area_sqm"])
    area_min = float(scenario["ideal_area_min"])
    area_max = float(scenario["ideal_area_max"])
    area_fit = area_min <= area <= area_max
    if area_fit:
        area_score = 1.0
    elif 0.7 * area_min <= area <= 1.3 * area_max:
        area_score = 0.65
    else:
        area_score = 0.25
    for g in criteria["groups"]:
        if g["id"] == "G3":
            for ind in g["indicators"]:
                if ind["id"] == "3.3":
                    ind["scale"] = "direct"
                    values["3.3"] = area_score

    # Вычисляем групповые оценки, поддерживая прямой балл для 1.1 и 3.3
    cad_total_mln = (
        float(obj.get("cadastral_value_building_rub", 0.0))
        + float(obj.get("cadastral_value_plot_rub", 0.0))
    ) / 1e6
    ratio = cad_total_mln / cf.restoration_capex_mln if cf.restoration_capex_mln else 0.0
    unit_capex = cf.restoration_capex_mln * 1000.0 / area
    values["3.1"] = round(unit_capex, 1)
    values["3.2"] = cf.simple_payback_years if cf.simple_payback_years is not None else 999.0
    values["3.4"] = round(ratio, 3)
    # 3.5 отражает нормативный допуск к льготному кредиту один раз в баллах
    values["3.5"] = "full" if elig["eligible"] else ("partial" if elig["status"] == "условно" else "none")
    values["4.4"] = match_land_use(obj.get("land_use", ""), scenario["compatible_land_use_keywords"])

    walk_info = None
    walk_source = "manual_nir2_no_rapid_in_3.5km"
    if use_osm_walkability and walkability:
        rec = walkability.get("objects", {}).get(obj["kgiop_id"])
        if rec and rec.get("nearest_rapid_transit"):
            values["4.2"] = rec["nearest_rapid_transit"]["minutes"]
            walk_info = rec["nearest_rapid_transit"]
            walk_source = "osm_rapid"

    # Свертка вручную, чтобы аккуратно обработать прямой балл 1.1 и 3.3 без дублирования кода
    group_scores = {}
    iip = 0.0
    for g in criteria["groups"]:
        total_w = 0.0
        weighted = 0.0
        for ind in g["indicators"]:
            cid = ind["id"]
            if ind["scale"] == "direct":
                norm = values.get(cid)
            else:
                norm = scoring.normalize(ind, values.get(cid))
            if norm is None:
                continue
            w = float(ind["local_weight"])
            weighted += norm * w
            total_w += w
        g_score = (weighted / total_w) if total_w else 0.0
        group_scores[g["id"]] = round(g_score, 4)
        iip += g_score * float(g["weight"])

    # Понятные подсказки по ограничениям проекта
    notes: list[str] = []
    if not area_fit:
        notes.append(
            f"площадь {area:.0f} м² вне типового коридора сценария ({scenario['ideal_area_min']}–{scenario['ideal_area_max']} м²)"
        )
    if cf.loan_exceeds_limit:
        notes.append(
            f"сумма кредита на реставрацию превышает лимит программы ({elig['loan_limit_mln_rub']:.0f} млн руб.)"
        )
    if values["4.4"] == "change_needed":
        notes.append("потребуется сменить или уточнить вид разрешённого использования участка")
    if not elig["fits_deadline_2030"]:
        notes.append("срок проекта и работ выходит за границу 31.12.2030")

    return {
        "object_id": obj["kgiop_id"],
        "object_name": obj["name"],
        "scenario_id": scenario["id"],
        "scenario_name": scenario["name"],
        "score_100": round(iip * 100.0, 1),
        "iip": round(iip, 4),
        "groups": group_scores,
        "eligibility": elig,
        "cashflow": {
            "restoration_capex_mln": cf.restoration_capex_mln,
            "acquisition_mln": cf.acquisition_mln,
            "total_investment_mln": cf.total_investment_mln,
            "loan_amount_mln": cf.loan_amount_mln,
            "equity_mln": cf.equity_mln,
            "loan_rate_pct": cf.loan_rate_pct,
            "loan_exceeds_limit": cf.loan_exceeds_limit,
            "annual_revenue_mln": cf.annual_revenue_mln,
            "annual_opex_mln": cf.annual_opex_mln,
            "annual_land_rent_mln": cf.annual_land_rent_mln,
            "npv_mln": cf.net_present_value_mln,
            "simple_payback_years": cf.simple_payback_years,
            "discounted_payback_years": cf.discounted_payback_years,
            "min_dscr": cf.min_debt_coverage_ratio,
        },
        "land_use_match": values["4.4"],
        "area_fit": area_fit,
        "walk_minutes_used": values["4.2"],
        "walk_station": walk_info["name"] if walk_info else None,
        "walk_source": walk_source,
        "plain_notes": notes,
    }


def build_human_card(obj: dict, scenario_results: list[dict]) -> dict:
    """Формирует понятную карточку объекта для инвестора на русском языке."""
    ordered = sorted(scenario_results, key=lambda r: -r["score_100"])
    best = ordered[0]
    elig = best["eligibility"]
    low_capex = round(best["cashflow"]["restoration_capex_mln"] * 0.85)
    high_capex = round(best["cashflow"]["restoration_capex_mln"] * 1.15)
    return {
        "id": obj["kgiop_id"],
        "name": obj["name"],
        "address": obj["address"],
        "area_sqm": obj["area_sqm"],
        "best_score_100": best["score_100"],
        "best_scenario": best["scenario_name"],
        "top_3_scenarios": [
            {"name": r["scenario_name"], "score_100": r["score_100"], "rate_pct": r["cashflow"]["loan_rate_pct"]}
            for r in ordered[:3]
        ],
        "restoration_range_mln": f"{low_capex}–{high_capex} млн руб.",
        "support_status": elig["status"],
        "support_note": elig["status_note"],
        "key_warnings": best["plain_notes"],
    }


def criteria_threshold_experiment(obj: dict, scenario: dict, rules: dict | None = None) -> list[dict]:
    """Проверяет поведение расчёта при изменении числа критериев от 0 до 6 и 7–9."""
    rules = rules or load_json("nir3_rules.json")
    rows = []
    cases = [(c, False, False, f"{c} крит.") for c in range(0, 7)]
    cases.append((2, False, True, "2 крит. (в перечне)"))
    cases.append((0, True, False, "критич. 7–9"))
    for c, is_crit, in_list, label in cases:
        clone = copy.deepcopy(obj)
        clone["criteria_confirmed"] = c
        clone["has_critical_criteria"] = is_crit
        cf_pref = compute_cashflow(
            clone, rules, scenario, use_preferential_loan=True, in_interagency_list=in_list
        )
        cf_mkt = compute_cashflow(
            clone, rules, scenario, use_preferential_loan=False, in_interagency_list=in_list
        )
        elig = check_domrf_eligibility(clone, c, is_crit, rules, in_interagency_list=in_list)
        rows.append(
            {
                "case": label,
                "criteria_confirmed": c,
                "has_critical": is_crit,
                "in_interagency_list": in_list,
                "eligible": elig["eligible"],
                "rate_with_program_pct": cf_pref.loan_rate_pct,
                "restoration_capex_mln": cf_pref.restoration_capex_mln,
                "npv_with_program_mln": cf_pref.net_present_value_mln,
                "npv_market_mln": cf_mkt.net_present_value_mln,
                "npv_gain_from_subsidy_mln": round(
                    cf_pref.net_present_value_mln - cf_mkt.net_present_value_mln, 1
                ),
            }
        )
    return rows
