"""Прямые unit-тесты базовых модулей finance, scoring и stats."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from src import finance, scoring, stats  # noqa: E402


class CoreModulesTest(unittest.TestCase):
    def test_finance_wear_and_risk_cap(self):
        coeff = finance.load_coefficients()
        self.assertEqual(
            finance.wear_coefficient(0, True, coeff),
            coeff["wear"]["values"]["critical_7_9"],
        )
        with self.assertRaises(ValueError):
            finance.wear_coefficient(1, False, coeff)

        max_flags = {
            "survey": "no_interior_access",
            "emergency_structures": True,
            "overdue": True,
            "litigation": True,
        }
        self.assertLessEqual(
            finance.risk_coefficient(max_flags, coeff),
            coeff["risk"]["cap"],
        )

    def test_finance_compute_zero_revenue_gives_inf_payback(self):
        coeff = finance.load_coefficients()
        obj = {
            "criteria_confirmed": 4,
            "has_critical_criteria": False,
            "area_sqm": 1000.0,
            "cadastral_value_building_rub": 10_000_000.0,
            "cadastral_value_plot_rub": 5_000_000.0,
            "revenue_per_sqm_year_thousand_rub": 0.0,
            "indicators": {"5.1": "facades"},
            "risk_flags": {"survey": "visual_accessible"},
        }
        res = finance.compute(obj, 100.0, coeff)
        self.assertGreater(res.capex_rub, 0)
        self.assertEqual(res.payback_years, float("inf"))

    def test_scoring_normalize_and_missing_redistribution(self):
        criteria = scoring.load_criteria()
        g1 = criteria["groups"][0]
        ind_cat = next(i for i in g1["indicators"] if i["scale"] == "categorical")
        self.assertIsNone(scoring.normalize(ind_cat, None))
        with self.assertRaises(ValueError):
            scoring.normalize(ind_cat, "__unknown__")

        # Пустой набор должен помечать все группы как усечённые и давать 0.0
        empty = scoring.aggregate({}, criteria)
        self.assertEqual(empty.iip, 0.0)
        self.assertEqual(len(empty.truncated_groups), len(criteria["groups"]))

        # as_row содержит IIP и все группы
        row = empty.as_row()
        self.assertIn("IIP", row)
        for g in criteria["groups"]:
            self.assertIn(g["id"], row)

    def test_stats_counts_completeness_and_case_inconsistencies(self):
        records = [
            {"cat": "Да", "area": 100.0, "applicability": "applicable", "applicability_flags": ["f1"], "regime": "A"},
            {"cat": "да", "area": 200.0, "applicability": "applicable", "applicability_flags": ["f1"], "regime": "A"},
            {"cat": "Нет", "area": 300.0, "applicability": "excluded", "applicability_flags": ["f2"], "regime": ""},
            {"cat": None, "area": None, "applicability": "applicable", "applicability_flags": [], "regime": "B"},
        ]
        c_norm = stats.counts(records, "cat", normalize_case=True)
        self.assertEqual(c_norm["да"], 2)
        self.assertEqual(c_norm["нет данных"], 1)

        num = stats.numeric_summary(records, "area")
        self.assertEqual(num["n"], 3)
        self.assertEqual(num["missing"], 1)
        self.assertEqual(num["median"], 200.0)

        comp = stats.completeness(records, ["cat"])
        self.assertEqual(comp["cat"]["present"], 2)
        self.assertEqual(comp["cat"]["missing"], 2)

        incons = stats.case_inconsistencies(records, "cat")
        self.assertIn("да", incons)

        app_sum = stats.applicability_summary(records)
        self.assertEqual(app_sum["total"], 4)
        self.assertEqual(app_sum["share_applicable"], 75.0)

        reg = stats.regime_summary(records)
        self.assertEqual(reg["не определен"], 1)


if __name__ == "__main__":
    unittest.main()
