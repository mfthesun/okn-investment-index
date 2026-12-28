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


if __name__ == "__main__":
    unittest.main()
