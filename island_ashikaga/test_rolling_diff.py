"""Regression checks for trailing net difference, including missing days and swaps."""
import unittest
from build_site import build_diff_history, rolling_diff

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

if __name__ == "__main__":
    unittest.main()
