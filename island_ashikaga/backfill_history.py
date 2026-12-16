from __future__ import annotations

from datetime import datetime, timedelta, timezone
import time
import csv

import requests

from main import (
    HEADERS,
    ALL_DATA_DIR,
    HISTORY_DIR,
    find_report_url,
    collect_verified_report,
    save_all_data,
    save_history,
    OUT_DIR,
)

JST = timezone(timedelta(hours=9))


def rows_from_saved_history(day: str) -> list[dict] | None:
    """Reuse the preserved daily history instead of scraping it again."""
    path = HISTORY_DIR / f"{day}.csv"
    if not path.exists():
        return None
    rows: list[dict] = []
    with path.open(newline="", encoding="utf-8-sig") as f:
        for item in csv.DictReader(f):
            try:
                rows.append({
                    "machine": item["machine"],
                    "number": int(item["number"]),
                    "diff": int(item["diff"]),
                })
            except (KeyError, TypeError, ValueError):
                continue
    return rows if rows else None


def main() -> None:
    target = datetime.now(JST).date() - timedelta(days=1)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    ALL_DATA_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update(HEADERS)

    completed = 0
    skipped = 0
    failed: list[str] = []
    # Rebuild every missing all-machine file in the 30-day window per run. Existing daily history
    # CSVs are reused, so only the report URL needs to be resolved for those days.
    max_new_days = 29
    max_checked_days = 29

    for offset in range(1, 30):
        if completed >= max_new_days or checked_days_reached(max_checked_days, offset):
            break
        day = (target - timedelta(days=offset)).isoformat()
        all_data_path = ALL_DATA_DIR / f"{day}.csv"
        if all_data_path.exists():
            try:
                with all_data_path.open(newline="", encoding="utf-8-sig") as f:
                    header = next(csv.reader(f), [])
                if "report_url" in header and (HISTORY_DIR / f"{day}.csv").exists():
                    # Never treat positive-only or empty files as full daily data.
                    saved = rows_from_saved_history(day)
                    with all_data_path.open(newline="", encoding="utf-8-sig") as f:
                        full = list(csv.DictReader(f))
                    if not saved or len(full) < 250 or not any(int(r["diff"]) <= 0 for r in full):
                        raise ValueError("incomplete daily file")
                    if {(r["machine"], r["number"], r["diff"]) for r in saved} != {(r["machine"], int(r["number"]), int(r["diff"])) for r in full}:
                        raise ValueError("history and all-machine data disagree")
                    skipped += 1
                    continue
            except Exception:
                print(f"Rebuilding unreadable all-machine file: {day}")

        last_error: Exception | None = None
        for attempt in range(1, 4):
            try:
                report_url = find_report_url(day, session)
                rows = rows_from_saved_history(day)
                if rows is None or len(rows) < 250 or not any(row["diff"] <= 0 for row in rows):
                    rows, parsed_count = collect_verified_report(report_url, day)
                    save_history(rows, day)
                else:
                    parsed_count = 0
                    print(f"Reusing saved full history for {day}: {len(rows)} rows")

                for row in rows:
                    row["graph_url"] = f"{report_url}?num={row['number']}"
                save_all_data(rows, day, report_url)
                # Recreate missing positive report without inventing historical events.
                OUT_DIR.mkdir(parents=True, exist_ok=True)
                report = OUT_DIR / f"{day}.md"
                if not report.exists():
                    grouped = {}
                    for row in rows:
                        if row["diff"] > 0:
                            grouped.setdefault(row["machine"], []).append(row)
                    lines = [f"# アイランド足利店｜{day} 前日プラス台", "",
                             "※欠落データの復元版。新台・イベント情報は未確認。", ""]
                    for machine, group in sorted(grouped.items(), key=lambda item: -max(r["diff"] for r in item[1])):
                        lines.append(f"## {machine}")
                        for row in sorted(group, key=lambda r: -r["diff"]):
                            lines.append(f'- {row["number"]}番台 +{row["diff"]:,}枚　（過去30日で0回プラス差枚 ）')
                        lines.append("")
                    lines.append(f"データ元：{report_url}")
                    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
                completed += 1
                print(
                    f"Restored {day}: all_rows={len(rows)}, "
                    f"positive_rows={sum(1 for row in rows if row['diff'] > 0)}, "
                    f"scraped_rows={parsed_count}, attempt={attempt}"
                )
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                print(f"Restore attempt {attempt}/3 failed for {day}: {exc}")
                if attempt < 3:
                    time.sleep(5 * attempt)

        if last_error is not None:
            failed.append(f"{day}: {last_error}")
            print(f"Restore failed for {day}: {last_error}")

    print(
        "Historical restore summary:",
        f"batch_limit={max_new_days}",
        f"completed={completed}",
        f"already_present={skipped}",
        f"failed={len(failed)}",
    )
    if failed:
        print("Restore failures:", " | ".join(failed))
        raise RuntimeError(f"過去データ補完未完了: {len(failed)}日")
    if completed >= max_new_days:
        print("Restore paused at batch limit; remaining dates will be handled by later runs.")


def checked_days_reached(limit: int, offset: int) -> bool:
    return offset > limit


if __name__ == "__main__":
    main()
