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
    get_browser_category_rows,
    save_all_data,
    save_history,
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
                if "report_url" in header:
                    skipped += 1
                    continue
            except Exception:
                print(f"Rebuilding unreadable all-machine file: {day}")

        last_error: Exception | None = None
        for attempt in range(1, 4):
            try:
                report_url = find_report_url(day, session)
                rows = rows_from_saved_history(day)
                if rows is None:
                    rows, parsed_count = get_browser_category_rows(report_url)
                    save_history(rows, day)
                else:
                    parsed_count = 0
                    print(f"Reusing saved history for {day}: {len(rows)} rows")

                for row in rows:
                    row["graph_url"] = f"{report_url}?num={row['number']}"
                save_all_data(rows, day, report_url)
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
    if completed >= max_new_days:
        print("Restore paused at batch limit; remaining dates will be handled by later runs.")


def checked_days_reached(limit: int, offset: int) -> bool:
    return offset > limit


if __name__ == "__main__":
    main()
