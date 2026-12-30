"""Resumable scraper for Colombo District Houses for Sale on LankaPropertyWeb.com.

Usage:
    python3 -m scraper.scrape_lpw --max-pages 200 --workers 6
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import random
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from scraper.common import (
    clean_text,
    export_jsonl_to_csv,
    fetch_url,
    load_seen_ids,
    parse_house_sqft,
    parse_land_perches,
    parse_number,
    parse_price_lkr,
)

BASE_SEARCH_URL = (
    "https://www.lankapropertyweb.com/sale/index.php"
    "?property-type=House&location=Colombo&page={page}"
)
BASE_DOMAIN = "https://www.lankapropertyweb.com"

LINK_RE = re.compile(r'href="(/sale/property_details-(\d+)\.html)"')
H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S | re.I)
MAIN_PRICE_RE = re.compile(r'class="[^"]*main_price[^"]*"[^>]*>(.*?)<', re.S | re.I)
OVERVIEW_RE = re.compile(
    r'<div[^>]*class="[^"]*overview-item[^"]*"[^>]*>.*?'
    r'<div[^>]*class="[^"]*label[^"]*"[^>]*>(.*?)</div>.*?'
    r'<div[^>]*class="[^"]*value[^"]*"[^>]*>(.*?)</div>',
    re.S | re.I,
)
BREADCRUMB_RE = re.compile(r'<li[^>]*class="[^"]*breadcrumb-item[^"]*"[^>]*>(.*?)</li>', re.S | re.I)
DESC_RE = re.compile(
    r'<div[^>]*id="Property_Details"[^>]*>.*?<div[^>]*class="[^"]*hide-text[^"]*"[^>]*>(.*?)</div>',
    re.S | re.I,
)
PHP_CITY_RE = re.compile(r"city\s*:\s*'([^']+)'")
PHP_PRICE_RE = re.compile(r"Ga_Price\s*:\s*'([^']*)'")
JSON_LD_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)


def collect_urls(
    max_pages: int,
    urls_cache: Path,
    refresh_urls: bool = False,
    page_delay: float = 0.5,
) -> List[Dict[str, str]]:
    """Collect all property detail URLs across LankaPropertyWeb Colombo search pages."""
    if urls_cache.exists() and not refresh_urls:
        cached = json.loads(urls_cache.read_text(encoding="utf-8"))
        print(f"[lpw] Loaded {len(cached):,} cached URLs from {urls_cache}")
        return cached

    items_by_id: Dict[str, Dict[str, str]] = {}
    empty_streak = 0

    for page in range(1, max_pages + 1):
        url = BASE_SEARCH_URL.format(page=page)
        try:
            status, html = fetch_url(url)
        except Exception as exc:
            print(f"[lpw] Page {page} failed: {exc}")
            continue

        if status in (404, 410):
            print(f"[lpw] Reached end of pagination at page {page} (HTTP {status}).")
            break
        if status != 200:
            print(f"[lpw] Page {page} returned HTTP {status}; stopping.")
            break

        matches = LINK_RE.findall(html)
        if not matches:
            empty_streak += 1
            if empty_streak >= 2:
                print(f"[lpw] No listing links on page {page}; stopping.")
                break
            continue
        empty_streak = 0

        new_count = 0
        for path, lid in matches:
            if lid not in items_by_id:
                items_by_id[lid] = {"id": lid, "url": f"{BASE_DOMAIN}{path}"}
                new_count += 1

        if page == 1 or page % 15 == 0 or new_count == 0:
            print(f"[lpw] Page {page}/{max_pages} | +{new_count} new | unique so far: {len(items_by_id):,}")

        if new_count == 0:
            empty_streak += 1
            if empty_streak >= 3:
                print(f"[lpw] 3 consecutive pages with 0 new listings; stopping.")
                break

        if page % 20 == 0:
            urls_cache.parent.mkdir(parents=True, exist_ok=True)
            urls_cache.write_text(json.dumps(list(items_by_id.values())), encoding="utf-8")

        time.sleep(page_delay + random.uniform(0.1, 0.3))

    result = list(items_by_id.values())
    urls_cache.parent.mkdir(parents=True, exist_ok=True)
    urls_cache.write_text(json.dumps(result), encoding="utf-8")
    print(f"[lpw] Saved {len(result):,} unique listing URLs to {urls_cache}")
    return result


def parse_detail(item: Dict[str, str], delay: float = 0.3) -> Optional[Dict[str, Any]]:
    time.sleep(delay + random.uniform(0.0, 0.25))
    url = item["url"]
    status, html = fetch_url(url)
    if status != 200 or not html:
        return None

    h1_m = H1_RE.search(html)
    title = clean_text(h1_m.group(1)) if h1_m else ""

    price_m = MAIN_PRICE_RE.search(html)
    price_raw = clean_text(price_m.group(1)) if price_m else ""
    if not price_raw:
        ga_m = PHP_PRICE_RE.search(html)
        if ga_m:
            price_raw = ga_m.group(1).strip()

    overview: Dict[str, str] = {}
    for lbl, val in OVERVIEW_RE.findall(html):
        k = clean_text(lbl).lower()
        v = clean_text(val)
        if k:
            overview[k] = v

    # Extract suburb from phpVariables or breadcrumbs
    suburb = ""
    city_m = PHP_CITY_RE.search(html)
    if city_m:
        suburb = clean_text(city_m.group(1))
    if not suburb:
        crumbs = [clean_text(c) for c in BREADCRUMB_RE.findall(html)]
        # Typical: ['Home', 'Sales', 'Colombo District', 'Mount Lavinia', 'House']
        for i, c in enumerate(crumbs):
            if "colombo" in c.lower() and i + 1 < len(crumbs):
                cand = crumbs[i + 1]
                if cand.lower() not in ("house", "houses", "sale", "sales"):
                    suburb = cand
                    break

    desc_m = DESC_RE.search(html)
    description = clean_text(desc_m.group(1)) if desc_m else ""

    seller_name = ""
    for ld_raw in JSON_LD_RE.findall(html):
        try:
            ld = json.loads(ld_raw)
            if isinstance(ld, dict):
                offers = ld.get("offers") or {}
                if isinstance(offers, dict):
                    seller = offers.get("seller") or {}
                    if isinstance(seller, dict) and seller.get("name"):
                        seller_name = str(seller["name"]).strip()
        except json.JSONDecodeError:
            continue

    house_raw = overview.get("floor area") or overview.get("house size") or ""
    land_raw = overview.get("area of land") or overview.get("land size") or ""
    bed_raw = overview.get("bedrooms") or ""
    bath_raw = overview.get("bathrooms/wcs") or overview.get("bathrooms") or ""

    return {
        "source": "lankapropertyweb",
        "listing_id": str(item["id"]),
        "url": url,
        "title": title,
        "price_raw": price_raw,
        "price_lkr": parse_price_lkr(price_raw),
        "negotiable": "Negotiable" if "negotiable" in price_raw.lower() else "",
        "district": "Colombo",
        "suburb": suburb,
        "address": "",
        "bedrooms": parse_number(bed_raw),
        "bathrooms": parse_number(bath_raw),
        "house_size_raw": house_raw,
        "house_size_sqft": parse_house_sqft(house_raw),
        "land_size_raw": land_raw,
        "land_size_perches": parse_land_perches(land_raw),
        "furnishing": overview.get("furnishing status", ""),
        "availability": overview.get("availability", ""),
        "floors": overview.get("no. of floors") or overview.get("floors") or "",
        "age_of_building": overview.get("age of building", ""),
        "latitude": None,
        "longitude": None,
        "posted_date": "",
        "is_verified": False,
        "seller_type": seller_name,
        "description": description,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape Colombo houses for sale from LankaPropertyWeb")
    parser.add_argument("--max-pages", type=int, default=200, help="Max search pages (stops automatically on 404)")
    parser.add_argument("--max-listings", type=int, default=0, help="Optional cap on detail pages (0 = all)")
    parser.add_argument("--workers", type=int, default=6, help="Concurrent detail fetch workers")
    parser.add_argument("--delay", type=float, default=0.3, help="Per-worker delay between requests (sec)")
    parser.add_argument("--refresh-urls", action="store_true", help="Re-crawl search pages instead of using cache")
    parser.add_argument("--out-dir", type=str, default="data/raw", help="Output directory")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    urls_cache = out_dir / "lpw_urls.json"
    jsonl_path = out_dir / "lpw_colombo_houses.jsonl"
    csv_path = out_dir / "lpw_colombo_houses.csv"

    items = collect_urls(args.max_pages, urls_cache, refresh_urls=args.refresh_urls)
    if args.max_listings > 0:
        items = items[: args.max_listings]

    seen = load_seen_ids(jsonl_path)
    todo = [it for it in items if it["id"] not in seen]
    print(f"[lpw] Total targets: {len(items):,} | Already scraped: {len(seen):,} | Remaining: {len(todo):,}")

    lock = threading.Lock()
    saved = 0
    failed = 0
    start = time.time()

    with jsonl_path.open("a", encoding="utf-8") as fout:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            future_map = {ex.submit(parse_detail, it, args.delay): it for it in todo}
            for idx, fut in enumerate(concurrent.futures.as_completed(future_map), 1):
                try:
                    rec = fut.result()
                except Exception:
                    rec = None
                if rec:
                    with lock:
                        fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        saved += 1
                        if saved % 25 == 0:
                            fout.flush()
                else:
                    failed += 1

                if idx % 100 == 0 or idx == len(todo):
                    elapsed = time.time() - start
                    rate = idx / elapsed if elapsed > 0 else 0
                    eta_min = ((len(todo) - idx) / rate / 60) if rate > 0 else 0
                    print(
                        f"[lpw] Progress {idx:,}/{len(todo):,} | saved={saved:,} "
                        f"| failed={failed:,} | {rate:.1f}/s | ETA ~{eta_min:.1f} min"
                    )

    total_csv = export_jsonl_to_csv(jsonl_path, csv_path)
    print(f"[lpw] Done! Exported {total_csv:,} unique listings to {csv_path}")


if __name__ == "__main__":
    main()
