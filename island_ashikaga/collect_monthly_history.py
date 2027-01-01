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
from data_quality import archive_complete, full_candidate, inspect, read_rows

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

# A single blocked or empty response stops source requests in this workflow run.
# The marker is temporary and is never committed.
STOP_MARKER = ROOT / ".source-unavailable"

def stop_source(message):
    STOP_MARKER.write_text(message+"\n", encoding="utf-8")
    raise StopBatch(message)

def retry_ready(value):
    if not isinstance(value, dict):
        return True  # migrate old integer counters once
    try:
        return datetime.fromisoformat(value["after"]) <= datetime.now(JST)
    except (KeyError, ValueError, TypeError):
        return True

def retry_count(value):
    return value.get("count",0) if isinstance(value,dict) else (value or 0)

def defer(value):
    count = retry_count(value)+1
    return {"count":count,"after":(datetime.now(JST)+timedelta(days=min(30,2**min(count,5)))).isoformat()}

def read_state():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}

def pending_days():
    end = datetime.now(JST).date() - timedelta(days=30)
    attempts = read_state()
    days = [(START + timedelta(days=i)).isoformat() for i in range(max(0, (end-START).days+1))]
    return sorted((d for d in days if not archive_complete(ROOT,d)
                   and not (ARCHIVE/f"{d}.csv").exists() and retry_ready(attempts.get(d))),
                  key=lambda d: (retry_count(attempts.get(d)), d))

def fetch(session, url):
    if STOP_MARKER.exists():
        raise StopBatch(STOP_MARKER.read_text(encoding="utf-8").strip())
    time.sleep(5)
    try:
        r = session.get(url, timeout=25)
    except requests.RequestException as exc:
        stop_source(f"Source network unavailable: {exc}")
    if r.status_code in (403,429,503) or r.headers.get("Retry-After") or (r.status_code==200 and not r.content.strip()):
        stop_source(f"Source unavailable: {r.status_code} {url}")
    r.raise_for_status()
    if urlsplit(r.url).hostname != "min-repo.com":
        raise ValueError("Unexpected host")
    soup = BeautifulSoup(r.content, "html.parser")
    title=soup.title.get_text(" ",strip=True).lower() if soup.title else ""
    if any(x in title for x in ("access denied","just a moment","verify you are human","forbidden","captcha")):
        stop_source(f"Source access restriction: {url}")
    if not soup.find(["title", "h1", "h2"]):
        stop_source(f"Source returned no recognizable page: {url}")
    return soup

def valid_heading(soup, day):
    d=date.fromisoformat(day)
    # Old reports explicitly include the year; short headings are only accepted
    # when the page also exposes a matching publication date (report day or next day).
    text=" ".join(h.get_text(" ",strip=True) for h in soup.find_all(["h1","title"]))
    if "アイランド足利店" not in text:
        return False
    if re.search(rf"(?<!\d){d.year}/0?{d.month}/0?{d.day}(?!\d)",text):
        return True
    if re.search(r"\d{4}/\d{1,2}/\d{1,2}",text):
        return False
    if not re.search(rf"(?<!\d)0?{d.month}/0?{d.day}(?!\d)",text):
        return False
    body=soup.get_text(" ",strip=True)[:1500]
    return any(re.search(rf"{p.year}年0?{p.month}月0?{p.day}日",body)
               or any(str(t.get("datetime","")).startswith(p.isoformat()) for t in soup.find_all("time"))
               or any(str(m.get("content","")).startswith(p.isoformat()) for m in soup.find_all("meta") if m.get("property") == "article:published_time")
               for p in (d,d+timedelta(days=1)))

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

def signed_text(cell):
    text=unicodedata.normalize("NFKC",cell.get_text("",strip=True))
    return re.sub(r"\s+","",text.replace("−","-").replace(",","").replace("枚",""))

def rendered_full(session, url, day, top):
    """Read one public page as displayed. Keep its initial HTML as a fallback."""
    from playwright.sync_api import sync_playwright, Error, TimeoutError as BrowserTimeout
    if STOP_MARKER.exists():
        raise StopBatch("Source unavailable this run")
    if not re.fullmatch(r"https://min-repo\.com/\d+/\?kishu=all",url):
        raise ValueError("Unexpected report URL")
    with sync_playwright() as pw:
        try:
            browser=pw.chromium.launch(headless=True)
        except Error:
            print("Chromium unavailable, reading static public report")
            return parse_full(top,fetch(session,url),day)
        try:
            time.sleep(5)
            page=browser.new_page(locale="ja-JP", timezone_id="Asia/Tokyo")
            try:
                response=page.goto(url,wait_until="domcontentloaded",timeout=35000)
                if not response or response.status in (401,403,429,503) or response.headers.get("retry-after"):
                    stop_source(f"Source unavailable: {url}")
                if not response.ok or page.url!=url:
                    raise ValueError(f"Unexpected report response {response.status}: {page.url}")
                initial=response.body()
                if not initial.strip() or re.search(r"access denied|just a moment|verify you are human|forbidden|captcha",page.title(),re.I):
                    stop_source(f"Source unavailable: {url}")
                raw=BeautifulSoup(initial,"html.parser")
                if not valid_heading(raw,day):
                    raise ValueError("Unverified report identity")
                try:
                    page.wait_for_function(
                        """() => {
                          const cells=Array.from(document.querySelectorAll('td.samai_cell'));
                          return cells.length && cells.every(c=>/^[+＋−－-]?[0-9０-９,，]+枚?$/.test(c.innerText.trim()));
                        }""", timeout=6500)
                except BrowserTimeout:
                    pass
                if page.url!=url:
                    raise ValueError("Report moved during rendering")
                visible=BeautifulSoup(page.content(),"html.parser")
                raw_rows=parse_full(top,raw,day)
                try:
                    shown=parse_full(top,visible,day)
                except ValueError as error:
                    print("Could not verify rendered report:",error)
                    return raw_rows
                rows=merge_visible(raw_rows,shown)
                print("Signed observations",day,"initial",inspect(raw_rows).numeric,
                      "displayed",inspect(rows).numeric,"total",len(rows))
                return rows
            except Error as error:
                stop_source(f"Report loading failed: {error}")
        finally:
            browser.close()

def merge_visible(raw,shown):
    key=lambda r:(r["machine"],int(r["number"]))
    values={key(r):r["diff"] for r in shown}
    if len(values)!=len(shown) or set(values)!={key(r) for r in raw}:
        raise ValueError("Rendered machine list mismatch")
    result=[]
    for row in raw:
        old,new=row["diff"],values[key(row)]
        if old is not None and new is not None and old!=new:
            raise ValueError("Conflicting signed value in rendered report")
        result.append(dict(row,diff=new if old is None else old))
    return result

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
            diff=signed_text(td[2])
            if not re.fullmatch(r"\d{3,4}",num):
                continue
            if not machine:
                raise ValueError(f"Missing machine name: {num}")
            if re.fullmatch(r"[+-]?\d+",diff):
                value={"machine":machine,"number":int(num),"diff":int(diff)}
            elif diff in ("-", "—", "–", ""):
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
    if expected != len(rows):
        raise ValueError(f"Full table count mismatch rows={len(rows)} numeric={numeric_count} expected={expected}")
    filtered=[r for r in rows.values() if not any(k in r["machine"] for k in EXCLUDE)]
    if not filtered or not any(r["diff"] is not None for r in filtered):
        raise ValueError("No verified signed data")
    for row in filtered:
        row["expected_included"] = len(filtered)
    return filtered

def save_archive(day, rows, url):
    """Merge only matching reports. Keep prior signed values, never invent blanks."""
    ARCHIVE.mkdir(exist_ok=True)
    path=ARCHIVE/f"{day}.csv"
    existing=read_rows(path)
    new={int(r["number"]):dict(r,report_url=url) for r in rows}
    # Archive and legacy daily/history rows may coexist. Never replace a
    # previously recorded signed value with a conflicting one.
    for old in existing + read_rows(ROOT/"all_machines"/f"{day}.csv") + read_rows(ROOT/"history"/f"{day}.csv"):
        n=int(old["number"])
        if n not in new or old["machine"]!=new[n]["machine"] or (old.get("report_url") and old["report_url"]!=url):
            raise ValueError(f"Archive identity conflict: {day}/{n}")
        if old.get("diff") not in ("",None):
            prior=int(old["diff"])
            if new[n]["diff"] not in (None, "") and int(new[n]["diff"])!=prior:
                raise ValueError(f"Archive signed value conflict: {day}/{n}")
            new[n]["diff"]=prior
    # Independent public machine-history entries may only fill an exact matching
    # day, machine and number. Preserve the source and refuse disagreements.
    for record in read_rows(ROOT/"verified_history.csv"):
        if record["day"]!=day:
            continue
        n=int(record["number"])
        value=int(record["diff"])
        if not re.fullmatch(rf"https://min-repo\.com/\d+/\?num={n}",record["source"]):
            raise ValueError("Invalid machine source")
        if n not in new or new[n]["machine"]!=record["machine"]:
            raise ValueError(f"Machine history identity conflict: {day}/{n}")
        if new[n]["diff"] not in (None,"") and int(new[n]["diff"])!=value:
            raise ValueError(f"Machine history signed value conflict: {day}/{n}")
        new[n]["diff"]=value
    write_archive(path,list(new.values()))
    return list(new.values())

def write_archive(path, rows):
    tmp=path.with_suffix(".tmp")
    with tmp.open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=["machine","number","diff","report_url","expected_included"])
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)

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
    recent=(datetime.now(JST).date()-timedelta(days=30)).isoformat()
    for path in sorted(ARCHIVE.glob("????-??-??.csv"),key=lambda p:(p.stem<recent,p.stem)):
        if archive_complete(ROOT,path.stem):
            continue
        with path.open(newline="",encoding="utf-8-sig") as f:
            rows=list(csv.DictReader(f))
        missing={r["machine"] for r in rows if not r.get("diff")}
        eligible=[m for m in sorted(missing) if retry_ready(attempts.get(path.stem+"|"+m))]
        day=path.stem
        full_key=day+"|__full__"
        if not eligible and not retry_ready(attempts.get(full_key)):
            continue
        urls={r["report_url"] for r in rows}
        if len(urls)!=1:
            print("Repair skipped: source conflict",day)
            continue
        url=next(iter(urls))
        top=fetch(session,url)
        if not valid_heading(top,day):
            print("Repair skipped: source date mismatch",day)
            return
        if retry_ready(attempts.get(full_key)):
            try:
                refreshed=rendered_full(session,url.rstrip("/")+"/?kishu=all",day,top)
                rows=save_archive(day,refreshed,url)
                if full_candidate(rows,archive=True):
                    attempts.pop(full_key,None)
                    repair_state.write_text(json.dumps(attempts,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
                    print("Historical full report restored:",day)
                    return
            except StopBatch:
                raise
            except (requests.RequestException, ValueError) as exc:
                print("Historical full report remains unavailable:",day,exc)
            attempts[full_key]=defer(attempts.get(full_key))
            repair_state.write_text(json.dumps(attempts,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
            # CSV writer expects no None values in category checks; reread persisted rows.
            rows=read_rows(path)
            missing={r["machine"] for r in rows if not r.get("diff")}
            eligible=[m for m in sorted(missing) if retry_ready(attempts.get(day+"|"+m))]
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
                if set(values)-{r["number"] for r in matched} or any(r.get("diff") and r["number"] in values and int(r["diff"])!=values[r["number"]] for r in matched):
                    raise ValueError("Category conflicts with saved signed value")
                for row in matched:
                    if not row.get("diff") and row["number"] in values:
                        row["diff"]=str(values[row["number"]])
                        repaired+=1
                if any(not r.get("diff") for r in matched):
                    attempts[key]=defer(attempts.get(key))
                else:
                    attempts.pop(key,None)
            except StopBatch:
                raise
            except (requests.RequestException,ValueError) as exc:
                attempts[key]=defer(attempts.get(key))
                print("Repair incomplete",day,machine,exc)
            # Commit after each category, even if a later request is unavailable.
            write_archive(path,rows)
            repair_state.write_text(json.dumps(attempts,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
        print(f"Supplemental repair {day}: +{repaired} signed values; missing={sum(not r.get('diff') for r in rows)}")
        return

def main():
    ARCHIVE.mkdir(exist_ok=True)
    attempts=read_state()
    days=pending_days()[:4]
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
                if not valid_heading(top,day):
                    raise ValueError("Hall or date not verified")
                rows=save_archive(day,rendered_full(session,url+"?kishu=all",day,top),url)
                attempts.pop(day,None)
                missing=sum(r["diff"] in (None,"") for r in rows)
                print(f"Historical saved {day}: {len(rows)} machines; missing signed values={missing}")
            except StopBatch as exc:
                print(f"Stopped batch without retry: {exc}")
                break
            except (requests.RequestException,ValueError) as exc:
                attempts[day]=defer(attempts.get(day))
                print(f"Historical unavailable {day}: {exc}")
            STATE.write_text(json.dumps(attempts,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(f"Historical remaining eligible days: {len(pending_days())}; deferred after failed attempts: {sum(not retry_ready(n) for n in attempts.values())}")

if __name__=="__main__":
    main()
