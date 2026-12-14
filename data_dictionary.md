# Data Dictionary

## Input columns (public HMDA LAR format)

The app and scripts read these 14 columns; any other columns are ignored. Codes follow the CFPB's HMDA public file specification.

| Column | Meaning | Used as |
|---|---|---|
| `lei` | Legal Entity Identifier of the lender | Lender selector; per-lender runs |
| `action_taken` | 1 originated, 2 approved not accepted, 3 denied, 4 withdrawn, 5 incomplete, 6 purchased, 7–8 preapproval | Core sample keeps 1–3; 3 = denied |
| `loan_purpose` | 1 home purchase, 2 improvement, 31/32 refinance, 4 other, 5 n/a | Core sample keeps 1 |
| `occupancy_type` | 1 principal residence, 2 second, 3 investment | Core sample keeps 1 |
| `business_or_commercial_purpose` | 1 yes, 2 no | Core sample keeps 2 |
| `lien_status` | 1 first, 2 subordinate | Core sample keeps 1 |
| `derived_dwelling_category` | Dwelling type and construction | Core sample keeps "Single Family (1-4 Units):Site-Built" |
| `income` | Gross annual income, $ thousands | ×1000; must be > 0; income band |
| `census_tract` | 11-digit tract FIPS (state + county + tract) | Join to ACS poverty |
| `loan_type` | 1 conventional, 2 FHA, 3 VA, 4 USDA | Control |
| `denial_reason-1` | First-listed denial reason; 4 = collateral | Collateral outcome |
| `loan_to_value_ratio` | Combined LTV, % | LTV band control (values > 250 dropped) |
| `debt_to_income_ratio` | Binned at the ends (e.g. "<20%", "50%-60%"), exact 36–49 | DTI band control |
| `tract_minority_population_percent` | % of tract population that is minority (from Census, attached by FFIEC) | Minority screen |

## Shipped data files

| File | Rows | Columns |
|---|---|---|
| `data/ny2024_lar.csv.gz` | 383,614 (all NY 2024 applications) | The 14 columns above, as text |
| `data/tract_poverty.csv` | 5,157 NY tracts with HMDA applications | `census_tract`; `poverty_rate` (% of poverty universe below poverty, ACS 2019–2023 B17001); `flag_poverty_moe_exceeds_rate` (margin of error larger than the rate) |

## Derived fields (`app/engine.py`, `prepare`)

| Field | Definition |
|---|---|
| `denied` | 1 if `action_taken` = 3 |
| `collateral` | 1 if denied and `denial_reason-1` = 4 |
| `income_band` | <$75k, $75–125k, $125–200k, $200k+ |
| `ltv_band` | (0,60], (60,80], (80,90], (90,95], (95,100], over 100 |
| `dti_band` | <20%, 20–30%, 30–36%, 36–42%, 43–49%, 50–60%, >60% |
| `poverty` | 1 if tract poverty > 20%; 0 if ≤ 10%; otherwise excluded |
| `minority` | 1 if tract minority ≥ 50%; 0 if < 25%; otherwise excluded |

## Results files

| File | Contents |
|---|---|
| `results/per_lender.csv` | One row per lender × screen × outcome: gap, CI half-width, SE, group sizes, verdict, smallest detectable gap, p-value, BH flags |
| `results/per_lender_summary.txt` | Counts, falsification tests, paired screen comparison |
| `results/holdout_report.txt` | Held-out lender test output |
| `results/holdout/*.csv` | Five lenders' files in upload format, for testing the upload path |
