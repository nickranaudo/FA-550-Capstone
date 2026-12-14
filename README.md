# Denial-Gap Screening Tool — Usage Guide

FA 550 capstone (Interactive Tool track), Nicholas Ranaudo.

**Live app:** https://fa-550-capstone-idddktzksdet5vlgh34o9c.streamlit.app/

## What it does

You load one lender's HMDA file. The tool tells you whether that lender denies home-purchase applications more often in high-poverty or high-minority New York census tracts than in low ones, comparing applications with the same loan product and income band. It also tells you whether the file is big enough to answer that at all.

**A gap is not evidence of discrimination.** Public HMDA has no credit scores or appraisals. The tool shows where to look, not why.

## Run it

```
pip install -r requirements.txt
streamlit run app/app.py
```

Run from this folder. The app opens in your browser.

## Use it on your own data

1. In the sidebar, choose **Upload my own HMDA file**.
2. Upload a CSV in the **public HMDA LAR format** (the FFIEC Data Browser download). It needs these columns: `lei, action_taken, loan_purpose, occupancy_type, business_or_commercial_purpose, lien_status, derived_dwelling_category, income, census_tract, loan_type, denial_reason-1, loan_to_value_ratio, debt_to_income_ratio, tract_minority_population_percent`. Other columns are ignored.
3. **Tab 1** checks the file: missing columns stop it, unexpected codes are counted, and it reports how many tracts match Census data. It covers **New York tracts only**.
4. **Tab 2** shows the gap with controls added one at a time, for both screens. The verdict uses loan product plus income band.
5. **Tab 3** says whether the file can answer the question, and lists every test the page runs.

No file? Choose **New York 2024 public file** and pick a lender.

## How to read a verdict

| Verdict | Meaning |
|---|---|
| Gap detected | The 95% interval is entirely above zero. |
| No gap of practical size | The interval includes zero and rules out a gap of 2 points or more. |
| Can't tell | The interval includes zero but is too wide to rule out a real gap. Most smaller files land here. |
| Too few applications | Fewer than 30 applications at one end of the screen. |

**Screens:** poverty compares tracts with over 20% of residents in poverty against 10% or under (ACS 2019–2023). Minority share compares 50%+ minority tracts against under 25% (from HMDA).

## What I found

After a Benjamini–Hochberg correction (5% false discovery rate), 18 of the 49 lenders with 500+ core applications show a collateral-denial gap under at least one screen. Most lenders' files are too small to tell. The minority-share screen flags 17 lenders and the poverty screen 3, but within lenders the minority gaps aren't significantly larger (26 of 43, p = 0.22). At matched group sizes the screens flag the same number of lenders uncorrected (10.4 vs 11), so the difference is mostly precision. Full write-up: `documentation.md`.

## Rebuild from the raw data

The shipped files in `data/` are all the app needs. To rebuild them from source:

1. **HMDA:** FFIEC HMDA Data Browser (ffiec.cfpb.gov/data-browser) → 2024 → State: New York → download the full LAR CSV. Save as `state_NY_HMDA.csv`.
2. **ACS:** data.census.gov → tables **B17001** and **B25077**, 2023 ACS 5-year, all census tracts in New York → download CSV. Keep the file names `ACSDT5Y2023.B17001-Data.csv` and `ACSDT5Y2023.B25077-Data.csv`.
3. Put all three in one folder and run `python pipeline/02_pipeline.py --raw <folder> --out <outfolder>`. Check the printed SHA-256 against `pipeline/validation_report.md`.
4. Run `python scripts/build_extract.py <outfolder>/hmda_acs_ny_2024.csv <folder>/state_NY_HMDA.csv`.
5. Run `python scripts/per_lender.py`, then `python scripts/test_holdout.py`.

## Files

- `documentation.md`: the full write-up. `decisions.md`: the AMR log. `data_dictionary.md`: every field.
- `pipeline/`: the A3/A4 pipeline that builds the joined dataset, with its validation report.

- `app/app.py`: the Streamlit app. `app/engine.py`: every calculation, shared by the app and scripts.
- `data/ny2024_lar.csv.gz`: the NY 2024 public LAR, cut to the needed columns (5 MB). `data/tract_poverty.csv`: tract poverty from ACS.
- `scripts/build_extract.py`: rebuilds both data files from the A3/A4 sources.
- `scripts/per_lender.py`: runs the capstone question across all large lenders → `results/per_lender.csv`, `results/per_lender_summary.txt`.
- `scripts/test_holdout.py`: runs five lenders' files on their own and checks they match the full run → `results/holdout_report.txt`.

## Known limits

- New York, 2024 format only. Earlier HMDA years use 2010 tracts and won't join.
- Uses the first-listed denial reason. A5 showed all four reasons give nearly the same collateral gap (2.3 vs. 2.6 points).
- The core sample is within 7 rows of A4's 103,883; the difference is tracts with no ACS poverty estimate.
- The correction covers the multi-lender run. A single lender's page runs 4 tests uncorrected, and Tab 3 says so.
