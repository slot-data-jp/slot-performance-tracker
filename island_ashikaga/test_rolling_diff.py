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


class HistoricalCategoryTests(unittest.TestCase):
    def test_multiple_tables_and_scope(self):
        from bs4 import BeautifulSoup
        from collect_monthly_history import parse_category
        soup=BeautifulSoup("""<h1>2025/12/26 アイランド足利店</h1>
        <h2>L東京喰種 データ一覧</h2>
        <table><tr><th>台番</th><th>差枚</th></tr><tr><td>593</td><td>-28</td></tr></table>
        <table><tr><th>台番</th><th>差枚</th></tr><tr><td>594</td><td>-1,329</td></tr></table>
        <h2>別機種 データ一覧</h2>
        <table><tr><th>台番</th><th>差枚</th></tr><tr><td>595</td><td>999</td></tr></table>""","html.parser")
        self.assertEqual(parse_category(soup,"2025-12-26","L東京喰種"),{"593":-28,"594":-1329})


class DataQualityTests(unittest.TestCase):
    def row(self, number, diff, expected=None):
        return {"machine":"A","number":str(number),"diff":diff,
                "report_url":"https://min-repo.com/123/",
                "expected_included":expected}

    def test_partial_and_exact_source_count(self):
        from data_quality import inspect, full_candidate
        positive=[self.row(i,100) for i in range(1,251)]
        self.assertFalse(full_candidate(positive))
        self.assertFalse(full_candidate([self.row(1,-10),self.row(2,"")],archive=True))
        self.assertTrue(full_candidate([self.row(1,0,2),self.row(2,0,2)]))
        self.assertFalse(full_candidate([self.row(1,-10,2)]))
        self.assertFalse(full_candidate([self.row(1,-10),self.row(1,-10)],archive=True))
        self.assertEqual(inspect([self.row(1,0),self.row(2,None)]).numeric,1)

    def test_missing_report_restored_without_network(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from data_quality import generate_missing_report
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            rows=[self.row(1,100,2),self.row(2,-20,2)]
            self.assertTrue(generate_missing_report(root,"2026-12-01",rows,"https://min-repo.com/123/"))
            path=root/"output/2026-12-01.md"
            self.assertIn("1番台 +100枚",path.read_text())
            self.assertNotIn("2番台",path.read_text())
            self.assertFalse(generate_missing_report(root,"2026-12-01",rows,"https://min-repo.com/123/"))

    def test_archive_merge_preserves_prior_value(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from collect_monthly_history import save_archive
        with TemporaryDirectory() as tmp, patch("collect_monthly_history.ARCHIVE",Path(tmp)), patch("collect_monthly_history.ROOT",Path(tmp)):
            url="https://min-repo.com/123/"
            rows=[{"machine":"A","number":321,"diff":-10,"expected_included":2},
                  {"machine":"A","number":322,"diff":None,"expected_included":2}]
            save_archive("2026-12-01",rows,url)
            result=save_archive("2026-12-01",[
                dict(rows[0],diff=None),dict(rows[1],diff=20)],url)
            self.assertEqual([r["diff"] for r in result],[-10,20])
            with self.assertRaises(ValueError):
                save_archive("2026-12-01",[dict(rows[0],diff=99),dict(rows[1],diff=20)],url)

    def test_source_count_and_wrong_day(self):
        from bs4 import BeautifulSoup
        from collect_monthly_history import parse_full
        top=BeautifulSoup("<h1>2026/12/01 アイランド足利店</h1><table><tr><th>勝率</th><td>1/2</td></tr></table>","html.parser")
        full=BeautifulSoup("<h1>2026/12/01 アイランド足利店</h1><h2>全台データ一覧</h2><table><tr><th>機種</th><th>台番</th><th>差枚</th></tr><tr><td>A</td><td>321</td><td>0</td></tr><tr><td>A</td><td>322</td><td>-</td></tr></table>","html.parser")
        rows=parse_full(top,full,"2026-12-01")
        self.assertEqual([r["diff"] for r in rows],[0,None])
        self.assertEqual(rows[0]["expected_included"],2)
        with self.assertRaises(ValueError):
            parse_full(top,full,"2025-12-01")
        full.find_all("tr")[-1].decompose()
        with self.assertRaises(ValueError):
            parse_full(top,full,"2026-12-01")

    def test_retry_cooldown_and_legacy_records(self):
        from collect_monthly_history import retry_ready, defer, retry_count
        self.assertTrue(retry_ready(3))
        self.assertFalse(retry_ready(defer(3)))
        self.assertEqual(retry_count(defer(3)),4)

class SignedRecoveryTests(unittest.TestCase):
    def test_rotation_prioritizes_missing_days(self):
        from backfill_history import next_dates
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"monthly_history").mkdir()
            days=[f"2026-12-{n}" for n in range(31,25,-1)]
            for day in days[:4]:
                (root/"monthly_history"/f"{day}.csv").write_text("number,diff\n603,\n")
            batch=next_dates(root,days,days[0],{})
            self.assertEqual(batch,days[:2:-1])
            self.assertEqual(next_dates(root,days,days[0],{d:1 for d in batch})[:2],days[2:0:-1])

    def test_negative_sign_and_missing_marker(self):
        from bs4 import BeautifulSoup
        from collect_monthly_history import signed_text, merge_signed
        cells=BeautifulSoup("<td>−2,559枚</td><td>－９３１</td><td>-</td>","html.parser").find_all("td")
        self.assertEqual([signed_text(c) for c in cells],["-2559","-931","-"])
        row={"machine":"A","number":603,"diff":None}
        self.assertEqual(merge_signed([row],[dict(row,diff=-2559)])[0]["diff"],-2559)
        self.assertIsNone(merge_signed([row],[row])[0]["diff"])
        with self.assertRaises(ValueError):
            merge_signed([row],[dict(row,number=604,diff=-2)])
        with self.assertRaises(ValueError):
            merge_signed([dict(row,diff=0)],[dict(row,diff=-2559)])

class ReconciliationTests(unittest.TestCase):
    def test_history_only_and_conflict(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from data_quality import snapshot, audit, START
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"history").mkdir()
            (root/"monthly_history").mkdir()
            d=START.isoformat()
            h=root/f"history/{d}.csv"
            h.write_text("machine,number,diff\nA,321,18\n")
            info=audit(root,START)
            self.assertEqual((info["missing"],info["partial"],info["positive"]),(0,1,1))
            path=root/f"monthly_history/{d}.csv"
            path.write_text("machine,number,diff\nA,321,\nB,322,-20\nC,323,0\n")
            info=audit(root,START)
            self.assertEqual((info["numeric"],info["negative"],info["zero"]),(3,1,1))
            h.write_text("machine,number,diff\nB,322,100\n")
            rows,full,conflicts=snapshot(root,d)
            self.assertEqual((rows[1]["diff"],full,conflicts),("",False,1))

    def test_incomplete_report_still_lists_positive_rows(self):
        from build_site import positive_report
        rows = [{"machine":"A","number":str(n),"diff":v}
                for n,v in enumerate(["", "0", "-10", "1250", "25"], 321)]
        result = positive_report("2026-12-31",rows)
        self.assertEqual(result.count("番台"),2)
        self.assertIn("324番台 +1,250枚",result)
        self.assertIn("325番台 +25枚",result)
        self.assertNotIn("323番台",result)

    def test_machine_history_signed_dates_and_identity(self):
        from bs4 import BeautifulSoup
        from collect_monthly_history import unit_values
        page=BeautifulSoup("""<h1>2027/1/1 アイランド足利店</h1>
        <a>A のデータ一覧に戻る</a><h3>321番台 過去10日間データ</h3>
        <table><tr><th>日付</th><th>差枚</th></tr>
        <tr><td>1/1(金)</td><td>-</td></tr>
        <tr><td>12/31(木)</td><td>−1,200</td></tr>
        <tr><td>12/30(水)</td><td>0</td></tr>
        <tr><td>12/3(木)</td><td>500</td></tr></table>""","html.parser")
        self.assertEqual(unit_values(page,"2027-01-01","321","A"),{"2026-12-31":-1200,"2026-12-30":0})
        for pair in (("322","A"),("321","B")):
            with self.assertRaises(ValueError):
                unit_values(page,"2027-01-01",*pair)

    def test_saved_source_precedes_ranking_request(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from collect_monthly_history import report_url
        with TemporaryDirectory() as tmp, patch("collect_monthly_history.ROOT",Path(tmp)), patch("collect_monthly_history.fetch") as net:
            day = "2026-12-29"
            path = Path(tmp)/"monthly_history"/f"{day}.csv"
            path.parent.mkdir()
            path.write_text("report_url\nhttps://min-repo.com/3557309/\n")
            self.assertEqual(report_url(None,day),"https://min-repo.com/3557309/")
            path = Path(tmp)/"all_machines"/path.name
            path.parent.mkdir()
            path.write_text("report_url\nhttps://min-repo.com/123/\n")
            with self.assertRaises(ValueError):
                report_url(None,day)
            net.assert_not_called()

    def test_verified_ordered_page(self):
        from bs4 import BeautifulSoup
        from unittest.mock import patch
        from collect_monthly_history import read_full
        url="https://min-repo.com/123/?kishu=all"
        page=BeautifulSoup('<a href="?kishu=all&amp;sort=num">台番順</a>',"html.parser")
        row={"machine":"A","number":321,"diff":None}
        with patch("collect_monthly_history.fetch",return_value=page) as fetched, patch(
                "collect_monthly_history.parse_full",side_effect=[[row],[dict(row,diff=-201)]]):
            result=read_full(None,url,"2026-12-26",page)
            self.assertEqual(result[0]["diff"],-201)
            self.assertEqual(fetched.call_args.args[1],url+"&sort=num")

if __name__ == "__main__":
    unittest.main()
