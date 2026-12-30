"""Resumable scraper for Colombo District Houses for Sale on ikman.lk.

Usage:
    python3 -m scraper.scrape_ikman --max-pages 400 --workers 8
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
from typing import Any, Dict, List, Optional, Tuple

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

BASE_SEARCH_URL = "https://ikman.lk/en/ads/colombo/houses-for-sale?page={page}"
DETAIL_URL_FMT = "https://ikman.lk/en/ad/{slug}"
INITIAL_DATA_RE = re.compile(r"window\.initialData\s*=\s*(\{.*?\});?\s*</script>", re.S)


def extract_initial_data(html: str) -> Optional[Dict[str, Any]]:
    m = INITIAL_DATA_RE.search(html)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def polygon_centroid(location_obj: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    geo = location_obj.get("geography") or {}
    polys = geo.get("simple_polygons") or []
    if not polys:
        return None, None
    coords = polys[0].get("coordinates") or []
    if not coords:
        return None, None
    lats = [c["latitude"] for c in coords if "latitude" in c]
    lngs = [c["longitude"] for c in coords if "longitude" in c]
    if not lats or not lngs:
        return None, None
    return round(sum(lats) / len(lats), 6), round(sum(lngs) / len(lngs), 6)


def collect_slugs(
    max_pages: int,
    urls_cache: Path,
    refresh_urls: bool = False,
    page_delay: float = 0.4,
) -> List[Dict[str, str]]:
    """Collect all listing slugs across ikman.lk Colombo search pages."""
    if urls_cache.exists() and not refresh_urls:
        cached = json.loads(urls_cache.read_text(encoding="utf-8"))
        print(f"[ikman] Loaded {len(cached):,} cached slugs from {urls_cache}")
        return cached

    slugs_by_id: Dict[str, Dict[str, str]] = {}
    for page in range(1, max_pages + 1):
        url = BASE_SEARCH_URL.format(page=page)
        try:
            status, html = fetch_url(url)
        except Exception as exc:
            print(f"[ikman] Page {page} failed: {exc}")
            continue

        if status != 200:
            print(f"[ikman] Page {page} returned HTTP {status}; stopping.")
            break

        data = extract_initial_data(html)
        if not data:
            print(f"[ikman] Page {page}: window.initialData missing.")
            continue

        serp = data.get("serp", {}).get("ads", {}).get("data", {})
        pg = serp.get("paginationData") or {}
        active_page = pg.get("activePage")
        if page > 1 and active_page == 1:
            print(f"[ikman] Reached pagination cap at page {page - 1} (page {page} redirected to 1).")
            break

        ads = serp.get("ads") or []
        if not ads:
            print(f"[ikman] Page {page} has 0 ads; stopping.")
            break

        new_count = 0
        for ad in ads:
            lid = str(ad.get("id", "")).strip()
            slug = str(ad.get("slug", "")).strip()
            if lid and slug and lid not in slugs_by_id:
                slugs_by_id[lid] = {
                    "id": lid,
                    "slug": slug,
                    "search_price": str(ad.get("price", "")),
                    "search_location": str(ad.get("location", "")),
                }
                new_count += 1

        if page == 1 or page % 20 == 0 or page == max_pages:
            total = pg.get("total", "?")
            print(
                f"[ikman] Page {page}/{max_pages} | +{new_count} new "
                f"| unique so far: {len(slugs_by_id):,} (reported total: {total})"
            )

        if page % 25 == 0:
            urls_cache.parent.mkdir(parents=True, exist_ok=True)
            urls_cache.write_text(json.dumps(list(slugs_by_id.values())), encoding="utf-8")

        time.sleep(page_delay + random.uniform(0.05, 0.25))

    result = list(slugs_by_id.values())
    urls_cache.parent.mkdir(parents=True, exist_ok=True)
    urls_cache.write_text(json.dumps(result), encoding="utf-8")
    print(f"[ikman] Saved {len(result):,} unique listing slugs to {urls_cache}")
    return result


def parse_detail(item: Dict[str, str], delay: float = 0.25) -> Optional[Dict[str, Any]]:
    time.sleep(delay + random.uniform(0.0, 0.2))
    url = DETAIL_URL_FMT.format(slug=item["slug"])
    status, html = fetch_url(url)
    if status != 200:
        return None

    data = extract_initial_data(html)
    if not data:
        return None

    ad = data.get("adDetail", {}).get("data", {}).get("ad") or {}
    if not ad:
        return None

    props = {p.get("key", p.get("label", "")).lower(): p.get("value", "") for p in (ad.get("properties") or [])}
    money = ad.get("money") or {}
    price_raw = str(money.get("amount") or item.get("search_price") or "").strip()
    negotiable = str(money.get("negotiable") or "").strip()

    loc_obj = ad.get("location") or {}
    area_obj = ad.get("area") or {}
    suburb = str(loc_obj.get("name") or item.get("search_location") or "").strip()
    district = str(area_obj.get("name") or "Colombo").strip()
    lat, lng = polygon_centroid(loc_obj)

    house_raw = str(props.get("house_size") or props.get("house size") or "").strip()
    land_raw = str(props.get("land_size") or props.get("land size") or "").strip()

    return {
        "source": "ikman",
        "listing_id": str(ad.get("id") or item["id"]),
        "url": url,
        "title": clean_text(ad.get("title")),
        "price_raw": price_raw,
        "price_lkr": parse_price_lkr(price_raw),
        "negotiable": negotiable,
        "district": district,
        "suburb": suburb,
        "address": clean_text(props.get("address")),
        "bedrooms": parse_number(props.get("bedrooms")),
        "bathrooms": parse_number(props.get("bathrooms")),
        "house_size_raw": house_raw,
        "house_size_sqft": parse_house_sqft(house_raw),
        "land_size_raw": land_raw,
        "land_size_perches": parse_land_perches(land_raw),
        "furnishing": "",
        "availability": "",
        "floors": "",
        "age_of_building": "",
        "latitude": lat,
        "longitude": lng,
        "posted_date": str(ad.get("adDate") or ad.get("postedDate") or "").strip(),
        "is_verified": bool(ad.get("isVerified", False)),
        "seller_type": str(ad.get("membershipLevel") or ("member" if ad.get("isMember") else "individual")),
        "description": clean_text(ad.get("description")),
        "scraped_at": datetime.now(timezone.utc).isoformat(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape Colombo houses for sale from ikman.lk")
    parser.add_argument("--max-pages", type=int, default=400, help="Max search pages (ikman caps at ~400)")
    parser.add_argument("--max-listings", type=int, default=0, help="Optional cap on detail pages (0 = all)")
    parser.add_argument("--workers", type=int, default=8, help="Concurrent detail fetch workers")
    parser.add_argument("--delay", type=float, default=0.2, help="Per-worker delay between requests (sec)")
    parser.add_argument("--refresh-urls", action="store_true", help="Re-crawl search pages instead of using cache")
    parser.add_argument("--out-dir", type=str, default="data/raw", help="Output directory")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    urls_cache = out_dir / "ikman_urls.json"
    jsonl_path = out_dir / "ikman_colombo_houses.jsonl"
    csv_path = out_dir / "ikman_colombo_houses.csv"

    items = collect_slugs(args.max_pages, urls_cache, refresh_urls=args.refresh_urls)
    if args.max_listings > 0:
        items = items[: args.max_listings]

    seen = load_seen_ids(jsonl_path)
    todo = [it for it in items if it["id"] not in seen]
    print(f"[ikman] Total targets: {len(items):,} | Already scraped: {len(seen):,} | Remaining: {len(todo):,}")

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
                        f"[ikman] Progress {idx:,}/{len(todo):,} | saved={saved:,} "
                        f"| failed={failed:,} | {rate:.1f}/s | ETA ~{eta_min:.1f} min"
                    )

    total_csv = export_jsonl_to_csv(jsonl_path, csv_path)
    print(f"[ikman] Done! Exported {total_csv:,} unique listings to {csv_path}")


if __name__ == "__main__":
    main()
