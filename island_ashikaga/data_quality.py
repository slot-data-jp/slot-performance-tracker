"""Local-only integrity checks and regeneration. No network requests."""
from __future__ import annotations
import csv
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
START = date(2025, 12, 26)
JST = timezone(timedelta(hours=9))
EXCLUDE = ("ジャグラー", "沖ドキ")

def read_rows(path):
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except (OSError, csv.Error, UnicodeError):
        return []

@dataclass
class Quality:
    rows: int
    numeric: int
    negative: int
    invalid: int
    duplicates: int
    excluded: int
    expected: int | None
    keys: set
    @property
    def intact(self):
        return bool(self.rows and not (self.invalid or self.duplicates or self.excluded))
    @property
    def signed(self):
        return self.intact and self.numeric == self.rows
    @property
    def source_count_verified(self):
        return self.signed and self.expected == self.rows

def inspect(rows):
    numbers, keys, expected = set(), set(), set()
    numeric = negative = invalid = duplicates = excluded = 0
    for row in rows:
        m, n, d = (str(row.get(k) or "").strip() if row.get(k) != 0 else "0" for k in ("machine", "number", "diff"))
        if not m or not re.fullmatch(r"\d+", n) or int(n) <= 0:
            invalid += 1
            continue
        n = int(n)
        if n in numbers:
            duplicates += 1
        numbers.add(n)
        if any(k in m for k in EXCLUDE):
            excluded += 1
        if re.fullmatch(r"[+-]?\d+", d):
            numeric += 1
            v = int(d)
            negative += v < 0
            keys.add((m, n, v))
        elif d:
            invalid += 1
        e = row.get("expected_included")
        if e not in (None, ""):
            try:
                expected.add(int(e))
            except (ValueError, TypeError):
                invalid += 1
    count = next(iter(expected)) if len(expected) == 1 and all(str(r.get("expected_included") or "") for r in rows) else None
    if len(expected) > 1 or (count is not None and count != len(rows)):
        invalid += 1
    return Quality(len(rows), numeric, negative, invalid, duplicates, excluded, count, keys)

def full_candidate(rows, *, archive=False):
    """Legacy snapshots are only candidates, not independent proof of coverage."""
    q = inspect(rows)
    if q.source_count_verified:
        return True
    # Older historical reports were accepted with the source's row count.
    # Positive-only files and tiny/damaged daily files must never be called full.
    return q.signed and q.negative > 0 and (archive or q.rows >= 250)

def source_url(rows):
    urls={r.get("report_url") for r in rows}
    if len(urls)!=1 or not next(iter(urls)):
        return None
    u=next(iter(urls))
    parsed=urlsplit(u)
    if parsed.scheme=="https" and parsed.netloc=="min-repo.com" and re.fullmatch(r"/\d+/",parsed.path) and not parsed.query and not parsed.fragment:
        return u
    return None

def day_complete(root, day):
    full = read_rows(root / "all_machines" / f"{day}.csv")
    hist = inspect(read_rows(root / "history" / f"{day}.csv"))
    q = inspect(full)
    return (full_candidate(full) and bool(source_url(full)) and hist.signed and hist.keys == q.keys
            and hist.rows == q.rows and (root / "output" / f"{day}.md").is_file())

def archive_complete(root, day):
    full=read_rows(root/"all_machines"/f"{day}.csv")
    archived=read_rows(root/"monthly_history"/f"{day}.csv")
    return ((full_candidate(full) and bool(source_url(full))) or
            (full_candidate(archived,archive=True) and bool(source_url(archived))))

def generate_missing_report(root, day, rows, url):
    """Regenerate only missing Markdown; never fabricate event or installation data."""
    if not full_candidate(rows, archive=True):
        raise ValueError("Incomplete data cannot generate a complete report")
    out = root / "output" / f"{day}.md"
    if out.exists():
        return False
    grouped = {}
    for row in rows:
        if int(row["diff"]) > 0:
            grouped.setdefault(row["machine"], []).append(row)
    lines = [f"# アイランド足利店｜{day} 前日プラス台", "",
             "※保存済み差枚から復元。新台・イベント情報は未確認。", ""]
    for m, group in sorted(grouped.items(), key=lambda item: (-max(int(r["diff"]) for r in item[1]), item[0])):
        lines.append(f"## {m}")
        for row in sorted(group, key=lambda r: (-int(r["diff"]), int(r["number"]))):
            lines.append(f'- {row["number"]}番台 +{int(row["diff"]):,}枚　（過去30日で0回プラス差枚 ）')
        lines.append("")
    lines.extend([f"合計：{sum(map(len,grouped.values()))}台", f"データ元：{url}"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines)+"\n", encoding="utf-8")
    return True

def regenerate_reports(root=ROOT):
    created = []
    for path in sorted((root / "all_machines").glob("????-??-??.csv")):
        rows = read_rows(path)
        url=source_url(rows)
        if full_candidate(rows) and url:
            if generate_missing_report(root, path.stem, rows, url):
                created.append(path.stem)
    return created

def snapshot(root, day):
    """Use the same signed observations for the audit, daily pages and monthly totals."""
    full, archive, hist = (read_rows(root/folder/f"{day}.csv")
                           for folder in ("all_machines", "monthly_history", "history"))
    daily_complete = full_candidate(full) and bool(source_url(full))
    rows = full if daily_complete else archive or full or hist
    if not rows:
        return [], False, 0
    complete = daily_complete or bool(archive and full_candidate(archive, archive=True) and source_url(archive))
    if not inspect(rows).intact:
        return rows, False, 0
    # A history-only file is a partial list. It cannot prove an all-machine count.
    by_number = {int(r["number"]):dict(r) for r in rows}
    conflicts = set()
    for other in (full, archive, hist):
        if other is rows or not other:
            continue
        if not inspect(other).intact:
            conflicts.add("invalid")
            continue
        for r in other:
            n = int(r["number"])
            old = by_number.get(n)
            if old is None or old["machine"] != r["machine"] or (
                old.get("report_url") and r.get("report_url") and old["report_url"] != r["report_url"]):
                conflicts.add(n)
                continue
            if r.get("diff") in ("",None):
                continue
            if old.get("diff") in ("",None):
                old["diff"] = r["diff"]
            elif int(old["diff"]) != int(r["diff"]):
                conflicts.add(n)
    for n in conflicts:
        if n in by_number:
            by_number[n]["diff"] = ""
    return list(by_number.values()), complete and not conflicts, len(conflicts)


def audit(root=ROOT, end=None):
    end = end or datetime.now(JST).date()-timedelta(days=1)
    result = {"start":START.isoformat(), "end":end.isoformat(), "complete_candidates":0,
              "source_count_verified":0, "partial":0,"missing":0,"records":0,"numeric":0,
              "missing_values":0,"conflicts":0,"positive":0,"negative":0,"zero":0,"recent_incomplete":[],"days":{}}
    for i in range(max(0,(end-START).days+1)):
        day = (START+timedelta(days=i)).isoformat()
        rows, complete, conflicts = snapshot(root, day)
        q = inspect(rows)
        status = "complete_candidate" if complete else ("partial" if rows else "missing")
        result[{"complete_candidate":"complete_candidates","partial":"partial","missing":"missing"}[status]] += 1
        result["source_count_verified"] += bool(q.source_count_verified and source_url(rows))
        result["records"] += q.rows
        result["numeric"] += q.numeric
        result["missing_values"] += q.rows-q.numeric
        positive = sum(v>0 for _,_,v in q.keys)
        zero = sum(v==0 for _,_,v in q.keys)
        result["positive"] += positive
        result["negative"] += q.negative
        result["zero"] += zero
        result["conflicts"] += conflicts
        result["days"][day] = {"conflicts":conflicts,"positive":positive,"zero":zero,"missing_values":q.rows-q.numeric,"status":status,"rows":q.rows,"numeric":q.numeric,"negative":q.negative,"source_count_verified":bool(q.source_count_verified and source_url(rows)),"invalid":q.invalid,"duplicates":q.duplicates}
        if i >= (end-START).days-29 and not day_complete(root,day):
            result["recent_incomplete"].append(day)
    return result

if __name__ == "__main__":
    import sys
    if "--regenerate" in sys.argv:
        print("Regenerated reports:", ", ".join(regenerate_reports()) or "none")
    else:
        result=audit()
        target=ROOT/"output"/"integrity.json"
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print(json.dumps({k:v for k,v in result.items() if k!="days"},ensure_ascii=False))
        if result["recent_incomplete"]:
            raise SystemExit(1)
