import json
import unittest

from src import nir3, scenarios as s


class Nir3Test(unittest.TestCase):
    def setUp(self):
        self.rules = nir3.load_json("nir3_rules.json")
        self.scenarios = nir3.load_json("adaptation_scenarios.json")["scenarios"]
        self.pilots = nir3.load_json("pilot_objects.json")["objects"]

    def test_tau_b_handles_base_ties(self):
        # Проверяем общую функцию s.kendall_tau_b на связках только в базе и на общих связках.
        import math

        tau_base_tie = s.kendall_tau_b([1, 1, 3, 4], [1, 2, 3, 4])
        # Эталон для [1, 1, 3, 4] vs [1, 2, 3, 4]: C=5, D=0, tx_only=1, ty_only=0 -> 5 / sqrt(5*6)
        self.assertAlmostEqual(tau_base_tie, 5 / math.sqrt(30), places=9)

        tau_joint_tie = s.kendall_tau_b([1, 1, 1, 2, 3], [1, 1, 2, 2, 3])
        # Эталон для [1, 1, 1, 2, 3] vs [1, 1, 2, 2, 3]: C=6, D=0, tx_only=2, ty_only=1, t_both=1 -> 6 / sqrt(7*8)
        self.assertAlmostEqual(tau_joint_tie, 6 / math.sqrt(56), places=9)

        try:
            from scipy.stats import kendalltau

            self.assertAlmostEqual(
                tau_joint_tie,
                kendalltau([1, 1, 1, 2, 3], [1, 1, 2, 2, 3], variant="b").statistic,
                places=9,
            )
        except ImportError:
            pass

        # Плюс проверяем, что сценарий с нулевой амплитудой даёт ровно 1.0
        res = s.experiment(count=10, amplitude=0.0)
        self.assertTrue(all(r["kendall_tau_b"] == 1 for r in res["samples"]))

    def test_domrf_threshold_zero_one_two_three(self):
        obj = self.pilots[1]  # 1574, площадь 431.3 м²
        r0 = nir3.check_domrf_eligibility(obj, 0, False, self.rules)
        r1 = nir3.check_domrf_eligibility(obj, 1, False, self.rules)
        r2_no_list = nir3.check_domrf_eligibility(obj, 2, False, self.rules, in_interagency_list=False)
        r2_in_list = nir3.check_domrf_eligibility(obj, 2, False, self.rules, in_interagency_list=True)
        r3 = nir3.check_domrf_eligibility(obj, 3, False, self.rules)
        rcrit = nir3.check_domrf_eligibility(obj, 0, True, self.rules)

        self.assertFalse(r0["eligible"])
        self.assertFalse(r1["eligible"])
        self.assertFalse(r2_no_list["eligible"])
        self.assertEqual(r2_no_list["status"], "условно")
        self.assertTrue(r2_in_list["eligible"])
        self.assertTrue(r3["eligible"])
        self.assertTrue(rcrit["eligible"])

    def test_mkd_excluded_from_domrf_credit(self):
        mkd = dict(self.pilots[1], is_mkd=True)
        res = nir3.check_domrf_eligibility(mkd, 5, False, self.rules)
        self.assertFalse(res["eligible"])
        self.assertEqual(res["status"], "не проходит")

    def test_threshold_jump_strictly_at_two_with_list(self):
        obj = self.pilots[1]
        hotel = next(sc for sc in self.scenarios if sc["id"] == "boutique_hotel")
        rows = {r["case"]: r for r in nir3.criteria_threshold_experiment(obj, hotel, self.rules)}
        self.assertEqual(rows["1 крит."]["npv_gain_from_subsidy_mln"], 0.0)
        self.assertEqual(rows["2 крит."]["npv_gain_from_subsidy_mln"], 0.0)
        self.assertGreater(rows["2 крит. (в перечне)"]["npv_gain_from_subsidy_mln"], 0.0)
        self.assertGreater(rows["3 крит."]["npv_gain_from_subsidy_mln"], 0.0)

    def test_eight_scenarios_and_loan_limit_check(self):
        self.assertEqual(len(self.scenarios), 8)
        ids = {sc["id"] for sc in self.scenarios}
        self.assertIn("museum", ids)
        self.assertIn("gallery", ids)
        self.assertIn("boutique_hotel", ids)
        self.assertIn("wellness_retreat", ids)

        # Для 490 (7352 м²) проверяем срабатывание лимита 2 млрд руб.
        big = self.pilots[0]
        hotel = next(sc for sc in self.scenarios if sc["id"] == "boutique_hotel")
        res = nir3.evaluate_object_for_scenario(big, hotel, rules=self.rules)
        self.assertEqual(res["eligibility"]["loan_limit_mln_rub"], 2000.0)
        self.assertTrue(0 <= res["score_100"] <= 100)

    def test_zone_multipliers_terminal_value_and_irr(self):
        retreat = next(sc for sc in self.scenarios if sc["id"] == "wellness_retreat")
        hotel = next(sc for sc in self.scenarios if sc["id"] == "boutique_hotel")
        center = self.pilots[0]     # 490 -> historic_center
        periphery = self.pilots[2]  # 2110 -> suburb_periphery

        self.assertEqual(nir3.resolve_zone_multiplier(center, hotel, self.rules), 1.0)
        self.assertLess(nir3.resolve_zone_multiplier(periphery, hotel, self.rules), 1.0)
        # Для ретрита пригород — целевая зона (1.0)
        self.assertEqual(nir3.resolve_zone_multiplier(periphery, retreat, self.rules), 1.0)

        cf = nir3.compute_cashflow(center, self.rules, hotel, use_preferential_loan=True)
        self.assertGreater(cf.terminal_value_mln, 0.0)
        self.assertGreater(cf.npv_with_tv_mln, cf.net_present_value_mln)

        # Эталонная проверка IRR: -100, +110 -> 10%
        self.assertAlmostEqual(nir3.compute_irr([-100.0, 110.0]), 10.0, places=2)
        self.assertIsNone(nir3.compute_irr([-100.0, -50.0]))

    def test_sensitivity_analysis_and_artifacts_integrity(self):
        from pathlib import Path

        import run_nir3
        from scripts import analyze_spb_portfolio

        rows = nir3.run_sensitivity_analysis(self.pilots, self.scenarios, self.rules)
        # 4 пилота * 3 цены * 3 ставки * 3 доли кредита = 108 строк
        self.assertEqual(len(rows), 108)

        root = Path(__file__).resolve().parents[1]
        # 6 закоммиченных PNG-рисунков обязаны присутствовать всегда
        for rel in [
            "results/figures/fig01_spb_okn_spatial_map.png",
            "results/figures/fig02_pilots_walkability_osm.png",
            "results/figures/fig03_procurement_cost_calibration.png",
            "results/figures/fig04_scenarios_suitability_matrix.png",
            "results/figures/fig05_criteria_threshold_subsidy.png",
            "results/figures/fig06_urbanomy_crosscheck_ser.png",
        ]:
            p = root / rel
            self.assertTrue(p.exists() and p.stat().st_size > 100, f"Отсутствует или пуст: {rel}")

        # В чистом CI-чекауте results/*.csv|json не хранятся в git: пересоздаём их
        if not (root / "results/nir3_scenarios_matrix.csv").exists():
            run_nir3.main()
        if not (root / "results/nir3_spb_portfolio_summary.json").exists():
            analyze_spb_portfolio.main()

        for rel in [
            "results/nir3_scenarios_matrix.csv",
            "results/nir3_criteria_threshold.csv",
            "results/nir3_procurement_calibration.csv",
            "results/nir3_sensitivity.csv",
            "results/nir3_human_cards.json",
            "results/nir3_spb_156_classified.csv",
            "results/nir3_spb_portfolio_summary.json",
        ]:
            p = root / rel
            self.assertTrue(p.exists() and p.stat().st_size > 100, f"Отсутствует или пуст: {rel}")

        # Проверка payload /api/nir3
        import app as okn_app

        payload = okn_app.build_nir3_payload()
        self.assertEqual(len(payload["cards"]), 4)
        self.assertEqual(len(payload["matrix"]), 32)
        self.assertEqual(len(payload["spb_156"]), 156)

        # Артефакты Urbanomy требуют внешней библиотеки вне requirements.txt CI — проверяем при наличии
        for rel in [
            "results/nir3_urbanomy_comparison.csv",
            "results/nir3_urbanomy_summary.json",
        ]:
            p = root / rel
            if p.exists():
                self.assertGreater(p.stat().st_size, 100, f"Пустой файл: {rel}")
                self.assertIsNotNone(payload["urbanomy"])

    def test_uncapped_risk_two_stage_debt_taxes_and_all_osm_routes(self):
        from src import finance

        coeff = finance.load_coefficients()
        # Потолок 1,60 снят в НИР 3: 2110 и 2200 имеют полное произведение > 1,60
        kr_2110 = nir3.uncapped_risk_coefficient(self.pilots[2]["risk_flags"], coeff)
        kr_2200 = nir3.uncapped_risk_coefficient(self.pilots[3]["risk_flags"], coeff)
        self.assertGreater(kr_2110, 1.8)
        self.assertGreater(kr_2200, 2.0)

        # Двухступенчатый кредит: 5 лет по 6%, далее пересчёт на остаток по 18%
        sched = nir3.build_two_stage_debt_schedule(100.0, 10, 6.0, 18.0, 5)
        self.assertEqual(len(sched), 10)
        self.assertGreater(sched[5][0], sched[4][0])  # скачок аннуитета на 6-й год

        # Налоговые льготы: 2110 федеральный (0%), 490 региональный >= 1 млрд (5 лет)
        fed_ex, fed_yrs = nir3.property_tax_holiday_years(self.pilots[2], 994.0, self.rules)
        self.assertTrue(fed_ex)
        self.assertEqual(fed_yrs, 0)
        reg_ex, reg_yrs = nir3.property_tax_holiday_years(self.pilots[0], 2700.0, self.rules)
        self.assertFalse(reg_ex)
        self.assertEqual(reg_yrs, 5)

        # У всех 4 пилотов (включая 2110 -> Левашово ж/д) есть реальный маршрут OSM
        walk = nir3.load_walkability()
        for oid in ("490", "1574", "2110", "2200"):
            rapid = walk["objects"][oid]["nearest_rapid_transit"]
            self.assertIsNotNone(rapid)
            self.assertGreater(len(rapid.get("route_coords", [])), 5)


if __name__ == "__main__":
    unittest.main()
