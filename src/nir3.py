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
import math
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


def compute_irr(cashflows: list[float], guess: float = 0.1, tol: float = 1e-6, max_iter: int = 100) -> float | None:
    """Считает внутреннюю норму доходности (в процентах) по денежному потоку.

    cashflows[0] соответствует t=0. Используется метод Ньютона — Рафсона с
    переходом на деление отрезка пополам для гарантированной сходимости.
    """
    vals = [float(x) for x in cashflows]
    if len(vals) < 2 or not any(x > 0 for x in vals) or not any(x < 0 for x in vals):
        return None

    def npv_val(r: float) -> float:
        total = vals[0]
        disc = 1.0
        step = 1.0 / (1.0 + r)
        for cf in vals[1:]:
            disc *= step
            total += cf * disc
        return total

    def npv_der(r: float) -> float:
        deriv = 0.0
        disc = 1.0
        step = 1.0 / (1.0 + r)
        for t, cf in enumerate(vals[1:], start=1):
            disc *= step
            deriv -= t * cf * disc * step
        return deriv

    rate = guess
    for _ in range(max_iter):
        if not math.isfinite(rate) or rate <= -0.99999:
            break
        v = npv_val(rate)
        if abs(v) < tol:
            return round(rate * 100.0, 2)
        d = npv_der(rate)
        if abs(d) < 1e-12:
            break
        nxt = rate - v / d
        if not math.isfinite(nxt) or nxt <= -0.99999:
            break
        if abs(nxt - rate) < tol:
            return round(nxt * 100.0, 2)
        rate = nxt

    lo, hi = -0.95, 2.0
    v_lo, v_hi = npv_val(lo), npv_val(hi)
    exp = 0
    while v_lo * v_hi > 0 and exp < 20:
        hi = hi * 2.0 + 1.0
        v_hi = npv_val(hi)
        exp += 1
    if v_lo * v_hi > 0:
        return None

    for _ in range(200):
        mid = 0.5 * (lo + hi)
        v_mid = npv_val(mid)
        if abs(v_mid) < tol:
            return round(mid * 100.0, 2)
        if v_lo * v_mid <= 0:
            hi, v_hi = mid, v_mid
        else:
            lo, v_lo = mid, v_mid
    return round(0.5 * (lo + hi) * 100.0, 2)


def resolve_zone_multiplier(obj: dict, scenario: dict, rules: dict) -> float:
    """Возвращает поправку рыночной выручки по градостроительной зоне СПб."""
    zone = obj.get("urban_zone")
    if not zone:
        raw_41 = obj.get("indicators", {}).get("4.1", "historic")
        zone = {
            "historic": "historic_center",
            "city": "city_middle",
            "periphery": "suburb_periphery",
        }.get(raw_41, "historic_center")
    sc_mults = scenario.get("location_multipliers")
    if sc_mults and zone in sc_mults:
        return float(sc_mults[zone])
    default_mults = rules.get("zone_revenue_multipliers", {})
    return float(default_mults.get(zone, 1.0))


def resolve_exit_cap_rate_pct(scenario: dict, rules: dict) -> float:
    """Возвращает ставку капитализации на выходе (15-й год) в процентах."""
    if "exit_cap_rate_pct" in scenario:
        return float(scenario["exit_cap_rate_pct"])
    by_sc = rules.get("exit_cap_rate_by_scenario", {})
    return float(by_sc.get(scenario["id"], 11.5))


def uncapped_risk_coefficient(flags: dict, coeff: dict, physical_only: bool = True) -> float:
    """Произведение множителей риска без искусственного потолка 1,60.

    При `physical_only=True` (по умолчанию в НИР 3 v2.2 для CAPEX) учитываются
    только физико-строительные множители (`survey`, `emergency_structures`),
    чтобы не дублировать правовые/процедурные штрафы (`overdue`, `litigation`),
    которые уже учтены в баллах группы G2.
    """
    risk = coeff["risk"]
    value = float(risk["survey"][flags.get("survey", "visual_accessible")])
    if flags.get("emergency_structures"):
        value *= float(risk["emergency_structures"])
    if not physical_only:
        if flags.get("overdue"):
            value *= float(risk["overdue"])
        if flags.get("litigation"):
            value *= float(risk["litigation"])
    return value


def property_tax_holiday_years(
    obj: dict,
    restoration_mln: float,
    rules: dict,
    work_years: int | None = None,
) -> tuple[bool, int]:
    """Возвращает (полное федеральное освобождение, число лет региональной льготы ЗСПб № 81-11).

    По подп. 24 п. 1 ст. 11-1 ЗСПб от 14.07.1995 № 81-11 региональная льгота
    действует только при завершении вложений не более чем за 3 календарных года подряд.
    """
    tax_cfg = rules.get("taxes_spb_2026", {})
    category = obj.get("indicators", {}).get("5.2", "")
    if category == "federal" and tax_cfg.get("federal_okn_property_tax_exempt", True):
        return True, 0
    max_win = int(tax_cfg.get("regional_okn_spb_81_11_max_investment_years", 3))
    if work_years is not None and work_years > max_win:
        return False, 0
    for band in tax_cfg.get("regional_okn_spb_81_11_exemptions", []):
        if restoration_mln >= float(band["min_restoration_mln_rub"]):
            return False, int(band["exempt_years"])
    return False, 0


def build_two_stage_debt_schedule(
    principal_mln: float,
    repay_years: int,
    initial_rate_pct: float,
    post_grace_rate_pct: float,
    grace_years: int,
) -> list[tuple[float, float]]:
    """Строит двухступенчатый аннуитетный график погашения (платёж, проценты) по годам.

    Первые `grace_years` лет действует льготная ставка (например 6% или 9% на 5 лет),
    далее на фактический остаток тела долга аннуитет пересчитывается по рыночной ставке.
    """
    if principal_mln <= 0 or repay_years <= 0:
        return []
    schedule: list[tuple[float, float]] = []
    balance = float(principal_mln)

    def annuity_payment(bal: float, r: float, n: int) -> float:
        if n <= 0 or bal <= 0:
            return 0.0
        if r <= 0:
            return bal / n
        return bal * (r * (1 + r) ** n) / ((1 + r) ** n - 1)

    r1 = initial_rate_pct / 100.0
    r2 = post_grace_rate_pct / 100.0
    g_yrs = max(0, min(int(grace_years), repay_years))

    pay = annuity_payment(balance, r1, repay_years)
    for k in range(repay_years):
        if k == g_yrs and g_yrs < repay_years and abs(r2 - r1) > 1e-9:
            pay = annuity_payment(balance, r2, repay_years - k)
        r_cur = r1 if k < g_yrs else r2
        interest = balance * r_cur
        principal_paid = max(pay - interest, 0.0)
        balance = max(balance - principal_paid, 0.0)
        schedule.append((pay, interest))
    return schedule


@dataclass
class CashflowSummary:
    """Итоги погодового расчёта вложений, двухступенчатого долга, налогов и окупаемости."""

    restoration_capex_mln: float
    acquisition_mln: float
    total_investment_mln: float
    risk_multiplier_uncapped: float
    loan_amount_mln: float
    equity_mln: float
    loan_rate_pct: float
    post_grace_rate_pct: float
    grace_years_applied: int
    loan_exceeds_limit: bool
    zone_revenue_multiplier: float
    annual_revenue_mln: float
    annual_opex_mln: float
    annual_land_rent_mln: float
    annual_noi_mln: float
    annual_property_tax_base_mln: float
    property_tax_holiday_years: int
    property_tax_federal_exempt: bool
    exit_cap_rate_pct: float
    terminal_value_mln: float
    pv_terminal_value_mln: float
    net_present_value_mln: float
    npv_with_tv_mln: float
    unlevered_npv_mln: float
    unlevered_npv_with_tv_mln: float
    irr_pct: float | None
    irr_with_tv_pct: float | None
    simple_payback_years: float | None
    discounted_payback_years: float | None
    discounted_payback_with_tv_years: float | None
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
    discount_rate_pct_override: float | None = None,
    lot_acquisition_override_thousand_rub: float | None = None,
) -> CashflowSummary:
    """Строит погодовой номинальный расчёт проекта на горизонте 15 лет.

    Без потолка риска 1,60; с двухступенчатым графиком льготного кредита ПП РФ № 175
    (5 лет льготы → рыночная ставка 18%), ежегодной индексацией выручки и OPEX
    на среднесрочную цель ЦБ РФ (4%), налогом на имущество (с учётом пп. 3 п. 4 ст. 374
    НК РФ и ЗСПб № 81-11) и налогом на прибыль 25% (линейная амортизация 30 лет).
    """
    coeff = finance.load_coefficients()
    fin_def = rules["finance_defaults"]
    macro = rules["macro"]
    tax_cfg = rules.get("taxes_spb_2026", {})
    infl_pct = float(rules.get("inflation_indexation", {}).get("long_term_target_inflation_pct", 0.0))
    infl = infl_pct / 100.0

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
    # НИР 3 v2.2: без потолка 1,60; для CAPEX по умолчанию только физические флаги
    risk_policy = rules.get("risk_policy", {})
    physical_only = bool(risk_policy.get("capex_physical_only", True))
    if risk_policy.get("risk_cap_enabled", False):
        k_risk = finance.risk_coefficient(obj.get("risk_flags", {}), coeff)
    else:
        k_risk = uncapped_risk_coefficient(obj.get("risk_flags", {}), coeff, physical_only=physical_only)
    restoration_mln = base_cost * k_wear * k_prot * k_risk * area / 1000.0

    if lot_acquisition_override_thousand_rub is not None:
        lot_price_per_sqm = float(lot_acquisition_override_thousand_rub)
    else:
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
    mkt_rate_pct = float(macro["market_credit_rate_pct"])

    if use_preferential_loan and elig["eligible"]:
        loan_rate_pct = float(scenario["loan_rate_pct"])
        loan_amount_mln = min(raw_loan_mln, limit_mln)
        loan_exceeds_limit = raw_loan_mln > limit_mln
        grace_years_cfg = int(rules["domrf_lending_2026"].get("operating_grace_years", 5))
    else:
        loan_rate_pct = mkt_rate_pct
        loan_amount_mln = raw_loan_mln
        loan_exceeds_limit = False
        grace_years_cfg = 0

    equity_mln = max(total_investment_mln - loan_amount_mln, 0.0)

    useful_ratio = float(scenario.get("useful_area_ratio", fin_def["useful_area_ratio"]))
    unit_rev_base = float(
        scenario.get(
            "assumed_revenue_thousand_rub_sqm_year",
            obj.get("revenue_per_sqm_year_thousand_rub", 12.0),
        )
    )
    zone_mult = resolve_zone_multiplier(obj, scenario, rules)
    base_rev_mln = area * useful_ratio * unit_rev_base * zone_mult / 1000.0
    opex_share = float(scenario.get("opex_share", fin_def["opex_share_of_revenue"]))
    base_opex_mln = base_rev_mln * opex_share

    plot_cad_mln = float(obj.get("cadastral_value_plot_rub", 0.0)) / 1e6
    if contest_privatization_land:
        annual_land_rent_mln = rules["land_rules"]["contest_privatization_rent_rub_per_year"] / 1e6
    else:
        annual_land_rent_mln = plot_cad_mln * float(
            rules["land_rules"]["regular_land_rent_share_of_cadastral"]
        )
    base_noi_mln = base_rev_mln - base_opex_mln - annual_land_rent_mln

    bld_cad_mln = float(obj.get("cadastral_value_building_rub", 0.0)) / 1e6
    prop_tax_rate = float(tax_cfg.get("property_tax_spb_cadastral_pct", 2.0)) / 100.0
    prop_tax_residual_rate = float(tax_cfg.get("property_tax_spb_residual_pct", 2.2)) / 100.0
    cad_area_threshold = float(tax_cfg.get("property_tax_cadastral_area_threshold_sqm", 500.0))
    use_cadastral_prop_tax = area > cad_area_threshold
    annual_prop_tax_base = (
        bld_cad_mln * prop_tax_rate
        if use_cadastral_prop_tax
        else restoration_mln * prop_tax_residual_rate
    )
    profit_tax_rate = float(tax_cfg.get("corporate_profit_tax_pct", 0.0)) / 100.0
    loss_cap_share = float(tax_cfg.get("loss_carryforward_cap_pct", 50.0)) / 100.0
    depr_years = float(tax_cfg.get("depreciation_years", 30))
    annual_depr_mln = restoration_mln / depr_years if depr_years > 0 else 0.0

    exit_cap_pct = resolve_exit_cap_rate_pct(scenario, rules)
    horizon = int(fin_def["horizon_years"])
    work_months = work_months_for_area(area, rules)
    # НИР 3 v2.2: округление вверх (30 мес. → 3 года, а не банковское round(2.5)=2)
    work_years = max(2, math.ceil(work_months / 12))
    fed_exempt, reg_holiday_yrs = property_tax_holiday_years(
        obj, restoration_mln, rules, work_years=work_years
    )
    discount_pct = (
        float(discount_rate_pct_override)
        if discount_rate_pct_override is not None
        else float(macro["discount_rate_pct"])
    )
    discount = discount_pct / 100.0
    repay_years = max(1, horizon - work_years)
    # По п. 4 Правил № 24-67441-01986-Р льготный период 5 лет (1 827 дней) идёт с даты выдачи кредита
    # (включая период стройки), поэтому на эксплуатацию остаётся max(0, grace_years_cfg - work_years)
    grace_years_applied = (
        min(max(0, grace_years_cfg - work_years), repay_years)
        if (use_preferential_loan and elig["eligible"])
        else 0
    )

    debt_sched = build_two_stage_debt_schedule(
        loan_amount_mln,
        repay_years,
        loan_rate_pct,
        mkt_rate_pct,
        grace_years_applied,
    )

    npv = 0.0
    unlev_npv = 0.0
    cum_simple = 0.0
    cum_disc = 0.0
    simple_pp: float | None = None
    disc_pp: float | None = None
    dscr_values: list[float] = []
    cf_series: list[float] = [0.0]
    last_noi_after_prop_tax = 0.0
    loss_cf_lev = 0.0
    loss_cf_unlev = 0.0

    for year in range(1, horizon + 1):
        idx_factor = (1.0 + infl) ** (year - 1)
        if fed_exempt:
            prop_tax_t = 0.0
        elif use_cadastral_prop_tax:
            prop_tax_t = bld_cad_mln * prop_tax_rate
        elif year <= work_years:
            prop_tax_t = 0.0
        else:
            op_idx_tmp = year - work_years
            residual_val = restoration_mln * max(0.0, 1.0 - (op_idx_tmp - 0.5) / depr_years)
            prop_tax_t = residual_val * prop_tax_residual_rate

        if year <= work_years:
            equity_out = equity_mln / work_years
            total_out = total_investment_mln / work_years
            # Проценты во время стройки на средневыбранный остаток долга
            drawn_avg = loan_amount_mln * (year - 0.5) / work_years
            build_rate_pct = (
                loan_rate_pct
                if (use_preferential_loan and elig["eligible"] and year <= grace_years_cfg)
                else mkt_rate_pct
            )
            interest_build = drawn_avg * (build_rate_pct / 100.0)
            cf = -equity_out - annual_land_rent_mln - prop_tax_t - interest_build
            unlev_cf = -total_out - annual_land_rent_mln - prop_tax_t
            loss_cf_lev += annual_land_rent_mln + prop_tax_t + interest_build
            loss_cf_unlev += annual_land_rent_mln + prop_tax_t
        else:
            op_idx = year - work_years  # 1, 2, ...
            if not fed_exempt and op_idx <= reg_holiday_yrs:
                prop_tax_t = 0.0
            rev_t = base_rev_mln * idx_factor
            opex_t = base_opex_mln * idx_factor
            land_t = annual_land_rent_mln
            noi_t = rev_t - opex_t - land_t
            noi_after_prop_t = noi_t - prop_tax_t
            last_noi_after_prop_tax = noi_after_prop_t

            pay_t, interest_t = debt_sched[op_idx - 1]
            raw_taxable_lev = noi_after_prop_t - interest_t - annual_depr_mln
            if raw_taxable_lev < 0:
                loss_cf_lev += -raw_taxable_lev
                profit_tax_t = 0.0
            else:
                deduct_lev = min(loss_cf_lev, raw_taxable_lev * loss_cap_share)
                loss_cf_lev -= deduct_lev
                profit_tax_t = (raw_taxable_lev - deduct_lev) * profit_tax_rate

            raw_taxable_unlev = noi_after_prop_t - annual_depr_mln
            if raw_taxable_unlev < 0:
                loss_cf_unlev += -raw_taxable_unlev
                profit_tax_unlev = 0.0
            else:
                deduct_unlev = min(loss_cf_unlev, raw_taxable_unlev * loss_cap_share)
                loss_cf_unlev -= deduct_unlev
                profit_tax_unlev = (raw_taxable_unlev - deduct_unlev) * profit_tax_rate

            if pay_t > 0:
                dscr_values.append(noi_after_prop_t / pay_t)
            cf = noi_after_prop_t - profit_tax_t - pay_t
            unlev_cf = noi_after_prop_t - profit_tax_unlev

        cf_series.append(cf)
        disc_cf = cf / ((1 + discount) ** year)
        npv += disc_cf
        unlev_npv += unlev_cf / ((1 + discount) ** year)
        cum_simple += cf
        cum_disc += disc_cf

        if year > work_years and simple_pp is None and cum_simple >= 0:
            simple_pp = float(year)
        if year > work_years and disc_pp is None and cum_disc >= 0:
            disc_pp = float(year)

    terminal_value_mln = (
        max(last_noi_after_prop_tax, 0.0) / (exit_cap_pct / 100.0)
        if exit_cap_pct > 0
        else 0.0
    )
    pv_terminal_value_mln = terminal_value_mln / ((1 + discount) ** horizon)

    cf_series_tv = list(cf_series)
    cf_series_tv[-1] += terminal_value_mln
    npv_with_tv = npv + pv_terminal_value_mln
    unlev_npv_with_tv = unlev_npv + pv_terminal_value_mln
    disc_pp_tv = disc_pp
    if disc_pp_tv is None and npv_with_tv >= 0:
        disc_pp_tv = float(horizon)

    if simple_pp is None:
        steady_post_debt = last_noi_after_prop_tax * (1.0 - 0.0) - max(
            last_noi_after_prop_tax - annual_depr_mln, 0.0
        ) * profit_tax_rate
        if steady_post_debt > 0:
            simple_pp = round(horizon + (-cum_simple) / steady_post_debt, 1)

    return CashflowSummary(
        restoration_capex_mln=round(restoration_mln, 1),
        acquisition_mln=round(acquisition_mln, 1),
        total_investment_mln=round(total_investment_mln, 1),
        risk_multiplier_uncapped=round(k_risk, 3),
        loan_amount_mln=round(loan_amount_mln, 1),
        equity_mln=round(equity_mln, 1),
        loan_rate_pct=round(loan_rate_pct, 2),
        post_grace_rate_pct=round(mkt_rate_pct, 2),
        grace_years_applied=grace_years_applied,
        loan_exceeds_limit=loan_exceeds_limit,
        zone_revenue_multiplier=round(zone_mult, 2),
        annual_revenue_mln=round(base_rev_mln, 2),
        annual_opex_mln=round(base_opex_mln, 2),
        annual_land_rent_mln=round(annual_land_rent_mln, 3),
        annual_noi_mln=round(base_noi_mln, 2),
        annual_property_tax_base_mln=round(annual_prop_tax_base, 2),
        property_tax_holiday_years=reg_holiday_yrs,
        property_tax_federal_exempt=fed_exempt,
        exit_cap_rate_pct=round(exit_cap_pct, 2),
        terminal_value_mln=round(terminal_value_mln, 1),
        pv_terminal_value_mln=round(pv_terminal_value_mln, 1),
        net_present_value_mln=round(npv, 1),
        npv_with_tv_mln=round(npv_with_tv, 1),
        unlevered_npv_mln=round(unlev_npv, 1),
        unlevered_npv_with_tv_mln=round(unlev_npv_with_tv, 1),
        irr_pct=compute_irr(cf_series),
        irr_with_tv_pct=compute_irr(cf_series_tv),
        simple_payback_years=simple_pp,
        discounted_payback_years=disc_pp,
        discounted_payback_with_tv_years=disc_pp_tv,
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
    cf_market = compute_cashflow(
        obj,
        rules,
        scenario,
        base_unit_cost_thousand_rub=base_unit_cost_thousand_rub,
        use_preferential_loan=False,
        in_interagency_list=in_interagency_list,
    )
    cf_1rub = compute_cashflow(
        obj,
        rules,
        scenario,
        base_unit_cost_thousand_rub=base_unit_cost_thousand_rub,
        use_preferential_loan=use_preferential_loan,
        contest_privatization_land=True,
        in_interagency_list=in_interagency_list,
        lot_acquisition_override_thousand_rub=0.0,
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
    walk_source = "manual_nir2_fallback"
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
            "risk_multiplier_uncapped": cf.risk_multiplier_uncapped,
            "loan_amount_mln": cf.loan_amount_mln,
            "equity_mln": cf.equity_mln,
            "loan_rate_pct": cf.loan_rate_pct,
            "post_grace_rate_pct": cf.post_grace_rate_pct,
            "grace_years_applied": cf.grace_years_applied,
            "loan_exceeds_limit": cf.loan_exceeds_limit,
            "zone_revenue_multiplier": cf.zone_revenue_multiplier,
            "annual_revenue_mln": cf.annual_revenue_mln,
            "annual_opex_mln": cf.annual_opex_mln,
            "annual_land_rent_mln": cf.annual_land_rent_mln,
            "annual_noi_mln": cf.annual_noi_mln,
            "annual_property_tax_base_mln": cf.annual_property_tax_base_mln,
            "property_tax_holiday_years": cf.property_tax_holiday_years,
            "property_tax_federal_exempt": cf.property_tax_federal_exempt,
            "exit_cap_rate_pct": cf.exit_cap_rate_pct,
            "terminal_value_mln": cf.terminal_value_mln,
            "pv_terminal_value_mln": cf.pv_terminal_value_mln,
            "npv_mln": cf.net_present_value_mln,
            "npv_with_tv_mln": cf.npv_with_tv_mln,
            "npv_with_tv_1rub_entry_mln": cf_1rub.npv_with_tv_mln,
            "unlevered_npv_mln": cf.unlevered_npv_mln,
            "unlevered_npv_with_tv_mln": cf.unlevered_npv_with_tv_mln,
            "npv_market_mln": cf_market.net_present_value_mln,
            "subsidy_npv_gain_mln": round(cf.net_present_value_mln - cf_market.net_present_value_mln, 1),
            "irr_pct": cf.irr_pct,
            "irr_with_tv_pct": cf.irr_with_tv_pct,
            "simple_payback_years": cf.simple_payback_years,
            "discounted_payback_years": cf.discounted_payback_years,
            "discounted_payback_with_tv_years": cf.discounted_payback_with_tv_years,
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
    best_cf = best["cashflow"]
    elig = best["eligibility"]
    low_capex = round(best_cf["restoration_capex_mln"] * 0.85)
    high_capex = round(best_cf["restoration_capex_mln"] * 1.15)
    return {
        "id": obj["kgiop_id"],
        "name": obj["name"],
        "address": obj["address"],
        "urban_zone": obj.get("urban_zone"),
        "area_sqm": obj["area_sqm"],
        "site_area_sqm": obj.get("site_area_sqm"),
        "land_use": obj.get("land_use"),
        "best_score_100": best["score_100"],
        "best_scenario_id": best["scenario_id"],
        "best_scenario": best["scenario_name"],
        "top_3_scenarios": [
            {
                "id": r["scenario_id"],
                "name": r["scenario_name"],
                "score_100": r["score_100"],
                "rate_pct": r["cashflow"]["loan_rate_pct"],
                "npv_mln": r["cashflow"]["npv_mln"],
                "npv_with_tv_mln": r["cashflow"]["npv_with_tv_mln"],
                "irr_with_tv_pct": r["cashflow"]["irr_with_tv_pct"],
                "subsidy_npv_gain_mln": r["cashflow"]["subsidy_npv_gain_mln"],
            }
            for r in ordered[:3]
        ],
        "all_scenarios": [
            {
                "id": r["scenario_id"],
                "name": r["scenario_name"],
                "score_100": r["score_100"],
                "rate_pct": r["cashflow"]["loan_rate_pct"],
                "npv_mln": r["cashflow"]["npv_mln"],
                "npv_with_tv_mln": r["cashflow"]["npv_with_tv_mln"],
                "irr_with_tv_pct": r["cashflow"]["irr_with_tv_pct"],
                "simple_payback_years": r["cashflow"]["simple_payback_years"],
                "subsidy_npv_gain_mln": r["cashflow"]["subsidy_npv_gain_mln"],
                "land_use_match": r["land_use_match"],
                "area_fit": r["area_fit"],
                "warnings": r["plain_notes"],
            }
            for r in ordered
        ],
        "restoration_range_mln": f"{low_capex}–{high_capex} млн руб.",
        "restoration_capex_mln": best_cf["restoration_capex_mln"],
        "total_investment_mln": best_cf["total_investment_mln"],
        "risk_multiplier_uncapped": best_cf["risk_multiplier_uncapped"],
        "grace_years_applied": best_cf["grace_years_applied"],
        "post_grace_rate_pct": best_cf["post_grace_rate_pct"],
        "property_tax_federal_exempt": best_cf["property_tax_federal_exempt"],
        "property_tax_holiday_years": best_cf["property_tax_holiday_years"],
        "best_npv_mln": best_cf["npv_mln"],
        "best_npv_with_tv_mln": best_cf["npv_with_tv_mln"],
        "best_npv_with_tv_1rub_entry_mln": best_cf["npv_with_tv_1rub_entry_mln"],
        "best_irr_with_tv_pct": best_cf["irr_with_tv_pct"],
        "best_simple_payback_years": best_cf["simple_payback_years"],
        "subsidy_npv_gain_mln": best_cf["subsidy_npv_gain_mln"],
        "walk_minutes_osm": best["walk_minutes_used"],
        "walk_station": best["walk_station"],
        "walk_source": best["walk_source"],
        "support_status": elig["status"],
        "support_note": elig["status_note"],
        "loan_limit_mln_rub": elig["loan_limit_mln_rub"],
        "months_needed": elig["months_needed"],
        "months_left": elig["months_left"],
        "fits_deadline_2030": elig["fits_deadline_2030"],
        "key_warnings": best["plain_notes"],
    }


def run_sensitivity_analysis(
    pilots: list[dict],
    scenarios: list[dict],
    rules: dict | None = None,
) -> list[dict]:
    """Проверяет устойчивость финмодели по трём осям: стоимость работ, ставка дисконтирования и доля кредита."""
    rules = rules or load_json("nir3_rules.json")
    sens_costs = rules["finance_defaults"].get(
        "sensitivity_base_unit_costs",
        {"low_q1": 90.0, "base_median": 110.0, "high_q3": 150.0},
    )
    rows: list[dict] = []
    # Берём лучший коммерчески-окупаемый сценарий для каждого пилота (или первый по выручке/пригодности)
    by_id = {s["id"]: s for s in scenarios}
    target_sc = {
        "490": by_id["boutique_hotel"],
        "1574": by_id["gastro_event"],
        "2110": by_id["wellness_retreat"],
        "2200": by_id["headquarters"],
    }
    for obj in pilots:
        sc = target_sc.get(obj["kgiop_id"], scenarios[0])
        for cost_label, base_cost in sens_costs.items():
            for disc in (16.0, 20.0, 24.0):
                for share in (0.50, 0.70, 0.80):
                    cf = compute_cashflow(
                        obj,
                        rules,
                        sc,
                        base_unit_cost_thousand_rub=float(base_cost),
                        use_preferential_loan=True,
                        credit_share_of_restoration=share,
                        discount_rate_pct_override=disc,
                    )
                    rows.append(
                        {
                            "object_id": obj["kgiop_id"],
                            "object_name": obj["name"],
                            "scenario_id": sc["id"],
                            "scenario_name": sc["name"],
                            "cost_case": cost_label,
                            "base_unit_cost_thousand_rub": float(base_cost),
                            "discount_rate_pct": disc,
                            "credit_share": share,
                            "restoration_capex_mln": cf.restoration_capex_mln,
                            "npv_mln": cf.net_present_value_mln,
                            "npv_with_tv_mln": cf.npv_with_tv_mln,
                            "irr_with_tv_pct": cf.irr_with_tv_pct,
                            "simple_payback_years": cf.simple_payback_years,
                        }
                    )
    return rows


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
        # Согласованность физических флагов аварийности с числом критериев
        if c < 3 and not is_crit:
            clone.setdefault("risk_flags", {})["emergency_structures"] = False
        elif is_crit:
            clone.setdefault("risk_flags", {})["emergency_structures"] = True
        eval_res = evaluate_object_for_scenario(
            clone, scenario, rules=rules, use_preferential_loan=True, in_interagency_list=in_list
        )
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
                "score_100": eval_res["score_100"],
                "rate_with_program_pct": cf_pref.loan_rate_pct,
                "restoration_capex_mln": cf_pref.restoration_capex_mln,
                "npv_with_program_mln": cf_pref.net_present_value_mln,
                "npv_with_tv_program_mln": cf_pref.npv_with_tv_mln,
                "npv_market_mln": cf_mkt.net_present_value_mln,
                "npv_gain_from_subsidy_mln": round(
                    cf_pref.net_present_value_mln - cf_mkt.net_present_value_mln, 1
                ),
            }
        )
    return rows
