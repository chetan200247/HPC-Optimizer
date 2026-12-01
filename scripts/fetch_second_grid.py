"""
Fetch 4 years of hourly generation-by-fuel for a second grid from the EIA API,
to test whether the decomposed-forecasting advantage found for TVA generalises
to a renewables-heavy grid. CAISO (California) is the natural contrast case:
TVA is nuclear/hydro-heavy with a small, low-variance renewable share; CAISO
has a very large, weather-driven solar share (the "duck curve").

Mirrors src/acquisition/eia_fetcher.py's pagination pattern exactly, but is
kept as a separate, narrowly-scoped script (writes only to its own new output
path) rather than a modification of that TVA-specific, already-working script.

Usage (from project root):
    python scripts/fetch_second_grid.py
"""

import os
import time
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).parent.parent
OUT = ROOT / "data" / "raw" / "supply_ciso_all_years.csv"

EIA_URL = "https://api.eia.gov/v2/electricity/rto/fuel-type-data/data/"
PAGE_SIZE = 5000
RESPONDENT = "CISO"           # California ISO — EIA's code, confirmed live
FETCH_YEARS = ["2019", "2020", "2021", "2022"]   # same window as TVA


def fetch_one_year(api_key, year):
    start, end = f"{year}-01-01T00", f"{year}-12-31T23"
    all_records, offset = [], 0
    while True:
        params = {
            "api_key": api_key, "frequency": "hourly", "data[0]": "value",
            "facets[respondent][]": RESPONDENT, "start": start, "end": end,
            "sort[0][column]": "period", "sort[0][direction]": "asc",
            "offset": offset, "length": PAGE_SIZE,
        }
        r = requests.get(EIA_URL, params=params, timeout=30)
        r.raise_for_status()
        records = r.json().get("response", {}).get("data", [])
        if not records:
            break
        all_records.extend(records)
        print(f"  {year}: {len(all_records):,} records so far …")
        if len(records) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
        time.sleep(0.5)
    return pd.DataFrame(all_records)


def main():
    load_dotenv(dotenv_path=str(ROOT / ".env"))
    api_key = os.getenv("EIA_API_KEY", "")
    if not api_key:
        raise ValueError("EIA_API_KEY not found in .env")

    if OUT.exists():
        print(f"{OUT} already exists — skipping fetch (delete it to re-download).")
        return

    print(f"Fetching {RESPONDENT} (California ISO) hourly generation-by-fuel, "
         f"{FETCH_YEARS[0]}–{FETCH_YEARS[-1]} …")
    frames = [fetch_one_year(api_key, y) for y in FETCH_YEARS]
    combined = pd.concat(frames, ignore_index=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(OUT, index=False)
    print(f"\nSaved -> {OUT}  ({len(combined):,} rows)")
    print("Fuel types:", sorted(combined["fueltype"].unique()))


if __name__ == "__main__":
    main()
