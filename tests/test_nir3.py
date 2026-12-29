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
        # Потолок 1,60 снят в НИР 3 v2.2: для CAPEX используются только физические флаги (без двойного счёта правовых),
        # а полное произведение всех флагов доступно при physical_only=False
        kr_2110_full = nir3.uncapped_risk_coefficient(self.pilots[2]["risk_flags"], coeff, physical_only=False)
        kr_2200_full = nir3.uncapped_risk_coefficient(self.pilots[3]["risk_flags"], coeff, physical_only=False)
        self.assertGreater(kr_2110_full, 1.8)
        self.assertGreater(kr_2200_full, 2.0)
        kr_2110_phys = nir3.uncapped_risk_coefficient(self.pilots[2]["risk_flags"], coeff, physical_only=True)
        self.assertLess(kr_2110_phys, kr_2110_full)

        # Двухступенчатый кредит: 5 лет по 6%, далее пересчёт на остаток по 18%
        sched = nir3.build_two_stage_debt_schedule(100.0, 10, 6.0, 18.0, 5)
        self.assertEqual(len(sched), 10)
        self.assertGreater(sched[5][0], sched[4][0])  # скачок аннуитета на 6-й год

        # Налоговые льготы: 2110 федеральный (0%), 490 региональный >= 1 млрд:
        # 5 лет только при вложениях <= 3 лет, при 5-летней стройке -> 0 лет (ЗСПб № 81-11)
        fed_ex, fed_yrs = nir3.property_tax_holiday_years(self.pilots[2], 994.0, self.rules, work_years=4)
        self.assertTrue(fed_ex)
        self.assertEqual(fed_yrs, 0)
        reg_ex3, reg_yrs3 = nir3.property_tax_holiday_years(self.pilots[0], 2700.0, self.rules, work_years=3)
        self.assertFalse(reg_ex3)
        self.assertEqual(reg_yrs3, 5)
        reg_ex5, reg_yrs5 = nir3.property_tax_holiday_years(self.pilots[0], 2700.0, self.rules, work_years=5)
        self.assertFalse(reg_ex5)
        self.assertEqual(reg_yrs5, 0)

        # work_years для 1574 (30 мес.) -> округление вверх до 3 лет, на эксплуатацию остаётся 2 года льготы
        hotel = next(sc for sc in self.scenarios if sc["id"] == "boutique_hotel")
        cf_1574 = nir3.compute_cashflow(self.pilots[1], self.rules, hotel, use_preferential_loan=True)
        self.assertEqual(cf_1574.work_years, 3)
        self.assertEqual(cf_1574.grace_years_applied, 2)

        # У всех 4 пилотов (включая 2110 -> Левашово ж/д) есть реальный маршрут OSM
        walk = nir3.load_walkability()
        for oid in ("490", "1574", "2110", "2200"):
            rapid = walk["objects"][oid]["nearest_rapid_transit"]
            self.assertIsNotNone(rapid)
            self.assertGreater(len(rapid.get("route_coords", [])), 5)

    def test_portfolio_evolution_continuity_and_payload(self):
        from pathlib import Path

        import app as okn_app

        evo_path = Path(__file__).resolve().parents[1] / "data/reference/spb_portfolio_evolution.json"
        self.assertTrue(evo_path.exists())
        evo = json.loads(evo_path.read_text(encoding="utf-8"))
        kc = evo["kgiop_continuity"]
        self.assertEqual(kc["nir2_total"], 156)
        self.assertEqual(kc["nir3_2026_total"], 173)
        self.assertEqual(kc["common_count"] + kc["removed_count"], kc["nir2_total"])
        self.assertEqual(kc["common_count"] + kc["added_count"], kc["nir3_2026_total"])
        self.assertEqual(evo["domrf_nir3_2026"]["total"], 198)
        self.assertEqual(evo["kgiop_nir3_2026"]["new_template_columns_audit"]["checked"], 54)
        self.assertEqual(evo["kgiop_nir3_2026"]["new_template_columns_audit"]["completely_empty"], 54)
        self.assertEqual(evo["domrf_nir3_2026"]["fields_completeness"]["Макс. срок разработки ПД (блок Инвестор)"]["filled"], 96)
        self.assertEqual(set(evo["pilots_market_2026"].keys()), {"490", "1574", "2110", "2200"})
        # Гарантируем отсутствие ПДн в отслеживаемом JSON
        blob = evo_path.read_text(encoding="utf-8").lower()
        for forbidden in ("инн", "телефон", "email"):
            self.assertNotIn(forbidden, blob)

        payload = okn_app.build_nir3_payload()
        self.assertIsNotNone(payload["portfolio_evolution"])
        self.assertEqual(payload["portfolio_evolution"]["kgiop_continuity"]["common_count"], 155)

    def test_district_classification_key_landmarks(self):
        from scripts import analyze_spb_portfolio as asp

        # Проверяем точный point-in-polygon по 18 полигонам районов СПб (data/reference/spb_districts_osm.json)
        cases = [
            ("Апраксин двор, к. 57", "Садовая улица, дом 28-30, корпус 57", 59.929524, 30.325031, "Центральный"),
            ("Мариинский рынок", "Садовая улица, дом 28-30, корпус 3", 59.929885, 30.332343, "Центральный"),
            ("Конюшенное ведомство", "Конюшенная пл., 1", 59.941483, 30.326162, "Центральный"),
            ("Кресты (корпус)", "Арсенальная наб., 7, лит. К", 59.953056, 30.364171, "Калининский"),
            ("Чугунолитейный цех", "Большой Сампсониевский пр., 30", 59.966363, 30.341883, "Выборгский"),
            ("Дом Челищева (490)", "Вознесенский пр., 36, лит. А", 59.924669, 30.308716, "Адмиралтейский"),
            ("Особняк Мессонье (1574)", "Кожевенная линия, 38", 59.924124, 30.243003, "Василеостровский"),
            ("Дача Фаберже (2110)", "Песочное шоссе, 14", 60.115098, 30.231995, "Выборгский"),
            ("Детский сад (2200)", "Лесной пр., 37", 59.979067, 30.345951, "Выборгский"),
            ("Форт в Финском заливе (3506)", "г. Кронштадт, Финский залив, южный фарватер", 59.981, 29.740, "Кронштадтский"),
        ]
        for label, addr, lat, lon, expected in cases:
            got = asp.infer_district(addr, lat, lon, label)
            self.assertEqual(got, expected, f"{label}: ожидали {expected}, получили {got}")

    def test_github_pages_bundle_integrity_and_no_pii(self):
        from pathlib import Path

        from scripts import build_pages

        root = Path(__file__).resolve().parents[1]
        docs = root / "docs"
        for rel in (
            "index.html",
            "pages.css",
            "pages.js",
            "data/nir3_site_data.js",
            "photo-sources.md",
            ".nojekyll",
            "assets/fonts/golos-text-cyrillic.woff2",
            "assets/fonts/golos-text-latin.woff2",
            "assets/vendor/leaflet.js",
            "assets/vendor/leaflet.css",
            "assets/photos/490.webp",
            "assets/photos/1574.webp",
            "assets/photos/2110.webp",
            "assets/photos/2200.webp",
        ):
            p = docs / rel
            self.assertTrue(p.exists(), f"Отсутствует файл GitHub Pages: docs/{rel}")
            if rel != ".nojekyll":
                self.assertGreater(p.stat().st_size, 100, f"Пустой файл: docs/{rel}")

        ok, errs = build_pages.check_bundle_text((docs / "data/nir3_site_data.js").read_text(encoding="utf-8"))
        self.assertTrue(ok, f"Проверка бандла Pages не пройдена: {errs}")


if __name__ == "__main__":
    unittest.main()
