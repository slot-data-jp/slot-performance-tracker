"""Restore recent history from saved verified data first; bound public requests."""
from datetime import datetime, timedelta
from main import (ALL_DATA_DIR, HISTORY_DIR, find_report_url, collect_verified_report,
                  save_all_data, save_history)
from collect_monthly_history import StopBatch, STOP_MARKER
from data_quality import JST, ROOT, read_rows, inspect, full_candidate, day_complete, generate_missing_report, regenerate_reports, source_url
import requests

def normalized(rows):
    return [{"machine":r["machine"],"number":int(r["number"]),"diff":int(r["diff"])} for r in rows]

def restore_local(day):
    full = read_rows(ALL_DATA_DIR/f"{day}.csv")
    archive = read_rows(ROOT/"monthly_history"/f"{day}.csv")
    hist = read_rows(HISTORY_DIR/f"{day}.csv")
    if full_candidate(full) and source_url(full):
        rows = full
    elif full_candidate(archive,archive=True) and source_url(archive):
        rows = archive
    else:
        return False
    q=inspect(rows)
    old=inspect(hist)
    # Do not overwrite contradictory source data.
    if not old.keys.issubset(q.keys):
        raise ValueError(f"Saved history conflicts: {day}")
    urls={r.get("report_url") for r in rows}
    if len(urls)!=1 or not next(iter(urls)):
        raise ValueError(f"Source URL missing/conflicting: {day}")
    url=next(iter(urls))
    if rows is archive:
        old_full=inspect(full)
        if not old_full.keys.issubset(q.keys):
            raise ValueError(f"Saved full data conflicts: {day}")
        save_all_data(normalized(rows),day,url,verified_count=q.source_count_verified)
    if old.keys!=q.keys or not old.signed:
        save_history(normalized(rows),day)
    generate_missing_report(ROOT,day,rows,url)
    return day_complete(ROOT,day)

def main():
    print("Locally restored missing reports:",regenerate_reports())
    target=datetime.now(JST).date()-timedelta(days=1)
    pending=[]
    for offset in range(30):
        day=(target-timedelta(days=offset)).isoformat()
        if day_complete(ROOT,day):
            continue
        try:
            if not restore_local(day):
                pending.append(day)
        except ValueError as exc:
            print(exc)
            pending.append(day)
    # At most three remote dates in a batch. A blocked source stops subsequent work.
    with requests.Session() as session:
        session.headers.update({"User-Agent":"IslandAshikagaTracker/1.0 (public report collection)","Accept":"text/html"})
        for day in [d for d in pending if d != target.isoformat()][:3]:
            if STOP_MARKER.exists():
                print("Source temporarily unavailable; leaving pending days intact.")
                break
            try:
                url=find_report_url(day,session)
                rows,_=collect_verified_report(url,day)
                save_history(rows,day)
                save_all_data(rows,day,url,verified_count=True)
                generate_missing_report(ROOT,day,read_rows(ALL_DATA_DIR/f"{day}.csv"),url)
                print("Restored",day,len(rows))
            except StopBatch as exc:
                print("Stopped remote backfill:",exc)
                break
            except (ValueError, requests.RequestException, RuntimeError) as exc:
                print("Pending",day,exc)
    failures=[day for day in pending if not day_complete(ROOT,day)]
    print("Recent days still incomplete:",failures)
    if failures:
        raise SystemExit(1)

if __name__=="__main__":
    main()
