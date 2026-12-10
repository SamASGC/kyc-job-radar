"""Read-only proof of a complete paginated employer listing.

No hidden endpoints, synthesized pages, application forms or publication.
Follow only observed same-origin next-page links, with strict count and
identity agreement. A site with JS-only controls remains unqualified.
"""
import argparse
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from urllib.request import Request, build_opener, HTTPRedirectHandler

HOST = "careers.evokeplc.com"
START = "https://" + HOST + "/en/jobs/"
UA = "AML339-source-audit/1.0"
MAX_PAGES = 12
MAX_JOBS = 150
MAX_BYTES = 1500000
JOB = re.compile(r"^/en/jobs/([0-9]+)/[a-z0-9-]+/?$")
COUNT = re.compile(r"\b([0-9]+)\s+jobs found\b", re.I)
PAGE = re.compile(r"\bpage\s+([0-9]+)\s+of\s+([0-9]+)\b", re.I)

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.visible = []
        self.anchor = None
        self.links = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "template"):
            self.hidden += 1
        if not self.hidden and tag == "a":
            self.anchor = (a, [])
    def handle_data(self, data):
        if not self.hidden:
            self.visible.append(data)
            if self.anchor is not None:
                self.anchor[1].append(data)
    def handle_endtag(self, tag):
        if tag in ("script", "style", "template"):
            self.hidden = max(0, self.hidden - 1)
        if not self.hidden and tag == "a" and self.anchor is not None:
            a, parts = self.anchor
            self.links.append((a, " ".join(" ".join(parts).split())))
            self.anchor = None

def origin(u):
    p = urlsplit(u)
    return p.scheme == "https" and p.netloc == HOST and not p.fragment

def pagination_query(url):
    p = urlsplit(url)
    if not origin(url) or p.path.rstrip("/") != "/en/jobs":
        raise ValueError("Pagination outside exact employer listing")
    q = parse_qs(p.query, keep_blank_values=True, strict_parsing=True)
    if set(q) - {"orderby", "page", "pagesize", "radius"} or any(len(v) != 1 for v in q.values()):
        raise ValueError("Unknown or ambiguous pagination filters")
    if any(not v[0].isdigit() for v in q.values()):
        raise ValueError("Non-numeric pagination parameter")
    return int(q.get("page", ["1"])[0]), {k: v[0] for k, v in q.items() if k != "page"}

def inspect(raw, url):
    p = Page()
    p.feed(raw)
    visible = " ".join(" ".join(p.visible).split())
    counts = {int(x) for x in COUNT.findall(visible)}
    markers = {(int(a), int(b)) for a, b in PAGE.findall(visible)}
    if len(counts) != 1 or len(markers) != 1:
        raise ValueError("Missing or ambiguous declared count/page marker")
    count = next(iter(counts))
    current, total = next(iter(markers))
    if not 0 < count <= MAX_JOBS or not 1 <= current <= total <= MAX_PAGES:
        raise ValueError("Inventory outside bounded proof")
    jobs = {}
    next_links = set()
    for a, label in p.links:
        href = a.get("href")
        if not href:
            continue
        dest = urljoin(url, href)
        u = urlsplit(dest)
        m = JOB.fullmatch(u.path)
        if m and origin(dest) and not u.query:
            ident = m[1]
            canonical = "https://" + HOST + u.path.rstrip("/") + "/"
            if ident in jobs and jobs[ident] != canonical:
                raise ValueError("Conflicting URLs for job identity")
            jobs[ident] = canonical
        # The next link must be visible and explicitly labeled, not guessed.
        if ("next" in a.get("rel", "").casefold().split()
            or label.casefold() in {"next", "next page"}
            or a.get("aria-label", "").casefold() in {"next", "next page"}):
            if "disabled" in a or a.get("aria-disabled") == "true":
                continue
            next_links.add(dest)
    if not jobs:
        raise ValueError("No visible job identities")
    if current < total and len(next_links) != 1:
        raise ValueError("No unique observed next-page hyperlink")
    if current == total and next_links:
        raise ValueError("Unexpected next link on last page")
    return count, current, total, jobs, next(iter(next_links), None)

def prove(fetch, allowed=lambda url: True):
    url = START
    all_jobs = {}
    expected = None
    page_count = None
    previous_filters = None
    seen_urls = set()
    for number in range(1, MAX_PAGES + 1):
        if url in seen_urls or not allowed(url):
            raise ValueError("Repeating or disallowed listing URL")
        seen_urls.add(url)
        query_page, filters = pagination_query(url)
        if query_page != number:
            raise ValueError("Page sequence mismatch")
        if previous_filters is not None and filters != previous_filters:
            raise ValueError("Pagination filters changed")
        if number >= 2:
            previous_filters = filters
        count, current, total, jobs, following = inspect(fetch(url), url)
        if current != number:
            raise ValueError("Server returned unexpected page")
        if expected is None:
            expected, page_count = count, total
        if (count, total) != (expected, page_count):
            raise ValueError("Declared inventory changed during scan")
        if set(jobs) & set(all_jobs):
            raise ValueError("Repeated identities across pages")
        all_jobs.update(jobs)
        if len(all_jobs) > expected:
            raise ValueError("More distinct jobs than declared")
        if number == total:
            if len(all_jobs) != expected:
                raise ValueError("Final unique identity count disagrees")
            return {"inventory_complete": True, "pages": number,
                    "declared": expected, "unique_ids": sorted(all_jobs),
                    "qualification": "listing_only_not_enrolled"}
        following_page, _ = pagination_query(following)
        if following_page != number + 1:
            raise ValueError("Next link skips or repeats a page")
        url = following
    raise ValueError("Page budget exhausted")

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Redirect requires separate access review")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    opener = build_opener(NoRedirect())
    last = None
    def fetch(url):
        nonlocal last
        if not origin(url):
            raise ValueError("Out-of-scope origin")
        if last is not None:
            time.sleep(max(0, 1.0 - (time.monotonic() - last)))
        last = time.monotonic()
        with opener.open(Request(url, headers={"User-Agent": UA}), timeout=12) as res:
            data = res.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("Page byte budget exceeded")
            return data.decode("utf-8", "strict")
    result = {"source_id": "external-evoke", "inventory_complete": False,
              "qualification": "listing_only_not_enrolled"}
    try:
        raw = fetch("https://" + HOST + "/robots.txt")
        if not re.search(r"(?im)^\s*user-agent\s*:", raw):
            raise ValueError("Robots directives unavailable")
        robots = RobotFileParser()
        robots.parse(raw.splitlines())
        if robots.crawl_delay(UA) or robots.request_rate(UA):
            raise ValueError("Robots rate policy requires separate review")
        result.update(prove(fetch, lambda url: robots.can_fetch(UA, url)))
    except Exception as exc:
        result["error"] = type(exc).__name__ + ": " + str(exc)[:300]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print("PAGINATION_PROOF", json.dumps(result), flush=True)
    if not result["inventory_complete"]:
        raise SystemExit("Listing proof failed; do not enroll")

if __name__ == "__main__":
    main()
