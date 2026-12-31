"""Merge, clean, normalize, enrich, and deduplicate raw Colombo house listings.

Reads:
    data/raw/ikman_colombo_houses.csv
    data/raw/lpw_colombo_houses.csv

Writes:
    data/processed/colombo_houses_dataset.csv
    data/processed/preprocessing_summary.json

Usage:
    python3 -m src.preprocess
"""

from __future__ import annotations

import csv
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

RAW_IKMAN = Path("data/raw/ikman_colombo_houses.csv")
RAW_LPW = Path("data/raw/lpw_colombo_houses.csv")
OUT_CSV = Path("data/processed/colombo_houses_dataset.csv")
OUT_SUMMARY = Path("data/processed/preprocessing_summary.json")

# Colombo Fort / City Center reference point
COLOMBO_FORT_LAT = 6.9344
COLOMBO_FORT_LNG = 79.8428

# Canonical 48 Colombo District suburbs (official Colombo 01-15 postal format + 33 towns)
CANONICAL_SUBURBS = {
    "Angoda", "Athurugiriya", "Avissawella", "Battaramulla", "Boralesgamuwa",
    "Colombo 01", "Colombo 02", "Colombo 03", "Colombo 04", "Colombo 05",
    "Colombo 06", "Colombo 07", "Colombo 08", "Colombo 09", "Colombo 10",
    "Colombo 11", "Colombo 12", "Colombo 13", "Colombo 14", "Colombo 15",
    "Dehiwala", "Godagama", "Hanwella", "Homagama", "Kaduwela",
    "Kalubowila", "Kesbewa", "Kohuwala", "Kolonnawa", "Kotikawatta",
    "Kottawa", "Kotte", "Maharagama", "Malabe", "Meegoda",
    "Moratuwa", "Mount Lavinia", "Nawagamuwa", "Nawala", "Nugegoda",
    "Olaboduwa", "Padukka", "Pannipitiya", "Piliyandala", "Polgasowita",
    "Rajagiriya", "Ratmalana", "Thalawathugoda", "Wellampitiya",
}

# Map Colombo District spelling variants & micro-neighborhoods -> canonical suburb
SUBURB_ALIAS_MAP = {
    # Spelling variants
    "talawatugoda": "Thalawathugoda",
    "rathmalana": "Ratmalana",
    "mt lavinia": "Mount Lavinia",
    "mt. lavinia": "Mount Lavinia",
    "dehiwala-mount lavinia": "Dehiwala",
    "kottawa-pannipitiya": "Kottawa",
    "kotikawatte": "Kotikawatta",
    "wellampitiye": "Wellampitiya",
    "boralesgamuwe": "Boralesgamuwa",
    # Colombo 01-15 official Wikipedia/postal names & unpadded variants
    "colombo 1": "Colombo 01", "fort": "Colombo 01",
    "colombo 2": "Colombo 02", "slave island": "Colombo 02", "kompanna veediya": "Colombo 02",
    "colombo 3": "Colombo 03", "kollupitiya": "Colombo 03", "colpetty": "Colombo 03",
    "colombo 4": "Colombo 04", "bambalapitiya": "Colombo 04",
    "colombo 5": "Colombo 05", "havelock town": "Colombo 05", "kirulapone": "Colombo 05",
    "kirulapona": "Colombo 05", "narahenpita": "Colombo 05", "thimbirigasyaya": "Colombo 05",
    "colombo 6": "Colombo 06", "wellawatte": "Colombo 06", "wellawatta": "Colombo 06", "pamankada": "Colombo 06",
    "colombo 7": "Colombo 07", "cinnamon gardens": "Colombo 07", "kurunduwatta": "Colombo 07",
    "colombo 8": "Colombo 08", "borella": "Colombo 08",
    "colombo 9": "Colombo 09", "dematagoda": "Colombo 09",
    "maradana": "Colombo 10", "panchikawatta": "Colombo 10",
    "pettah": "Colombo 11",
    "hulftsdorp": "Colombo 12",
    "kotahena": "Colombo 13", "bloemendhal": "Colombo 13",
    "grandpass": "Colombo 14",
    "mattakkuliya": "Colombo 15", "modara": "Colombo 15", "mutwal": "Colombo 15", "madampitiya": "Colombo 15",
    # Colombo District micro-neighborhoods -> parent canonical suburb
    "pita kotte": "Kotte",
    "pitakotte": "Kotte",
    "ethul kotte": "Kotte",
    "ethulkotte": "Kotte",
    "sri jayawardenepura kotte": "Kotte",
    "madiwela": "Kotte",
    "beddagana": "Kotte",
    "pelawatte": "Battaramulla",
    "pelawatta": "Battaramulla",
    "koswatta": "Battaramulla",
    "koswatte": "Battaramulla",
    "akuregoda": "Battaramulla",
    "hokandara": "Thalawathugoda",
    "kalalgoda": "Thalawathugoda",
    "thalahena": "Malabe",
    "kothalawala": "Kaduwela",
    "kotalawala": "Kaduwela",
    "pepiliyana": "Nugegoda",
    "mirihana": "Nugegoda",
    "thalapathpitiya": "Nugegoda",
    "delkanda": "Nugegoda",
    "udahamulla": "Nugegoda",
    "embuldeniya": "Nugegoda",
    "pagoda": "Nugegoda",
    "gangodawila": "Nugegoda",
    "wijerama": "Nugegoda",
    "nawinna": "Maharagama",
    "wattegedara": "Maharagama",
    "pamunuwa": "Maharagama",
    "mattegoda": "Kottawa",
    "rukmalgama": "Kottawa",
    "katubedda": "Moratuwa",
    "rawathawatta": "Moratuwa",
    "soysapura": "Moratuwa",
    "attidiya": "Dehiwala",
    "karagampitiya": "Dehiwala",
    "nedimala": "Dehiwala",
    "bellanwila": "Boralesgamuwa",
    "werahera": "Boralesgamuwa",
    "bokundara": "Piliyandala",
    "madapatha": "Piliyandala",
    "kahathuduwa": "Polgasowita",
    "panagoda": "Homagama",
    "pitipana": "Homagama",
    "mulleriyawa": "Angoda",
    "himbutana": "Angoda",
    "gothatuwa": "Kotikawatta",
    "idama": "Moratuwa",
    "kaldemulla": "Moratuwa",
    "lunawa": "Moratuwa",
}

# Fallback coordinates for any canonical suburb without polygon coords in ikman
FALLBACK_COORDS = {
    "Colombo 01": (6.9344, 79.8428),
    "Colombo 02": (6.9218, 79.8520),
    "Colombo 11": (6.9369, 79.8505),
    "Olaboduwa": (6.7625, 79.9610),
}

OUTPUT_COLUMNS = [
    "source",
    "town",
    "district",
    "bedrooms",
    "bathrooms",
    "house_size_sqft",
    "land_size_perches",
    "latitude",
    "longitude",
    "distance_to_colombo_km",
    "storeys",
    "furnishing",
    "is_brand_new",
    "has_pool",
    "has_ac",
    "has_solar",
    "has_rooftop",
    "has_maids_room",
    "is_gated_community",
    "has_parking",
    "price_lkr",
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 3)


def normalize_suburb(raw: str) -> Optional[str]:
    s = re.sub(r"\s+", " ", (raw or "").strip())
    if not s:
        return None
    if s in CANONICAL_SUBURBS:
        return s
    low = s.lower()
    if low in SUBURB_ALIAS_MAP:
        return SUBURB_ALIAS_MAP[low]
    # Handle "Colombo 05" / "Colombo-5" patterns -> always zero-padded "Colombo 05"
    m = re.match(r"^colombo[\s\-]*0?(\d{1,2})$", low)
    if m:
        num = int(m.group(1))
        if 1 <= num <= 15:
            return f"Colombo {num:02d}"
    # Case-insensitive check against canonical suburbs
    for cs in CANONICAL_SUBURBS:
        if cs.lower() == low:
            return cs
    return None


def parse_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def extract_storeys(floors_raw: str, text: str) -> Optional[int]:
    f = parse_float(floors_raw)
    if f is not None and 1 <= int(round(f)) <= 5:
        return int(round(f))
    t = text.lower()
    patterns = [
        (r"\b(single|one|1)[\s\-]*(stor(?:ey|y|ied)|floor)\b", 1),
        (r"\b(two|double|2)[\s\-]*(stor(?:ey|y|ied)|floor)\b", 2),
        (r"\b(three|triple|3)[\s\-]*(stor(?:ey|y|ied)|floor)\b", 3),
        (r"\b(four|4)[\s\-]*(stor(?:ey|y|ied)|floor)\b", 4),
        (r"\b(five|5)[\s\-]*(stor(?:ey|y|ied)|floor)\b", 5),
    ]
    for pat, val in patterns:
        if re.search(pat, t):
            return val
    return None


def extract_furnishing(raw_furn: str, text: str) -> str:
    rf = (raw_furn or "").strip().lower()
    if "semi" in rf:
        return "Semi-furnished"
    if "unfurnished" in rf:
        return "Unfurnished"
    if "furnished" in rf:
        return "Furnished"
    t = text.lower()
    if re.search(r"\bsemi[\s\-]*furnished\b", t):
        return "Semi-furnished"
    if re.search(r"\bunfurnished\b", t):
        return "Unfurnished"
    if re.search(r"\b(fully[\s\-]*furnished|furnished house|with furniture)\b", t):
        return "Furnished"
    return "Unknown"


def extract_text_flags(age_raw: str, text: str) -> Dict[str, int]:
    t = text.lower()
    age_l = (age_raw or "").strip().lower()
    is_brand_new = int(
        age_l in ("1 year", "0 years", "brand new")
        or bool(re.search(r"\b(brand[\s\-]*new|newly[\s\-]*built|just[\s\-]*completed)\b", t))
    )
    has_pool = int(bool(re.search(r"\b(swimming\s*pool|plunge\s*pool|private\s*pool|pool\b)", t)))
    has_ac = int(bool(re.search(r"\b(air[\s\-]*condition\w*|a/c|fully\s*ac|ac\s*room|\bac\b)", t)))
    has_solar = int(bool(re.search(r"\b(solar|hot\s*water\s*solar|net\s*metering|kw\s*solar)\b", t)))
    has_rooftop = int(bool(re.search(r"\b(roof\s*top|rooftop|roof\s*terrace)\b", t)))
    has_maids = int(bool(re.search(r"\b(maid'?s?\s*room|servant'?s?\s*room|domestic\s*room|maid'?s?\s*toilet)\b", t)))
    is_gated = int(bool(re.search(r"\b(gated\s*community|gated\s*residence|housing\s*scheme|24[\s/]*7\s*security)\b", t)))
    has_parking = int(bool(re.search(r"\b(parking|garage|car\s*port|car\s*park|vehicles?\s*park)\b", t)))
    return {
        "is_brand_new": is_brand_new,
        "has_pool": has_pool,
        "has_ac": has_ac,
        "has_solar": has_solar,
        "has_rooftop": has_rooftop,
        "has_maids_room": has_maids,
        "is_gated_community": is_gated,
        "has_parking": has_parking,
    }


def main() -> None:
    with RAW_IKMAN.open("r", encoding="utf-8") as f:
        ik_rows = list(csv.DictReader(f))
    with RAW_LPW.open("r", encoding="utf-8") as f:
        lpw_rows = list(csv.DictReader(f))

    # Build suburb -> (lat, lng) lookup from ikman polygons
    coords_by_suburb: Dict[str, Tuple[List[float], List[float]]] = defaultdict(lambda: ([], []))
    for r in ik_rows:
        sub = normalize_suburb(r.get("suburb", ""))
        lat = parse_float(r.get("latitude"))
        lng = parse_float(r.get("longitude"))
        if sub and lat is not None and lng is not None:
            coords_by_suburb[sub][0].append(lat)
            coords_by_suburb[sub][1].append(lng)

    suburb_centroids: Dict[str, Tuple[float, float]] = {}
    for sub, (lats, lngs) in coords_by_suburb.items():
        suburb_centroids[sub] = (round(statistics.median(lats), 6), round(statistics.median(lngs), 6))
    for sub, pair in FALLBACK_COORDS.items():
        suburb_centroids.setdefault(sub, pair)

    raw_rows = ik_rows + lpw_rows
    stats: Dict[str, Any] = {
        "raw_counts": {"ikman": len(ik_rows), "lankapropertyweb": len(lpw_rows), "total": len(raw_rows)},
        "dropped": Counter(),
        "dropped_non_colombo_suburbs": Counter(),
        "mapped_aliases": Counter(),
    }

    cleaned: List[Dict[str, Any]] = []
    for r in raw_rows:
        src = r.get("source", "").strip()
        avail = (r.get("availability") or "").strip().lower()
        if avail == "sold":
            stats["dropped"]["sold_listing"] += 1
            continue

        raw_sub = (r.get("suburb") or "").strip()
        suburb = normalize_suburb(raw_sub)
        if not suburb:
            stats["dropped"]["non_colombo_suburb"] += 1
            stats["dropped_non_colombo_suburbs"][raw_sub] += 1
            continue
        if raw_sub != suburb:
            stats["mapped_aliases"][f"{raw_sub} -> {suburb}"] += 1

        price = parse_float(r.get("price_lkr"))
        beds = parse_float(r.get("bedrooms"))
        baths = parse_float(r.get("bathrooms"))
        sqft = parse_float(r.get("house_size_sqft"))
        perches = parse_float(r.get("land_size_perches"))

        if any(v is None for v in (price, beds, baths, sqft, perches)):
            stats["dropped"]["missing_core_numeric"] += 1
            continue

        # Domain range filters for realistic Colombo District houses
        if price < 5_000_000 or price > 1_000_000_000:
            stats["dropped"]["price_out_of_range"] += 1
            continue
        if beds < 1 or beds > 12:
            stats["dropped"]["bedrooms_out_of_range"] += 1
            continue
        if baths < 1 or baths > 12:
            stats["dropped"]["bathrooms_out_of_range"] += 1
            continue
        if sqft < 400 or sqft > 20_000:
            stats["dropped"]["sqft_out_of_range"] += 1
            continue
        if perches < 2.0 or perches > 120.0:
            stats["dropped"]["perches_out_of_range"] += 1
            continue

        price_per_sqft = price / sqft
        if price_per_sqft < 1_500 or price_per_sqft > 250_000:
            stats["dropped"]["price_per_sqft_outlier"] += 1
            continue

        lat = parse_float(r.get("latitude"))
        lng = parse_float(r.get("longitude"))
        if lat is None or lng is None:
            lat, lng = suburb_centroids.get(suburb, (COLOMBO_FORT_LAT, COLOMBO_FORT_LNG))

        dist_km = haversine_km(lat, lng, COLOMBO_FORT_LAT, COLOMBO_FORT_LNG)
        full_text = f"{r.get('title', '')} {r.get('description', '')}"
        storeys = extract_storeys(r.get("floors", ""), full_text)
        furnishing = extract_furnishing(r.get("furnishing", ""), full_text)
        flags = extract_text_flags(r.get("age_of_building", ""), full_text)

        cleaned.append({
            "source": src,
            "town": suburb,
            "district": "Colombo",
            "bedrooms": int(round(beds)),
            "bathrooms": int(round(baths)),
            "house_size_sqft": round(sqft, 1),
            "land_size_perches": round(perches, 2),
            "latitude": round(lat, 6),
            "longitude": round(lng, 6),
            "distance_to_colombo_km": dist_km,
            "storeys": storeys if storeys is not None else "",
            "furnishing": furnishing,
            **flags,
            "price_lkr": int(round(price)),
        })

    # Deduplicate (keep row with richer metadata: non-empty storeys, non-Unknown furnishing)
    def richness(row: Dict[str, Any]) -> int:
        score = 0
        if row["storeys"] != "":
            score += 2
        if row["furnishing"] != "Unknown":
            score += 1
        score += sum(row[k] for k in (
            "is_brand_new", "has_pool", "has_ac", "has_solar",
            "has_rooftop", "has_maids_room", "is_gated_community", "has_parking"
        ))
        return score

    dedup_map: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
    dup_within = 0
    dup_cross = 0
    for row in cleaned:
        key = (
            row["town"],
            round(row["price_lkr"], -4),
            round(row["land_size_perches"], 1),
            round(row["house_size_sqft"], -1),
            row["bedrooms"],
            row["bathrooms"],
        )
        if key in dedup_map:
            existing = dedup_map[key]
            if existing["source"] == row["source"]:
                dup_within += 1
            else:
                dup_cross += 1
            if richness(row) > richness(existing):
                dedup_map[key] = row
        else:
            dedup_map[key] = row

    final_rows = list(dedup_map.values())
    final_rows.sort(key=lambda x: (x["town"], x["price_lkr"]))

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        writer.writerows(final_rows)

    # Final statistics for reporting
    by_src = Counter(r["source"] for r in final_rows)
    by_sub = Counter(r["town"] for r in final_rows)
    prices = [r["price_lkr"] for r in final_rows]
    sqfts = [r["house_size_sqft"] for r in final_rows]
    perches_list = [r["land_size_perches"] for r in final_rows]
    storeys_filled = sum(1 for r in final_rows if r["storeys"] != "")
    furn_counts = Counter(r["furnishing"] for r in final_rows)
    flag_rates = {
        k: sum(r[k] for r in final_rows)
        for k in (
            "is_brand_new", "has_pool", "has_ac", "has_solar",
            "has_rooftop", "has_maids_room", "is_gated_community", "has_parking"
        )
    }

    summary = {
        "raw_counts": stats["raw_counts"],
        "dropped_reasons": dict(stats["dropped"]),
        "top_dropped_non_colombo": stats["dropped_non_colombo_suburbs"].most_common(15),
        "top_mapped_aliases": stats["mapped_aliases"].most_common(20),
        "pre_dedup_count": len(cleaned),
        "duplicates_removed": {
            "within_source": dup_within,
            "cross_source": dup_cross,
            "total": dup_within + dup_cross,
        },
        "final_counts": {
            "total": len(final_rows),
            "by_source": dict(by_src),
            "unique_suburbs": len(by_sub),
            "top_15_suburbs": by_sub.most_common(15),
        },
        "final_distributions": {
            "price_lkr": {
                "min": min(prices),
                "median": int(statistics.median(prices)),
                "mean": int(statistics.mean(prices)),
                "max": max(prices),
            },
            "house_size_sqft": {
                "min": min(sqfts),
                "median": round(statistics.median(sqfts), 1),
                "max": max(sqfts),
            },
            "land_size_perches": {
                "min": min(perches_list),
                "median": round(statistics.median(perches_list), 2),
                "max": max(perches_list),
            },
        },
        "engineered_coverage": {
            "latitude_longitude_pct": 100.0,
            "distance_to_colombo_km_pct": 100.0,
            "storeys_filled": storeys_filled,
            "storeys_pct": round(storeys_filled / len(final_rows) * 100, 1),
            "furnishing_counts": dict(furn_counts),
            "binary_feature_counts": flag_rates,
        },
    }
    OUT_SUMMARY.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"Raw total:          {stats['raw_counts']['total']:,} (ikman={len(ik_rows):,}, lpw={len(lpw_rows):,})")
    print(f"Dropped (cleaning): {sum(stats['dropped'].values()):,} -> {dict(stats['dropped'])}")
    print(f"Pre-dedup rows:     {len(cleaned):,}")
    print(f"Duplicates removed: {dup_within + dup_cross:,} (within={dup_within:,}, cross-site={dup_cross:,})")
    print(f"FINAL CLEAN ROWS:   {len(final_rows):,} (ikman={by_src['ikman']:,}, lpw={by_src['lankapropertyweb']:,})")
    print(f"Unique suburbs:     {len(by_sub)} | Storeys filled: {storeys_filled:,} ({summary['engineered_coverage']['storeys_pct']}%)")
    print(f"Saved dataset ->    {OUT_CSV}")
    print(f"Saved summary ->    {OUT_SUMMARY}")


if __name__ == "__main__":
    main()
