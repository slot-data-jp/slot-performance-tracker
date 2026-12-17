"""Bounded, read-only acquisition of older full-machine reports."""
from __future__ import annotations
import csv
import json
import re
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, parse_qs
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "monthly_history"
START = date(2025, 12, 26)  # Reopened after renovation; Dec 1–25 closed.
JST = timezone(timedelta(hours=9))
STATE = ARCHIVE / "attempts.json"
KNOWN = {
    "2025-12-31": "https://min-repo.com/2828680/",
    "2025-12-30": "https://min-repo.com/2826285/",
    "2025-12-29": "https://min-repo.com/2824348/",
    "2025-12-28": "https://min-repo.com/2822157/",
    "2025-12-27": "https://min-repo.com/2820144/",
    "2025-12-26": "https://min-repo.com/2819660/",
}
EXCLUDE = ("ジャグラー", "沖ドキ")
class StopBatch(Exception):
    pass

def read_state():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}

def pending_days():
    end = datetime.now(JST).date() - timedelta(days=30)
    attempts = read_state()
    days = [(START + timedelta(days=i)).isoformat() for i in range(max(0, (end-START).days+1))]
    return sorted((d for d in days if not (ROOT/"all_machines"/f"{d}.csv").exists()
                   and not (ARCHIVE/f"{d}.csv").exists() and attempts.get(d,0)<3),
                  key=lambda d: (d not in KNOWN, attempts.get(d,0), d))

def fetch(session, url):
    time.sleep(5)
    r = session.get(url, timeout=25)
    if r.status_code in (403,429,503) or r.headers.get("Retry-After") or (r.status_code==200 and not r.content.strip()):
        raise StopBatch(f"Source unavailable: {r.status_code} {url}")
    r.raise_for_status()
    if urlsplit(r.url).hostname != "min-repo.com":
        raise ValueError("Unexpected host")
    return BeautifulSoup(r.content, "html.parser")

def valid_heading(soup, day):
    d=date.fromisoformat(day)
    # Old reports explicitly include the year; short headings are only accepted
    # when the page also exposes a matching publication date (report day or next day).
    text=" ".join(h.get_text(" ",strip=True) for h in soup.find_all(["h1","title"]))
    if "アイランド足利店" not in text:
        return False
    if re.search(rf"(?<!\d){d.year}/{d.month}/{d.day}(?!\d)",text):
        return True
    if re.search(r"\d{4}/\d{1,2}/\d{1,2}",text):
        return False
    if not re.search(rf"(?<!\d){d.month}/{d.day}(?!\d)",text):
        return False
    body=soup.get_text(" ",strip=True)[:1500]
    return any(f"{p.year}年{p.month}月{p.day}日" in body for p in (d,d+timedelta(days=1)))

def report_url(session, day):
    if day in KNOWN:
        return KNOWN[day]
    url=f"https://min-repo.com/ranking/?chihou=%E6%A0%83%E6%9C%A8%E7%9C%8C&date={day}"
    soup=fetch(session,url)
    for a in soup.find_all("a",href=True):
        if "アイランド足利店" in a.get_text(" ",strip=True):
            candidate=urljoin(url,a["href"])
            p=urlsplit(candidate)
            if p.scheme=="https" and p.hostname=="min-repo.com" and re.fullmatch(r"/\d+/",p.path):
                return f"https://min-repo.com{p.path}"
    raise ValueError("Report link not found")

def parse_full(top, full, day):
    if not valid_heading(top,day) or not valid_heading(full,day):
        raise ValueError("Hall or date not verified")
    expected=None
    for tr in top.find_all("tr"):
        cells=tr.find_all(["th","td"])
        if len(cells)>=2 and cells[0].get_text(" ",strip=True)=="勝率":
            m=re.search(r"[\d,]+\s*/\s*([\d,]+)",cells[1].get_text(" ",strip=True))
            if m:
                expected=int(m.group(1).replace(",",""))
                break
    if not expected:
        raise ValueError("Source total missing")
    if not any("全台" in h.get_text(" ",strip=True) and "データ一覧" in h.get_text(" ",strip=True) for h in full.find_all(["h1","h2","h3"])):
        raise ValueError("Full-table heading missing")
    rows={}
    for table in full.find_all("table"):
        if table.find("table") is not None:
            continue
        header=" ".join(tr.get_text(" ",strip=True) for tr in table.find_all("tr")[:2])
        if not all(k in header for k in ("機種","台番","差枚")):
            continue
        for tr in table.find_all("tr"):
            td=tr.find_all("td")
            if len(td)<3:
                continue
            machine,num,diff=(x.get_text(" ",strip=True) for x in td[:3])
            num=unicodedata.normalize("NFKC",num).strip()
            diff=unicodedata.normalize("NFKC",td[2].get_text("",strip=True)).replace("−","-").replace(",","").replace("枚","")
            diff=re.sub(r"\s+","",diff)
            if not re.fullmatch(r"\d{3,4}",num):
                continue
            if not machine:
                raise ValueError(f"Missing machine name: {num}")
            if re.fullmatch(r"[+-]?\d+",diff):
                value={"machine":machine,"number":int(num),"diff":int(diff)}
            elif diff in ("-", "—", "–", ""):
                print(f"Missing signed value: {num}; cell={str(td[2])[:240]!r}")
                value={"machine":machine,"number":int(num),"diff":None}
            else:
                raise ValueError(f"Invalid machine {num}: diff={diff!r}")
            old=rows.get(int(num))
            if old is not None:
                if old["machine"] != machine or (old["diff"] is not None and value["diff"] is not None and old["diff"] != value["diff"]):
                    raise ValueError(f"Conflicting duplicate {num}: {old!r} versus {value!r}")
                if value["diff"] is None:
                    continue
            rows[int(num)]=value
    numeric_count=sum(r["diff"] is not None for r in rows.values())
    if expected not in (len(rows), numeric_count):
        raise ValueError(f"Full table count mismatch rows={len(rows)} numeric={numeric_count} expected={expected}")
    filtered=[r for r in rows.values() if not any(k in r["machine"] for k in EXCLUDE)]
    if not filtered or not any(r["diff"] is not None and r["diff"]<=0 for r in filtered):
        raise ValueError("No verified signed data")
    return filtered

def parse_category(soup, day, machine):
    if not valid_heading(soup, day):
        raise ValueError("Category hall/date mismatch")
    result={}
    # Multiple table chunks can belong to one exact machine heading.
    active=False
    for tag in soup.find_all(["h2","h3","h4","table"]):
        if tag.name in ("h2","h3","h4"):
            label=tag.get_text(" ",strip=True)
            active=label.startswith(machine) and label[len(machine):].strip() in ("データ一覧","台別データ一覧")
            continue
        if not active or tag.find("table") is not None:
            continue
        header=tag.find("tr")
        if header is None:
            continue
        cols=[c.get_text(" ",strip=True) for c in header.find_all(["th","td"])]
        if len(cols)<2 or "台番" not in cols[0] or "差枚" not in cols[1]:
            continue
        for tr in tag.find_all("tr"):
            cells=tr.find_all("td")
            if len(cells)<2:
                continue
            num=cells[0].get_text("",strip=True)
            diff=unicodedata.normalize("NFKC",cells[1].get_text("",strip=True)).replace("−","-").replace(",","").replace("枚","")
            diff=re.sub(r"\s+","",diff)
            if not re.fullmatch(r"\d{3,4}",num) or not re.fullmatch(r"[+-]?\d+",diff):
                continue
            if num in result and result[num]!=int(diff):
                raise ValueError("Conflicting category rows")
            result[num]=int(diff)
    return result

def repair_saved_day(session):
    """Bounded supplemental read of ordinary public category links; preserve known values."""
    repair_state=ARCHIVE/"repair_attempts.json"
    attempts=json.loads(repair_state.read_text(encoding="utf-8")) if repair_state.exists() else {}
    for path in sorted(ARCHIVE.glob("????-??-??.csv")):
        with path.open(newline="",encoding="utf-8-sig") as f:
            rows=list(csv.DictReader(f))
        missing={r["machine"] for r in rows if not r.get("diff")}
        eligible=[m for m in sorted(missing) if attempts.get(path.stem+"|"+m,0)<2]
        if not eligible:
            continue
        day=path.stem
        urls={r["report_url"] for r in rows}
        if len(urls)!=1:
            print("Repair skipped: source conflict",day)
            continue
        url=next(iter(urls))
        top=fetch(session,url)
        if not valid_heading(top,day):
            print("Repair skipped: source date mismatch",day)
            return
        links={}
        for a in top.find_all("a",href=True):
            link=urljoin(url,a["href"])
            p=urlsplit(link)
            q=parse_qs(p.query)
            names=q.get("kishu",[])
            if p.scheme=="https" and p.hostname=="min-repo.com" and p.path==urlsplit(url).path and len(names)==1:
                links[names[0]]=link
        repaired=0
        for machine in eligible[:6]:
            key=day+"|"+machine
            try:
                if machine not in links:
                    raise ValueError("No public category link")
                values=parse_category(fetch(session,links[machine]),day,machine)
                matched=[r for r in rows if r["machine"]==machine]
                # Reject category data if any existing signed value conflicts.
                if any(r.get("diff") and r["number"] in values and int(r["diff"])!=values[r["number"]] for r in matched):
                    raise ValueError("Category conflicts with saved signed value")
                for row in matched:
                    if not row.get("diff") and row["number"] in values:
                        row["diff"]=str(values[row["number"]])
                        repaired+=1
                if any(not r.get("diff") for r in matched):
                    attempts[key]=attempts.get(key,0)+1
                else:
                    attempts.pop(key,None)
            except StopBatch:
                raise
            except (requests.RequestException,ValueError) as exc:
                attempts[key]=attempts.get(key,0)+1
                print("Repair incomplete",day,machine,exc)
            # Commit after each category, even if a later request is unavailable.
            temp=path.with_suffix(".tmp")
            with temp.open("w",encoding="utf-8",newline="") as f:
                writer=csv.DictWriter(f,fieldnames=["machine","number","diff","report_url"])
                writer.writeheader()
                writer.writerows(rows)
            temp.replace(path)
            repair_state.write_text(json.dumps(attempts,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
        print(f"Supplemental repair {day}: +{repaired} signed values; missing={sum(not r.get('diff') for r in rows)}")
        return

def main():
    ARCHIVE.mkdir(exist_ok=True)
    attempts=read_state()
    days=pending_days()[:8]
    print(f"Historical batch: {days}")
    with requests.Session() as session:
        session.headers.update({"User-Agent":"IslandAshikagaTracker/1.0 (historical public report collection)", "Accept":"text/html"})
        try:
            repair_saved_day(session)
        except StopBatch as exc:
            print(f"Stopped archive requests: {exc}")
            return
        except (requests.RequestException,ValueError) as exc:
            print(f"Supplemental repair unavailable: {exc}")
        for day in days:
            try:
                url=report_url(session,day)
                top=fetch(session,url)
                full=fetch(session,url+"?kishu=all")
                rows=parse_full(top,full,day)
                path=ARCHIVE/f"{day}.csv"
                temp=path.with_suffix(".tmp")
                with temp.open("w",encoding="utf-8",newline="") as f:
                    writer=csv.DictWriter(f,fieldnames=["machine","number","diff","report_url"])
                    writer.writeheader()
                    writer.writerows(dict(r,report_url=url) for r in rows)
                temp.replace(path)
                attempts.pop(day,None)
                missing=sum(r["diff"] is None for r in rows)
                print(f"Historical saved {day}: {len(rows)} machines; missing signed values={missing}")
            except StopBatch as exc:
                print(f"Stopped batch without retry: {exc}")
                break
            except (requests.RequestException,ValueError) as exc:
                attempts[day]=attempts.get(day,0)+1
                print(f"Historical unavailable {day}: {exc}")
            STATE.write_text(json.dumps(attempts,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(f"Historical remaining eligible days: {len(pending_days())}; unresolved after 3 attempts: {sum(n>=3 for n in attempts.values())}")

if __name__=="__main__":
    main()
