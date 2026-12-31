# Colombo District House Prices Dataset (Sri Lanka — Late 2026)

## Overview
A cleaned, deduplicated, multi-source dataset of **7,200 unique residential houses for sale in Colombo District, Sri Lanka**, collected on **30 December 2026** from Sri Lanka's two largest real estate portals: **ikman.lk** and **LankaPropertyWeb.com**.

Designed for Sri Lankan real estate price prediction, geospatial analysis, and tabular machine learning (CM4371 — Machine Learning & Pattern Recognition).

---

## Data Sources & Collection Methodology
- **Sources:**
  - `ikman.lk` (Houses for Sale — Colombo District): 9,972 raw listings scraped → **5,287** retained after cleaning & deduplication (73.4%).
  - `LankaPropertyWeb.com` (Houses for Sale — Colombo): 3,839 raw listings scraped → **1,913** retained after cleaning & deduplication (26.6%).
- **Collection Period:** Cross-sectional market snapshot of active listings collected on **30 December 2026**.
- **Cleaning & Deduplication Summary (13,811 raw → 7,200 clean):**
  - Filtered out **854** out-of-district listings (e.g., Gampaha, Kandy, Galle, Kalutara) leaked by broad search results.
  - Removed **488** invalid/sold/outlier records (missing core specs, placeholder prices `< Rs. 5M` or typos `> Rs. 1B`, unrealistic floor areas `< 400` or `> 20,000 sqft`, land sizes `< 2` or `> 120 perches`).
  - Removed **5,269 duplicates** (**4,541** within-site broker re-posts + **728** cross-site duplicates posted on both portals) to prevent train/test data leakage.
  - Standardized all locations to **48 canonical Colombo District towns** using official Sri Lankan zero-padded postal zones (`Colombo 01` – `Colombo 15`) and standardized town names (e.g., `Thalawathugoda`, `Kotte`, `Battaramulla`, `Nugegoda`).

---

## Dataset Summary
- **Records:** 7,200 unique houses
- **Columns:** 21
- **Towns Covered:** 48 canonical Colombo District towns / postal zones
- **Asking Price (`price_lkr`):** Min `Rs. 5,200,000` | Median `Rs. 57,000,000` | Mean `Rs. 90,600,026` | Max `Rs. 950,000,000`
- **House Size (`house_size_sqft`):** Min `440` | Median `2,900` | Max `19,974` sq.ft.
- **Land Size (`land_size_perches`):** Min `2.0` | Median `10.0` | Max `117.0` perches

---

## Column Descriptions

| Column | Type | Description |
| :--- | :--- | :--- |
| `source` | string | Source portal (`ikman` or `lankapropertyweb`). Metadata only—exclude from ML model inputs. |
| `town` | string | Canonical Colombo District town / postal zone (48 standardized towns and `Colombo 01`–`Colombo 15`). |
| `district` | string | Always `Colombo`. |
| `bedrooms` | int | Number of bedrooms (1–12). |
| `bathrooms` | int | Number of bathrooms / WCs (1–12). |
| `house_size_sqft` | float | Floor area of the house in square feet (440–19,974). |
| `land_size_perches` | float | Land plot area in perches (2.0–117.0; 1 acre = 160 perches). |
| `latitude` | float | Town centroid latitude (WGS84, 100% populated). |
| `longitude` | float | Town centroid longitude (WGS84, 100% populated). |
| `distance_to_colombo_km` | float | Haversine distance (km) from the town centroid to Colombo Fort (`6.9344, 79.8428`). |
| `storeys` | int (nullable) | Number of storeys (1–5), combined from structured fields and text extraction (61.7% populated). |
| `furnishing` | string | `Unfurnished`, `Furnished`, `Semi-furnished`, or `Unknown`. |
| `is_brand_new` | int (0/1) | `1` if listing indicates newly built / brand new house. |
| `has_pool` | int (0/1) | `1` if listing text mentions a swimming/plunge pool. |
| `has_ac` | int (0/1) | `1` if listing text mentions air conditioning. |
| `has_solar` | int (0/1) | `1` if listing text mentions solar power / solar hot water. |
| `has_rooftop` | int (0/1) | `1` if listing text mentions a rooftop / roof terrace. |
| `has_maids_room` | int (0/1) | `1` if listing text mentions a maid's / domestic room or toilet. |
| `is_gated_community` | int (0/1) | `1` if listing text mentions a gated community, housing scheme, or 24/7 security. |
| `has_parking` | int (0/1) | `1` if listing text mentions parking / garage / carport. |
| `price_lkr` | int | **Target variable:** Asking sale price in Sri Lankan Rupees (LKR). |

---

## Known Limitations
1. **Asking Prices vs. Transaction Prices:** Listed prices represent seller/broker asking prices, not final deed transaction prices (negotiation margins typically range 5–15%).
2. **Town-Level Coordinates:** `latitude`, `longitude`, and `distance_to_colombo_km` represent town centroids rather than exact street-level house coordinates, so micro-location factors (e.g., main road frontage vs. narrow lane) are not captured.
3. **Text-Extracted Amenity Flags:** Binary amenity features (`has_pool`, `has_ac`, `has_parking`, etc.) were extracted via regex keyword mining on listing titles and descriptions; a value of `0` means *not mentioned in the ad text* rather than confirmed absent.
4. **Point-in-Time Snapshot:** Prices reflect late-December 2026 Colombo market conditions and may shift with future inflation or interest rate changes.
5. **Missing `storeys` and `furnishing`:** `storeys` is missing for 38.3% of listings and `furnishing` is `Unknown` for 79.7% of listings because `ikman.lk` does not enforce those as structured fields.
