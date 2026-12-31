from __future__ import annotations

import csv
import calendar
import json
import html as html_lib
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import markdown
from data_quality import full_candidate, inspect, read_rows, source_url, audit
from urllib.parse import urlsplit, parse_qs, urlencode, urlunsplit

ROOT = Path(__file__).resolve().parent
REPORT_DIR = ROOT / "output"
SITE_DIR = ROOT.parent / "site"
REPORTS_DIR = SITE_DIR / "reports"
ALL_DATA_DIR = ROOT / "all_machines"
HISTORY_DIR = ROOT / "history"
ALL_DIR = SITE_DIR / "all"

CSS = """
:root{color-scheme:light;--bg:#f4f6fa;--card:#fff;--ink:#172033;--muted:#64748b;--line:#e5eaf1;--accent:#2563eb;--green:#07834e}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI","Noto Sans JP",sans-serif;line-height:1.7}
header{background:#111827;color:#fff;padding:30px 20px}header .wrap,main{max-width:980px;margin:auto}header h1{font-size:clamp(22px,4vw,32px);margin:0 0 5px}header p{margin:0;color:#cbd5e1}
main{padding:24px 16px 60px}.panel{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:22px;margin:0 0 18px;box-shadow:0 5px 20px #0f172a08}
h2{font-size:20px;margin:0 0 14px}.meta{color:var(--muted);font-size:13px}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.report-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px}
.report-link{display:block;padding:14px 16px;border:1px solid var(--line);border-radius:12px;background:#fff;color:var(--ink)}
.report-link:hover{border-color:var(--accent);text-decoration:none;background:#f8fbff}
.report-link strong{display:block;font-size:17px}.report-link span{font-size:13px;color:var(--muted)}
nav{margin:0 0 16px}.back{display:inline-block;padding:8px 12px;border-radius:9px;background:#e8efff}
article h1{font-size:24px;line-height:1.4}article h2{margin-top:28px;padding-bottom:8px;border-bottom:1px solid var(--line)}
article h3{font-size:18px;margin-top:22px}
article ul{list-style:none;padding:0;display:grid;gap:10px}
article li{margin:0;padding:13px 15px;background:#f8fafc;border:1px solid var(--line);border-radius:12px}
.machine-summary{display:flex;align-items:baseline;flex-wrap:wrap;gap:8px 12px;margin-bottom:8px}
.machine-number{font-size:16px;font-weight:750;color:var(--ink)}
.machine-diff{font-size:19px;font-weight:800;color:var(--green);font-variant-numeric:tabular-nums}
.machine-count{font-size:12px;color:var(--muted);background:#eaf1f8;border-radius:999px;padding:3px 9px}
.past-data{min-width:112px}.past-data summary{display:inline-flex;align-items:center;gap:6px;cursor:pointer;list-style:none;padding:6px 10px;border:1px solid #dbe5f2;border-radius:8px;background:#fff;color:var(--accent);font-size:13px;font-weight:700;white-space:nowrap}.past-data summary::-webkit-details-marker{display:none}.past-data summary:after{content:"▾";font-size:11px}.past-data[open] summary:after{content:"▴"}.past-data-count{color:var(--muted);font-size:11px}.past-data-list{display:grid;gap:5px;min-width:150px;padding:8px;margin-top:5px;border:1px solid var(--line);border-radius:9px;background:#fff}.past-data-list a{font-size:12px;white-space:nowrap}
.machine-groups{display:grid;gap:9px}.machine-group{border:1px solid var(--line);border-radius:11px;background:#fff;overflow:hidden}.machine-group>summary{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:13px 15px;cursor:pointer;list-style:none;font-weight:750}.machine-group>summary::-webkit-details-marker{display:none}.machine-group>summary:after{content:"＋";color:var(--accent);font-size:16px}.machine-group[open]>summary:after{content:"－"}.machine-group-name{overflow-wrap:anywhere}.machine-group-count{flex:0 0 auto;padding:2px 9px;border-radius:999px;background:#eaf1f8;color:var(--muted);font-size:12px;font-weight:650}.machine-group-content{padding:0 10px 10px;overflow-x:auto}.machine-group table{width:100%;border-collapse:collapse;font-size:14px}.machine-group th,.machine-group td{padding:9px 8px;border-top:1px solid var(--line);text-align:left;vertical-align:middle}.machine-group th{color:var(--muted);font-size:12px}.machine-group td:nth-child(2),.machine-group td:nth-child(3){text-align:right;white-space:nowrap;font-weight:750;font-variant-numeric:tabular-nums}.diff-pos{color:var(--green)}.diff-neg{color:#c24141}.diff-zero{color:var(--muted)}.diff-days{display:block;font-size:11px;font-weight:400;color:var(--muted)}.machine-group th:nth-child(2),.machine-group th:nth-child(3){text-align:right}.history-month-group{display:flex;align-items:flex-start;gap:10px}
.history-month-label{flex:0 0 42px;padding-top:4px;color:var(--muted);font-size:12px;font-weight:750}
.history-month-dates{display:flex;flex:1;flex-wrap:wrap;gap:6px}
.history-links a{display:inline-block;min-width:42px;padding:5px 10px;border:1px solid #dbe5f2;border-radius:8px;background:#fff;color:var(--accent);font-size:13px;font-weight:700;line-height:1.4;text-align:center;white-space:nowrap}
.history-links a:hover{border-color:var(--accent);background:#eff6ff;text-decoration:none}
@media(max-width:600px){.history-month-group{gap:7px}.history-month-label{flex-basis:36px}.history-links a{min-width:40px;padding:5px 8px}}
.month-archive{display:grid;gap:10px;margin-top:12px}
.month-block{border:1px solid var(--line);border-radius:12px;overflow:hidden;background:#fff}
.month-block>summary{display:flex;align-items:center;gap:10px;padding:13px 16px;cursor:pointer;list-style:none;background:#f1f5f9;font-weight:750}
.month-block>summary::-webkit-details-marker{display:none}
.month-block>summary:after{content:"＋";margin-left:auto;color:var(--accent)}
.month-block[open]>summary:after{content:"－"}
.month-count{font-size:12px;font-weight:600;color:var(--muted)}
.month-content{padding:12px}
.month-content>.event-day:first-child{margin-top:0}
.event-day{padding:12px;border:1px solid var(--line);border-radius:10px;margin:10px 0 0}
.event-date{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;margin-bottom:8px}
.event-machine{padding:10px 0;border-top:1px solid var(--line)}
.event-variant{display:inline-block;background:#edf2f7;border-radius:6px;font-size:12px;padding:2px 7px;color:#475569;margin-left:6px}
.event-stats{display:flex;flex-wrap:wrap;gap:5px 14px;font-size:13px;margin-top:4px;color:#475569}
.event-stats b{color:var(--ink);font-variant-numeric:tabular-nums}
.event-store{background:#f8fafc;border-radius:8px;padding:7px 9px;margin-bottom:8px}
.past-month{font-size:12px;font-weight:750;color:var(--muted);margin-top:4px}
.quick-nav{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
.quick-nav a{padding:7px 12px;border:1px solid #dbe5f2;border-radius:8px;background:#fff;font-size:13px;font-weight:700}
article a{overflow-wrap:anywhere}footer{text-align:center;color:var(--muted);font-size:12px;padding:20px}
@media(max-width:600px){header{padding:24px 16px}.panel{padding:17px}.report-list{grid-template-columns:1fr 1fr}}
"""

def machine_url(report_url: str, number: str) -> str:
    parts = urlsplit(report_url)
    if parts.scheme != "https" or parts.netloc != "min-repo.com" or not re.fullmatch(r"/\d+/", parts.path):
        return ""
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode({"num": number}), ""))


def coverage(day: str) -> str:
    end = date.fromisoformat(day)
    days = [(end - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    history = [d for d in days if (HISTORY_DIR / f"{d}.csv").exists()]
    full = [d for d in days if full_candidate(read_rows(ALL_DATA_DIR / f"{d}.csv"))]
    missing = [d for d in days if d not in history]
    missing_full = [d for d in days if d not in full]
    return (f'<p class="meta">過去30日：履歴 {len(history)}/30日・差枚が揃う保存CSV {len(full)}/30日。'
            f'未取得履歴：{", ".join(missing) or "なし"}。'
            f'全台未取得・不完全：{", ".join(missing_full) or "なし"}。'
            '保存CSVの元件数未照合分を含みます。未取得日はプラス0回として確定しません。</p>')


def page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><meta name="description" content="アイランド足利店の差枚プラス台レポート">
<style>{CSS}</style></head><body>{body}<script>function reveal(){{const e=document.getElementById(location.hash.slice(1));if(e){{for(let p=e.parentElement;p;p=p.parentElement)if(p.tagName==="DETAILS")p.open=true;e.scrollIntoView({{block:"center"}});}}}}window.addEventListener("hashchange",reveal);reveal();</script></body></html>"""


def monthly_archive(items: list[tuple[str, str]], *, grid: bool = True, empty: str = "データはまだありません。") -> str:
    """Group dated cards by year and month, newest month expanded initially."""
    months: dict[str, list[str]] = {}
    for day, content in sorted(items, key=lambda item: item[0], reverse=True):
        date.fromisoformat(day)
        months.setdefault(day[:7], []).append(content)
    blocks = []
    for index, (month, contents) in enumerate(months.items()):
        year, number = month.split("-")
        open_attr = " open" if index == 0 else ""
        inner_class = "month-content report-list" if grid else "month-content"
        blocks.append(
            f'<details class="month-block"{open_attr}><summary>'
            f'<span>{year}年{int(number)}月</span><span class="month-count">{len(contents)}日分</span></summary>'
            f'<div class="{inner_class}">{"".join(contents)}</div></details>'
        )
    return '<div class="month-archive">' + ("".join(blocks) or f'<p class="meta">{html_lib.escape(empty)}</p>') + '</div>'


def build_diff_history(rows_by_day: dict[str, list[dict[str, str]]]) -> dict[tuple[str, str], dict[str, int]]:
    """Use one observation per date and exact model/number; exclude ambiguous rows."""
    history: dict[tuple[str, str], dict[str, int]] = {}
    for day, rows in rows_by_day.items():
        by_number: dict[str, set[tuple[str, int]]] = {}
        for row in rows:
            try:
                diff = int(row["diff"])
            except (ValueError, TypeError):
                continue
            by_number.setdefault(row["number"], set()).add((row["machine"], diff))
        for number, values in by_number.items():
            if len(values) != 1:
                continue
            machine, diff = next(iter(values))
            history.setdefault((machine, number), {})[day] = diff
    return history


def rolling_diff(history: dict[str, int], day: str) -> tuple[int, int]:
    """Sum known daily net differences for the inclusive trailing 30 days."""
    start = (date.fromisoformat(day) - timedelta(days=29)).isoformat()
    values = [diff for hist_day, diff in history.items() if start <= hist_day <= day]
    return sum(values), len(values)


def diff_class(diff: int) -> str:
    return "diff-pos" if diff > 0 else "diff-neg" if diff < 0 else "diff-zero"


def build_number_monthly_totals(rows_by_day: dict[str, list[dict[str, str]]], through: str) -> dict[str, dict[str, tuple[int, int]]]:
    """One signed observation per number per day, irrespective of model."""
    result: dict[str, dict[str, tuple[int, int]]] = {}
    for day, rows in rows_by_day.items():
        if not "2025-12-26" <= day <= through:
            continue
        values: dict[str, set[int]] = {}
        for row in rows:
            try:
                number = str(int(row["number"]))
                diff = int(row["diff"])
            except (KeyError, TypeError, ValueError):
                continue
            values.setdefault(number, set()).add(diff)
        month = result.setdefault(day[:7], {})
        for number, diffs in values.items():
            if len(diffs) != 1:
                continue
            total, count = month.get(number, (0, 0))
            month[number] = (total + next(iter(diffs)), count + 1)
    return result


def build_monthly_pages(rows_by_day: dict[str, list[dict[str, str]]], full_data_days: set[str], report_urls_by_day: dict[str, str]) -> str:
    """Calendar-month totals per physical machine number, ignoring model changes."""
    archive = ROOT / "monthly_history"
    monthly_dir = SITE_DIR / "monthly"
    monthly_dir.mkdir(parents=True, exist_ok=True)
    # Keep incomplete observations separate, including positive-only legacy files.
    observed = {day:list(rows) for day,rows in rows_by_day.items()}
    complete_days = set(full_data_days)
    source_links = dict(report_urls_by_day)
    for path in sorted(archive.glob("????-??-??.csv")):
        if path.stem in complete_days and full_candidate(read_rows(ALL_DATA_DIR/f"{path.stem}.csv")):
            continue
        rows = read_rows(path)
        if not rows:
            continue
        observed[path.stem] = rows
        urls = {row.get("report_url", "") for row in rows}
        if len(urls) == 1:
            source_links[path.stem] = next(iter(urls))
        if full_candidate(rows,archive=True) and source_url(rows):
            complete_days.add(path.stem)
    # Every recorded signed value may contribute to a reference total; blanks never become zero.
    verified = {day:rows for day,rows in observed.items() if inspect(rows).intact}
    partial_days = set(observed)-complete_days
    yesterday = datetime.now(timezone(timedelta(hours=9))).date() - timedelta(days=1)
    by_month = build_number_monthly_totals(verified, yesterday.isoformat())
    cursor = date(2025, 12, 1)
    cards = []
    while cursor <= yesterday:
        month = cursor.strftime("%Y-%m")
        month_end = min(yesterday, date(cursor.year, cursor.month, calendar.monthrange(cursor.year, cursor.month)[1]))
        expected = month_end.day - (25 if month == "2025-12" else 0)
        closed_note = "2025年12月1日〜25日は改装休業。26日リニューアルオープン。" if month == "2025-12" else ""
        acquired = sum(d.startswith(month+"-") and d <= month_end.isoformat() for d in complete_days)
        partial_count = sum(d.startswith(month+"-") and d <= month_end.isoformat() for d in partial_days)
        month_days = {d: rows for d, rows in observed.items() if d.startswith(month+"-") and d <= month_end.isoformat()}
        observed_numbers = set()
        known_records = 0
        observed_records = 0
        for d, rows in month_days.items():
            numbers = {str(int(r["number"])) for r in rows if str(r.get("number","")).isdigit()}
            observed_numbers.update(numbers)
            observed_records += len(numbers)
            known_records += len({str(int(r["number"])) for r in rows if str(r.get("number", "")).isdigit() and re.fullmatch(r"[+-]?\d+", str(r.get("diff", "")))})
        value_coverage = f"保存行の差枚 {known_records:,}/{observed_records:,}件（{known_records/observed_records:.1%}）" if observed_records else "差枚未取得"
        partial_note = f"うち{partial_count}日は一部台の差枚未取得。" if partial_count else ""
        status = "未取得" if not month_days else ("取得分のみ" if acquired < expected or partial_count else ("月途中" if month_end == yesterday and month_end.day < calendar.monthrange(cursor.year,cursor.month)[1] else "全日取得"))
        pretty = f"{cursor.year}年{cursor.month}月"
        table_rows = []
        totals = by_month.get(month, {})
        for number in sorted(observed_numbers | totals.keys(), key=int):
            total, count = totals.get(number, (0, 0))
            diff_text = (f"{total:+,}枚" if total else "0枚") if count else "未取得"
            label = '<span class="diff-days">参考値・欠損あり</span>' if count and (count < expected or acquired < expected or partial_count) else ""
            color = diff_class(total) if count == expected and acquired == expected and not partial_count else "diff-zero"
            table_rows.append(f'<tr id="monthly-number-{number}"><td>{number}番台</td><td class="{color}">{diff_text}{label}</td><td>{count}/{expected}日</td></tr>')
        contents = (
            f'<div class="machine-group"><div class="machine-group-content"><table><thead><tr><th>台番号</th><th>月間累計差枚</th><th>取得日数</th></tr></thead><tbody>{"".join(table_rows)}</tbody></table></div></div>'
            if table_rows else '<p class="meta">この月の全台データは未取得です。</p>'
        )
        daily_links = []
        for day in sorted(month_days):
            url = source_links.get(day, "")
            parsed = urlsplit(url)
            if parsed.scheme == "https" and parsed.hostname == "min-repo.com" and re.fullmatch(r"/\d+/", parsed.path):
                link = html_lib.escape(urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "kishu=all", "")), quote=True)
                daily_links.append(f'<a href="{link}">{day}</a>')
        citations = '<details class="past-data"><summary>取得元の日別データ</summary><div class="past-data-list">' + " ".join(daily_links) + '</div></details>' if daily_links else ""
        body = f"""<header><div class="wrap"><h1>アイランド足利店｜月間累計差枚</h1><p>{pretty}</p></div></header><main><nav><a class="back" href="../index.html#monthly-data">← 月別一覧へ戻る</a></nav><section class="panel"><h2>{pretty}</h2><p class="meta">{status}・差枚が揃う保存日 {acquired}/{expected}日。元件数未照合の保存CSVを含みます。{closed_note} {partial_note} {value_coverage}。未取得日は0枚にしません。欠損がある台の合計は参考値であり、正確な月間累計ではありません。機種の変更に関係なく、同じ台番号の差枚を合計します。ジャグラー・沖ドキの日別データは除外しています。</p>{citations}<div class="machine-groups">{contents}</div></section></main><footer>データ元：みんレポ</footer>"""
        (monthly_dir/f"{month}.html").write_text(page(f"{pretty}｜月間累計差枚",body),encoding="utf-8")
        cards.append(f'<a class="report-link" href="monthly/{month}.html"><strong>{pretty}</strong><span>{status}・差枚が揃う保存日 {acquired}/{expected}日<br>{value_coverage}</span></a>')
        cursor = date(cursor.year + (cursor.month==12), cursor.month%12+1, 1)
    summary = audit(ROOT, yesterday)
    (SITE_DIR/"integrity.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    stats = f'<p class="meta">全期間：差枚が揃う保存日 {summary["complete_candidates"]}日（元件数照合済み {summary["source_count_verified"]}日）／不完全 {summary["partial"]}日／全台CSVなし {summary["missing"]}日。 <a href="integrity.json">取得状況の詳細</a></p>'
    return '<section class="panel" id="monthly-data"><h2>月別累計差枚（2025年12月〜）</h2><p class="meta">月を選ぶと台番号順に差枚合計を確認できます。機種の入替があっても同じ台番号に合算します。未取得月も表示し、データ取得分のみを集計します。</p>'+stats+'<div class="report-list">'+"".join(reversed(cards))+'</div></section>'


def build_all_data_pages() -> str:
    """Create daily machine tables and positive-day links from the preserved history CSVs."""
    ALL_DIR.mkdir(parents=True, exist_ok=True)

    # The history directory is the source of truth for positive-day history.
    # all_machines may be missing a date even when its history CSV is present.
    rows_by_day: dict[str, list[dict[str, str]]] = {}
    positive_history: dict[tuple[str, str], dict[str, int]] = {}
    full_data_days: set[str] = set()
    report_urls_by_day: dict[str, str] = {}

    for path in sorted(HISTORY_DIR.glob("????-??-??.csv")):
        day = path.stem
        rows: list[dict[str, str]] = []
        with path.open(newline="", encoding="utf-8-sig") as f:
            for item in csv.DictReader(f):
                try:
                    machine = item["machine"].strip()
                    number = str(int(item["number"]))
                    diff = int(item["diff"])
                except (KeyError, ValueError, TypeError):
                    continue
                if not machine:
                    continue
                rows.append({"machine": machine, "number": number, "diff": str(diff)})
                if diff > 0:
                    positive_history.setdefault((machine, number), {})[day] = diff
        rows_by_day[day] = rows

    # Prefer the full daily table when it exists; older preserved history files
    # can contain positive rows only, but remain valid for positive-day tracking.
    for path in sorted(ALL_DATA_DIR.glob("????-??-??.csv")):
        day = path.stem
        rows: list[dict[str, str]] = []
        with path.open(newline="", encoding="utf-8-sig") as f:
            for item in csv.DictReader(f):
                if item.get("report_url"):
                    report_urls_by_day[day] = item["report_url"].strip()
                try:
                    machine = item.get("machine", "").strip()
                    number = str(int(item["number"]))
                    diff = int(item["diff"])
                except (KeyError, ValueError, TypeError):
                    continue
                if not machine:
                    continue
                rows.append({"machine": machine, "number": number, "diff": str(diff)})
        if rows:
            rows_by_day[day] = rows
            if full_candidate(read_rows(path)) and source_url(read_rows(path)):
                full_data_days.add(day)

    # Prefer an archival repair for existing/recent dates without full daily CSV.
    # Historical months remain available through their monthly/source links.
    recent=(datetime.now(timezone(timedelta(hours=9))).date()-timedelta(days=30)).isoformat()
    for path in sorted((ROOT/"monthly_history").glob("????-??-??.csv")):
        day=path.stem
        if day in full_data_days or (day not in rows_by_day and day<recent):
            continue
        archive_rows=read_rows(path)
        q=inspect(archive_rows)
        if not q.intact or not source_url(archive_rows):
            continue
        current=inspect(rows_by_day.get(day,[]))
        if not current.keys.issubset(q.keys):
            continue  # conflicting or missing observations require manual review
        rows_by_day[day]=[{"machine":m,"number":str(n),"diff":str(d)} for m,n,d in sorted(q.keys)]
        report_urls_by_day[day]=source_url(archive_rows)
        if full_candidate(archive_rows,archive=True):
            full_data_days.add(day)
    positive_history={}
    for day,rows in rows_by_day.items():
        for row in rows:
            diff=int(row["diff"])
            if diff>0:
                positive_history.setdefault((row["machine"],row["number"]),{})[day]=diff

    monthly_section = build_monthly_pages(rows_by_day, full_data_days, report_urls_by_day)
    diff_history = build_diff_history(rows_by_day)
    cards = []
    for day, rows in sorted(rows_by_day.items(), reverse=True):
        pretty = date.fromisoformat(day).strftime("%Y年%-m月%-d日")
        cards.append((day,
            f'<a class="report-link" href="all/{day}.html"><strong>{pretty}</strong>'
            f'<span>取得 {len(rows)}台 ／ {"差枚一覧" if day in full_data_days else "一部データ"}を見る →</span></a>'
        ))
        start = (date.fromisoformat(day) - timedelta(days=29)).isoformat()
        machine_groups: dict[str, list[dict[str, str]]] = {}
        for row in rows:
            machine_groups.setdefault(row["machine"], []).append(row)
        machine_sections = []
        for machine, machine_rows in sorted(machine_groups.items(), key=lambda item: (-len(item[1]), item[0])):
            table_rows = []
            for row in sorted(machine_rows, key=lambda value: int(value["number"])):
                key = (row["machine"], row["number"])
                links = []
                past_months: dict[str, list[str]] = {}
                for hist_day, diff in sorted(positive_history.get(key, {}).items()):
                    if start <= hist_day <= day:
                        label = date.fromisoformat(hist_day).strftime("%-m/%-d")
                        target_url = report_urls_by_day.get(hist_day)
                        href = machine_url(target_url or "", row["number"])
                        if not href:
                            href = f'./{hist_day}.html#machine-{html_lib.escape(row["number"], quote=True)}'
                        link = f'<a href="{html_lib.escape(href, quote=True)}">{label}　+{diff:,}枚</a>'
                        links.append(link)
                        past_months.setdefault(hist_day[:7], []).append(link)
                diff = int(row["diff"])
                diff_text = f"{diff:+,}枚" if diff else "0枚"
                total, known_days = rolling_diff(diff_history.get(key, {}), day)
                total_text = (f"{total:+,}枚" if total else "0枚") if known_days else "—"
                day_text = f"{known_days}/30日" if known_days == 30 else f"取得分 {known_days}/30日"
                if links:
                    month_links = "".join(
                        f'<div class="past-month">{m[:4]}年{int(m[5:])}月</div>' + "".join(past_months[m])
                        for m in sorted(past_months, reverse=True)
                    )
                    past_data = (
                        f'<details class="past-data"><summary>過去データ '
                        f'<span class="past-data-count">{len(links)}日</span></summary>'
                        f'<div class="past-data-list">{month_links}</div></details>'
                    )
                else:
                    past_data = '<span class="meta">—</span>'
                table_rows.append(
                    f'<tr id="machine-{html_lib.escape(row["number"], quote=True)}">'
                    f'<td>{html_lib.escape(row["number"])}番台</td>'
                    f'<td class="{diff_class(diff)}">{diff_text}</td>'
                    f'<td class="{diff_class(total)}">{total_text}<span class="diff-days">{day_text}</span></td>'
                    f'<td>{past_data}</td>'
                    "</tr>"
                )
            machine_sections.append(
                f'<details class="machine-group"><summary><span class="machine-group-name">{html_lib.escape(machine)}</span>'
                f'<span class="machine-group-count">{len(machine_rows)}台</span></summary>'
                f'<div class="machine-group-content"><table><thead><tr><th>台番号</th><th>当日差枚</th><th>過去30日累計差枚</th><th>過去データ</th></tr></thead>'
                f'<tbody>{"".join(table_rows)}</tbody></table></div></details>'
            )
        archive_note = ""
        if day not in full_data_days:
            archive_note = (
                '<p class="meta">※この日は全台データの完全性が確認できていません。'
                '保存されている差枚のみ表示し、未取得分は0枚にしません。</p>'
            )
        body = f"""<header><div class="wrap"><h1>アイランド足利店｜全台差枚データ</h1><p>{pretty}</p></div></header>
<main><nav><a class="back" href="../index.html">← 日付一覧へ戻る</a> <a class="back" href="../monthly/{day[:7]}.html">この月の累計差枚</a></nav>
<section class="panel"><h2>{pretty}の台別データ</h2>
<p class="meta">プラス・マイナス・0枚を掲載。各台の「過去データ」を押すと、過去30日以内に差枚プラスだった日付が表示されます。日付を押すと、その日のデータページを開きます。ジャグラー・沖ドキは集計対象外です。</p>
{archive_note}
{coverage(day)}
<p class="meta">機種名を押すと、台番号ごとの当日差枚と過去30日累計差枚を表示します。累計は表示日を含む30日間のプラス・マイナス・0枚の合計です。同一機種・同一台番号のみを集計し、未取得日や機種が異なる日は0枚にせず、取得分の日数を併記します。</p>
<div class="machine-groups">{"".join(machine_sections)}</div>
</section></main><footer>データ元：みんレポ</footer>"""
        (ALL_DIR / f"{day}.html").write_text(
            page(f"{pretty}｜全台差枚データ", body), encoding="utf-8"
        )
    return (
        '<section class="panel" id="all-data"><h2>全台データ（プラス・マイナス・0枚）</h2>'
        '<p class="meta">日付を選ぶと当日の台別差枚と過去30日累計差枚を確認できます。「過去データ」から差枚プラスだった日付も確認できます。</p>' +
        monthly_archive(cards, empty="全台データはまだありません。") +
        '<p class="meta">※みんレポで取得できた機種・台が対象です。ジャグラー・沖ドキは除外しています。</p></section>' + monthly_section
    )


def enrich_report_history(raw: str, report_day: str) -> str:
    """Rebuild each exact machine-number's rolling positive-day history and links."""
    lines = raw.splitlines()
    current_machine = ""
    output: list[str] = []
    row_pattern = re.compile(r"^- (\d+)番台\s+([+＋][\d,]+枚).*過去30日で\d+回プラス差枚.*$")
    end_day = date.fromisoformat(report_day)
    start_day = end_day - timedelta(days=29)

    for line in lines:
        if line.startswith("## "):
            current_machine = line[3:].strip()
            output.append(line)
            continue

        match = row_pattern.match(line)
        if not match or not current_machine:
            output.append(line)
            continue

        number, diff_text = match.groups()
        links: list[str] = []
        for offset in range(30):
            day = (start_day + timedelta(days=offset)).isoformat()
            history_path = ROOT / "history" / f"{day}.csv"
            if not history_path.exists():
                continue

            # A row's history must belong to this exact model AND machine number.
            # Do not substitute another unit of the same model: that sends users
            # to a different machine when they click a positive-day link.
            is_positive = False
            with history_path.open(newline="", encoding="utf-8-sig") as f:
                for item in csv.DictReader(f):
                    if (
                        item.get("machine") == current_machine
                        and str(item.get("number", "")).strip() == number
                    ):
                        try:
                            is_positive = int(item.get("diff", "0")) > 0
                        except (TypeError, ValueError):
                            is_positive = False
                        break
            if not is_positive:
                continue

            all_path = ALL_DATA_DIR / f"{day}.csv"
            report_url = ""
            if all_path.exists():
                with all_path.open(newline="", encoding="utf-8-sig") as f:
                    for item in csv.DictReader(f):
                        if (
                            item.get("machine") == current_machine
                            and str(item.get("number", "")).strip() == number
                        ):
                            report_url = item.get("report_url", "").strip()
                            break
            label = f'{date.fromisoformat(day).strftime("%-m/%-d")}（{number}番台）'
            href = machine_url(report_url, number)
            if href:
                links.append(f'「[{label}]({href})」')
            else:
                links.append(
                    f'「[{label}](../all/{day}.html#machine-{html_lib.escape(number, quote=True)})」'
                )

        output.append(
            f"- {number}番台 {diff_text}　（過去30日で{len(links)}回プラス差枚 "
            + " ".join(links) + "）"
        )

    return "\n".join(output) + "\n"


def read_osumitsuki() -> dict[str, list[dict]]:
    path = ROOT / "osumitsuki.csv"
    result = {}
    if path.is_file():
        with path.open(newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                day = date.fromisoformat(row["date"]).isoformat()
                result.setdefault(day, []).append(row)
    return result


def osumitsuki_section(records: dict[str, list[dict]], day: str | None = None) -> str:
    if day is not None and day not in records:
        return ""
    esc = html_lib.escape

    def stat(row: dict, key: str, label: str, unit: str) -> str:
        value = str(row.get(key, "") or "")
        if value in ("", "未確認", "不明"):
            return ""
        if key in ("units", "games", "avg", "total", "storeavg", "lottery") and re.fullmatch(r"[+-]?\d+", value):
            prefix = "+" if value.startswith("+") else ""
            value = prefix + f"{int(value):,}"
        return f'<span>{label} <b>{esc(value)}{unit}</b></span>'

    sections = []
    for event_day in ([day] if day else sorted(records, reverse=True)):
        rows = records[event_day]
        links = []
        prefix = "../" if day else ""
        if (REPORT_DIR / f"{event_day}.md").is_file():
            links.append(f'<a href="{prefix}reports/{event_day}.html">差枚レポート</a>')
        if (ALL_DIR / f"{event_day}.html").is_file():
            links.append(f'<a href="{prefix}all/{event_day}.html">全台データ</a>')
        store_stats = []
        for key, label, unit in (("lottery", "抽選", "人"), ("total", "店舗総差枚", "枚"), ("storeavg", "店舗平均差枚", "枚")):
            values = list(dict.fromkeys(v for row in rows if (v := stat(row, key, label, unit))))
            store_stats.extend(values)
        store_html = '<div class="event-stats event-store">' + "".join(store_stats) + '</div>' if store_stats else ""
        entries = []
        for row in rows:
            machine = esc(row["machine"] or "対象機種未確認")
            variant = row.get("variant", "")
            variant_html = f'<span class="event-variant">{esc(variant)}</span>' if variant not in ("", "不明", "未確認") else ""
            if not row["machine"]:
                variant_html += '<span class="event-variant">告知のみ</span>'
            stats = [
                stat(row, key, label, unit)
                for key, label, unit in (
                    ("units", "設置", "台"), ("wins", "プラス台", ""),
                    ("rate", "勝率", ""), ("games", "平均G", "G"),
                    ("avg", "機種平均差枚", "枚"),
                )
            ]
            stats_html = '<div class="event-stats">' + "".join(stats) + '</div>' if any(stats) else ""
            entries.append(f'<div class="event-machine"><strong>{machine}</strong>{variant_html}{stats_html}</div>')
        pretty = date.fromisoformat(event_day).strftime("%-m月%-d日")
        sections.append((event_day,
            f'<div id="osumitsuki-{event_day}" class="event-day">'
            f'<div class="event-date"><strong>{pretty}</strong><span class="meta">{" ／ ".join(links)}</span></div>'
            f'{store_html}{"".join(entries)}</div>'
        ))
    title = "店長のお墨付き（開催履歴）" if day is None else "店長のお墨付き（当日の記録）"
    content = monthly_archive(sections, grid=False, empty="記録なし") if day is None else "".join(item[1] for item in sections)
    return (f'<section class="panel" id="osumitsuki"><h2>{title}</h2>'
            '<p class="meta">記録のない日は非開催を意味しません。対象機種・数値は未確認の情報を含み、設定の確定を示すものではありません。</p>'
            + content + '</section>')


def main() -> None:
    all_data_section = build_all_data_pages()
    osumitsuki = read_osumitsuki()
    archive_section = osumitsuki_section(osumitsuki)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    reports = sorted(REPORT_DIR.glob("????-??-??.md"), reverse=True)
    cards = []
    for path in reports:
        day = path.stem
        try:
            pretty = date.fromisoformat(day).strftime("%Y年%-m月%-d日")
        except ValueError:
            pretty = day
        raw = path.read_text(encoding="utf-8")
        raw = enrich_report_history(raw, day)
        # Persist the recalculated 30-day counts and fallback links so the
        # source Markdown cannot remain stale after historical backfills.
        path.write_text(raw, encoding="utf-8")
        positive_count = len(re.findall(r"(?m)^- .*?番台\s+[+＋]?\d[\d,]*枚", raw))
        html = markdown.markdown(raw, extensions=["tables", "sane_lists"])
        # 台番号・差枚・過去30日の回数を分け、履歴日付を押しやすいチップ表示にする
        machine_row = re.compile(
            r'<li>\s*(\d+番台)\s+([+＋][\d,]+枚).*?過去30日で(\d+)回プラス差枚(.*?)</li>',
            re.DOTALL,
        )
        def render_machine(match: re.Match[str]) -> str:
            number, diff, count, history = match.groups()
            links = re.findall(r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>', history)
            month_groups = []
            for url, label in links:
                plain_label = re.sub(r"<[^>]+>", "", label).strip()
                month_match = re.match(r"(\d{1,2})/(\d{1,2})(?:（(\d+)番台）)?", plain_label)
                if month_match:
                    month, day_number, target_number = month_match.groups()
                    display_label = f"{int(day_number)}日"
                    if target_number:
                        display_label += f"（{target_number}番台）"
                    if not month_groups or month_groups[-1][0] != month:
                        month_groups.append((month, []))
                else:
                    month = "その他"
                    display_label = plain_label
                    if not month_groups or month_groups[-1][0] != month:
                        month_groups.append((month, []))
                month_groups[-1][1].append(
                    f'<a href="{html_lib.escape(html_lib.unescape(url), quote=True)}">{display_label}</a>'
                )
            dates = "".join(
                f'<div class="history-month-group"><span class="history-month-label">{month}月</span>'
                f'<div class="history-month-dates">{"".join(items)}</div></div>'
                for month, items in month_groups
            )
            return (
                '<li><div class="machine-summary">'
                f'<span class="machine-number">{number}</span>'
                f'<span class="machine-diff">{diff}</span>'
                f'<span class="machine-count">過去30日・{count}回プラス</span>'
                '</div>'
                f'<div class="history-links">{dates}</div></li>'
            )
        html = machine_row.sub(render_machine, html)
        report_body = f"""<header><div class="wrap"><h1>アイランド足利店</h1><p>差枚プラス台レポート</p></div></header>
<main><nav><a class="back" href="../index.html">← 日付一覧へ戻る</a></nav>
<section class="panel"><div class="meta">{pretty}</div>{coverage(day)}<article>{html}</article></section>{osumitsuki_section(osumitsuki, day)}</main>
<footer>データ出典・グラフは各リンク先をご確認ください。</footer>"""
        (REPORTS_DIR / f"{day}.html").write_text(page(f"{pretty}｜アイランド足利店", report_body), encoding="utf-8")
        cards.append((day, f'<a class="report-link" href="reports/{day}.html"><strong>{pretty}</strong><span>プラス台 {positive_count}台 ／ レポートを見る →</span></a>'))

    cards_html = monthly_archive(cards, empty="レポートはまだありません。")
    body = f"""<header><div class="wrap"><h1>アイランド足利店｜差枚データ</h1><p>日付ごとの差枚プラス台レポート</p></div></header>
<main><nav class="quick-nav"><a href="#reports">レポート一覧</a><a href="#osumitsuki">店長のお墨付き</a><a href="#all-data">全台データ</a><a href="#monthly-data">月別累計差枚</a></nav><section class="panel" id="reports"><h2>レポート一覧</h2><p class="meta">日付を選ぶと、その日の機種別・台番号別の結果と過去30日のプラス履歴を確認できます。</p>
{coverage((datetime.now(timezone(timedelta(hours=9))).date() - timedelta(days=1)).isoformat())}{cards_html}</section>
{archive_section}
{all_data_section}
<section class="panel"><p class="meta">※プラス台レポートと全台データは別ページで管理しています。数値やグラフの詳細は各参照元をご確認ください。</p></section></main>
<footer>Island Ashikaga Slot Data</footer>"""
    SITE_DIR.mkdir(parents=True, exist_ok=True)
    (SITE_DIR / "index.html").write_text(page("アイランド足利店｜差枚データ", body), encoding="utf-8")

if __name__ == "__main__":
    main()
