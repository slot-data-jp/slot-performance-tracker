"""Read-only, paired HTTP diagnostics. No data writes or repeated retries."""
import hashlib
import time
from urllib.parse import urlsplit
import requests
from bs4 import BeautifulSoup

CASES = [
    ("2026-12-14", "https://min-repo.com/3528691/"),
    ("2026-12-15", "https://min-repo.com/3531591/"),
]
HEADERS = {"User-Agent": "IslandAshikagaTracker-Diagnostic/1.0", "Accept": "text/html"}

def inspect(label, url, status, content, headers):
    soup = BeautifulSoup(content, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    h1 = [tag.get_text(" ", strip=True) for tag in soup.find_all("h1")][:3]
    print(f"{label}: status={status} bytes={len(content)} url={url}")
    print(f"  title={title!r} h1={h1!r} tables={len(soup.find_all('table'))}")
    print(f"  sha256={hashlib.sha256(content).hexdigest()[:16]}")
    print("  headers:", {k: headers.get(k) for k in ("Content-Type", "Content-Length", "Cache-Control", "Age", "Retry-After", "Server")})
    if len(content) == 0:
        print("  EMPTY RESPONSE")
    return status, len(content)

def main():
    for day, url in CASES:
        for kind, endpoint in (("report", url), ("all", url + "?kishu=all")):
            try:
                response = requests.get(endpoint, headers=HEADERS, timeout=25)
                inspect(f"{day} {kind} HTTP", response.url, response.status_code, response.content, response.headers)
                if response.status_code in (403, 429) or response.headers.get("Retry-After"):
                    print("Access denied or rate limited; stopping diagnostics.")
                    return
            except requests.RequestException as exc:
                print(f"{day} {kind}: {exc}")
            time.sleep(5)

if __name__ == "__main__":
    main()
