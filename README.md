# Colombo District House Price Predictor (Sri Lanka)

**CM4371 — Machine Learning & Pattern Recognition (Continuous Assessment)**

An end-to-end Sri Lankan machine learning project that collects live Colombo District residential house listings, builds a cleaned & deduplicated multi-source dataset, trains and tunes gradient-boosted ensemble models against a baseline, and serves interactive price predictions via a web application.

---

## Published Dataset

- **Kaggle Dataset:** https://www.kaggle.com/datasets/mohamedasry/colombo-district-house-prices-dataset-sri-lanka
- **Data Card:** See [DATASET_CARD.md](DATASET_CARD.md)
- **Summary:** **7,200 unique Colombo District houses** across **48 canonical towns** (`Colombo 01`–`Colombo 15` and 33 Colombo District towns), merged and deduplicated from **13,811 raw listings** collected on 30 December 2026 from `ikman.lk` and `LankaPropertyWeb.com`.

---

## Repository Structure

```text
colombo-house-price-predictor/
├── scraper/
│   ├── common.py                 # Shared HTTP retries, unit parsers, JSONL->CSV export
│   ├── scrape_ikman.py           # Resumable ikman.lk Colombo house scraper
│   └── scrape_lpw.py             # Resumable LankaPropertyWeb Colombo house scraper
├── src/
│   └── preprocess.py             # Merge, clean, standardize towns, enrich GPS, deduplicate
├── data/
│   ├── raw/                      # Local raw scraped dumps (gitignored)
│   └── processed/
│       ├── colombo_houses_dataset.csv
│       └── preprocessing_summary.json
├── notebooks/                    # Exploratory Data Analysis & experiments
├── app/                          # Interactive web app for house price prediction
├── DATASET_CARD.md               # Dataset documentation & limitations
└── README.md
```

---

## Reproducing Data Collection & Preprocessing

```bash
# 1. (Optional) Re-scrape live Colombo District house listings
python3 -m scraper.scrape_ikman --max-pages 400 --workers 10 --out-dir data/raw
python3 -m scraper.scrape_lpw --max-pages 200 --workers 8 --out-dir data/raw

# 2. Merge, clean, normalize towns, engineer features, and deduplicate
python3 -m src.preprocess
```

---

## Modeling & Application *(In Progress)*
- **Baseline:** Linear Regression
- **Advanced Models:** LightGBM, CatBoost, XGBoost, and Stacking/Voting Ensemble (hyperparameter-tuned with cross-validation)
- **Web App:** Streamlit interactive Colombo House Price Predictor
