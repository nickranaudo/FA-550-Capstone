"""build_extract.py -- make the small files the app ships with.

Inputs (not shipped, too large): the A4 cleaned file (for tract poverty from ACS) and the
raw NY 2024 HMDA LAR. Outputs in data/:
  tract_poverty.csv   one row per NY census tract: ACS 2019-2023 poverty rate and flags
  ny2024_lar.csv.gz   the raw LAR, cut to the columns the tool needs (same format a user uploads)

Usage: python scripts/build_extract.py <hmda_acs_ny_2024.csv> <state_NY_HMDA.csv>
"""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from engine import REQUIRED

OUT = Path(__file__).resolve().parent.parent / "data"
clean, raw = sys.argv[1], sys.argv[2]
t = pd.read_csv(clean, usecols=["census_tract", "poverty_rate", "flag_poverty_moe_exceeds_rate"],
                dtype={"census_tract": str}, low_memory=False).dropna(subset=["census_tract", "poverty_rate"])
t["census_tract"] = t["census_tract"].str.replace(r"\.0$", "", regex=True)
t = t.drop_duplicates("census_tract")
assert t["census_tract"].str.fullmatch(r"\d{11}").all()
t.to_csv(OUT / "tract_poverty.csv", index=False)
lar = pd.read_csv(raw, usecols=REQUIRED, dtype=str)
lar.to_csv(OUT / "ny2024_lar.csv.gz", index=False, compression="gzip")
print(f"tracts: {len(t):,}  LAR rows: {len(lar):,}")
