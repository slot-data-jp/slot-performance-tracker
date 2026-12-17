"""Regression checks for trailing net difference, including missing days and swaps."""
import unittest
from build_site import build_diff_history, rolling_diff, build_number_monthly_totals

class RollingDiffTests(unittest.TestCase):
    def test_window_and_signed_sum(self):
        self.assertEqual(rolling_diff({
            "2026-11-16": 999, "2026-11-17": 1000,
            "2026-12-15": -400, "2026-12-16": 0,
            "2026-12-17": 999}, "2026-12-16"), (600, 3))

    def test_identity_and_duplicates(self):
        def row(machine, number, diff):
            return {"machine": machine, "number": number, "diff": str(diff)}
        history = build_diff_history({
            "2026-12-14": [row("A", "1", 100), row("A", "1", 100), row("A", "2", 500)],
            "2026-12-15": [row("B", "1", 999)],
            "2026-12-16": [row("A", "1", -20), row("A", "2", 50), row("B", "2", 90)]
        })
        self.assertEqual(rolling_diff(history[("A","1")], "2026-12-16"), (80, 2))
        self.assertEqual(rolling_diff(history[("A","2")], "2026-12-16"), (500, 1))
        self.assertEqual(rolling_diff({}, "2026-12-16"), (0, 0))

class MonthlyNumberTests(unittest.TestCase):
    def test_model_changes_month_boundary_and_missing(self):
        def row(machine, number, diff):
            return {"machine": machine, "number": number, "diff": diff}
        actual = build_number_monthly_totals({
            "2025-11-30": [row("A", "1", "999")],
            "2025-12-26": [row("A", "001", "3000"), row("A", "1", "3000")],
            "2025-12-27": [row("B", "1", "-1000"), row("B", "2", "0")],
            "2025-12-28": [row("B", "1", ""), row("C", "2", "500"), row("C", "2", "900")],
            "2026-01-01": [row("C", "1", "800")],
            "2026-01-02": [row("C", "1", "999")],
        }, "2026-01-01")
        self.assertEqual(actual, {"2025-12": {"1": (2000, 2), "2": (0, 1)}, "2026-01": {"1": (800, 1)}})


if __name__ == "__main__":
    unittest.main()
