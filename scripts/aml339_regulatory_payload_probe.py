#!/usr/bin/env python3
"""One-shot discovery of official regulator payload shape. No admission or production writes."""
import argparse
import csv
import hashlib
import io
import json
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

SOURCES = {
    "esma_casp": ("https://www.esma.europa.eu/sites/default/files/2024-12/CASPS.csv", 20_000_000),
    "eba_landing": ("https://euclid.eba.europa.eu/register/pir/registerDownload", 2_000_000),
}
HOSTS = {"www.esma.europa.eu", "esma.europa.eu", "euclid.eba.europa.eu", "www.eba.europa.eu", "eba.europa.eu"}

def allowed(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.hostname in HOSTS and not u.username and not u.password and u.port in (None, 443)

class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError("Nonofficial redirect blocked")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
    def handle_starttag(self, tag, attrs):
        if tag in ("a", "script", "link"):
            for key, value in attrs:
                if key in ("href", "src") and value:
                    self.links.append(value)

def describe_csv(raw):
    text = raw.decode("utf-8-sig")
    if text.lstrip().startswith("<"):
        raise ValueError("HTML returned instead of CSV")
    dialect = csv.Sniffer().sniff(text[:16384], delimiters=",;\t")
    rows = csv.reader(io.StringIO(text, newline=""), dialect, strict=True)
    header = next(rows)
    raw_width = len(header)
    # Accept only one strictly trailing, entirely empty export-padding field.
    # Never discard a populated or unnamed interior column.
    trailing_padding = raw_width >= 3 and header[-1] == ""
    columns = header[:-1] if trailing_padding else header
    if len(columns) < 2 or any(not h.strip() for h in columns) or len(set(columns)) != len(columns):
        raise ValueError("Invalid or ambiguous header")
    count = 0
    for row in rows:
        if not row or all(not x.strip() for x in row):
            continue
        if len(row) != raw_width:
            raise ValueError("Nonrectangular CSV")
        if trailing_padding and row[-1] != "":
            raise ValueError("Unnamed trailing field contains data")
        count += 1
    if not count:
        raise ValueError("Empty inventory")
    return {"columns": columns, "rows": count, "delimiter": dialect.delimiter,
            "raw_width": raw_width, "empty_trailing_padding_removed": trailing_padding,
            "status": "shape_validated_not_semantic_inventory"}

def probe(key, url, limit):
    if not allowed(url):
        raise ValueError("Nonofficial URL")
    req = Request(url, headers={"User-Agent": "AML339 regulatory research/1.0", "Accept": "*/*"})
    with build_opener(OfficialRedirect).open(req, timeout=30) as resp:
        if not allowed(resp.geturl()):
            raise ValueError("Nonofficial response")
        raw = resp.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("Payload limit exceeded")
        result = {"url": url, "final_url": resp.geturl(), "http_status": resp.status,
                  "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                  "content_type": resp.headers.get("Content-Type"),
                  "last_modified": resp.headers.get("Last-Modified")}
        if key == "esma_casp":
            try:
                result.update(describe_csv(raw))
            except (ValueError, UnicodeError, csv.Error, StopIteration) as exc:
                result.update({"status": "unvalidated_csv_shape", "error_type": type(exc).__name__})
                # Preserve transfer evidence even when parsing fails. No row contents logged.
                if isinstance(exc, ValueError) and str(exc) in (
                    "HTML returned instead of CSV", "Invalid or ambiguous header",
                    "Nonrectangular CSV", "Empty inventory", "Unnamed trailing field contains data"
                ):
                    result["shape_error"] = str(exc)
                try:
                    decoded = raw.decode("utf-8-sig")
                    result["diagnostic"] = {}
                    for delim in (",", ";", "\t"):
                        try:
                            reader = csv.reader(io.StringIO(decoded, newline=""), delimiter=delim, strict=True)
                            header = next(reader)
                            widths = {}
                            for row in reader:
                                if not row or not any(cell.strip() for cell in row):
                                    continue
                                widths[str(len(row))] = widths.get(str(len(row)), 0) + 1
                            result["diagnostic"][repr(delim)] = {
                                "header_width": len(header),
                                "blank_header_fields": sum(not h.strip() for h in header),
                                "duplicate_header_fields": len(header) - len(set(header)),
                                "row_width_histogram": widths,
                            }
                        except (csv.Error, StopIteration):
                            result["diagnostic"][repr(delim)] = {"status": "cannot_parse"}
                except UnicodeError:
                    result["diagnostic"] = {"status": "utf8_decode_failed"}
        else:
            parser = Links()
            parser.feed(raw.decode("utf-8", errors="replace"))
            links = {urljoin(resp.geturl(), x) for x in parser.links}
            result["official_links"] = sorted(x for x in links if allowed(x) and not urlsplit(x).query and not urlsplit(x).fragment)[:50]
            result["status"] = "landing_inspected_not_download_validated"
        return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--only', choices=tuple(SOURCES))
    args = parser.parse_args()
    report = {}
    for key, (url, limit) in SOURCES.items():
        if args.only and key != args.only:
            continue
        try:
            report[key] = probe(key, url, limit)
        except HTTPError as exc:
            report[key] = {"url": url, "status": "http_error_no_retry", "http_status": exc.code, "retry_after": exc.headers.get("Retry-After")}
        except (URLError, ValueError, UnicodeError, csv.Error, StopIteration, OSError) as exc:
            report[key] = {"url": url, "status": "unvalidated", "error_type": type(exc).__name__}
    with open("regulatory_probe.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print("REGULATORY_PROBE", json.dumps(report, ensure_ascii=False))

if __name__ == "__main__":
    main()
