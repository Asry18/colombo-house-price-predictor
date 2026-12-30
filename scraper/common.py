"""Shared HTTP, parsing, and persistence utilities for property scrapers."""

from __future__ import annotations

import csv
import gzip
import html as html_lib
import json
import random
import re
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

USER_AGENTS = [
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15"
    ),
]

FIELDNAMES = [
    "source",
    "listing_id",
    "url",
    "title",
    "price_raw",
    "price_lkr",
    "negotiable",
    "district",
    "suburb",
    "address",
    "bedrooms",
    "bathrooms",
    "house_size_raw",
    "house_size_sqft",
    "land_size_raw",
    "land_size_perches",
    "furnishing",
    "availability",
    "floors",
    "age_of_building",
    "latitude",
    "longitude",
    "posted_date",
    "is_verified",
    "seller_type",
    "description",
    "scraped_at",
]

SSL_CTX = ssl.create_default_context()


def fetch_url(
    url: str,
    timeout: int = 20,
    max_retries: int = 3,
    base_delay: float = 1.0,
) -> Tuple[int, str]:
    """Fetch a URL with gzip support, retry, and exponential backoff."""
    last_err: Optional[Exception] = None
    for attempt in range(max_retries):
        headers = {
            "User-Agent": random.choice(USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip",
            "Connection": "close",
        }
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return resp.status, raw.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return e.code, ""
            last_err = e
            wait = base_delay * (2 ** attempt) + random.uniform(0.2, 0.8)
            if e.code == 429:
                wait *= 2.5
            time.sleep(wait)
        except Exception as e:
            last_err = e
            time.sleep(base_delay * (2 ** attempt) + random.uniform(0.2, 0.8))
    raise RuntimeError(f"Failed to fetch {url} after {max_retries} attempts: {last_err}")


def clean_text(text: Optional[str]) -> str:
    if not text:
        return ""
    text = html_lib.unescape(text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def parse_price_lkr(raw: Optional[str]) -> Optional[float]:
    """Parse LKR price strings like 'Rs 79,000,000', 'Rs. 87M', '45.5 Million', '350 Lakhs'."""
    if not raw:
        return None
    s = raw.strip().lower()
    if any(k in s for k in ("negotiable only", "poa", "call for", "price on", "contact")):
        if not re.search(r"\d", s):
            return None
    # Skip per-perch / per-month prices if clearly labeled
    if any(k in s for k in ("per perch", "/perch", "per month", "/month")):
        return None

    m = re.search(r"([\d,]+(?:\.\d+)?)\s*(million|mn|m\b|lakhs?|lacs?|k\b)?", s)
    if not m:
        return None
    num = float(m.group(1).replace(",", ""))
    unit = (m.group(2) or "").lower()
    if unit in ("million", "mn", "m"):
        num *= 1_000_000
    elif unit in ("lakh", "lakhs", "lac", "lacs"):
        num *= 100_000
    elif unit == "k":
        num *= 1_000
    return round(num, 2)


def parse_number(raw: Optional[str]) -> Optional[float]:
    if not raw:
        return None
    m = re.search(r"([\d,]+(?:\.\d+)?)", str(raw))
    if not m:
        return None
    return float(m.group(1).replace(",", ""))


def parse_land_perches(raw: Optional[str]) -> Optional[float]:
    """Parse land size into perches (converts acres to perches: 1 acre = 160 perches)."""
    if not raw:
        return None
    s = str(raw).lower()
    val = parse_number(s)
    if val is None:
        return None
    if "acre" in s:
        return round(val * 160.0, 4)
    if "sq" in s and "ft" in s:
        # 1 perch = 272.25 sq.ft.
        return round(val / 272.25, 4)
    return round(val, 4)


def parse_house_sqft(raw: Optional[str]) -> Optional[float]:
    """Parse house floor area into sq.ft. (converts sq.m. if present)."""
    if not raw:
        return None
    s = str(raw).lower()
    val = parse_number(s)
    if val is None:
        return None
    if "sq.m" in s or "sqm" in s or "m2" in s or "square meter" in s:
        return round(val * 10.7639, 2)
    return round(val, 2)


def load_seen_ids(jsonl_path: Path) -> Set[str]:
    seen: Set[str] = set()
    if not jsonl_path.exists():
        return seen
    with jsonl_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                lid = str(obj.get("listing_id", "")).strip()
                if lid:
                    seen.add(lid)
            except json.JSONDecodeError:
                continue
    return seen


def export_jsonl_to_csv(jsonl_path: Path, csv_path: Path) -> int:
    """Convert JSONL records into a clean, deduplicated CSV file."""
    rows: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    if not jsonl_path.exists():
        return 0
    with jsonl_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            lid = str(obj.get("listing_id", ""))
            if lid and lid in seen:
                continue
            if lid:
                seen.add(lid)
            rows.append(obj)

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return len(rows)
