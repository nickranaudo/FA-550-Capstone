"""
01_profile.py  --  A3 pre-cleaning profile of the raw datasets
Author: Nicholas Ranaudo (FA 550, A3)
AI note: first draft written with Claude (Anthropic); see amr_log.csv for what was checked.

What this does
--------------
Reads the three raw files UNCHANGED and writes a profile of each, plus a
pre-integration check of how they will join. Nothing here cleans or modifies
data; it only describes it. Output feeds profile.md.

    data/raw/state_NY_HMDA.csv                   primary   (HMDA LAR, NY, 2024)
    data/raw/ACSDT5Y2023.B25077-Data.csv         complement (median home value, tract)
    data/raw/ACSDT5Y2023.B17001-Data.csv         complement (poverty status, tract)

Writes to pipeline/profile_output/:
    profile_report.md          human-readable summary (tables you can paste from)
    hmda_variable_inventory.csv
    acs_variable_inventory.csv

Run from anywhere:  python pipeline/01_profile.py
Optional:           python pipeline/01_profile.py --raw <folder with raw files>
"""

import argparse
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------- paths ----
PROJECT = Path(__file__).resolve().parent.parent
HMDA_FILE = "state_NY_HMDA.csv"
B25077_FILE = "ACSDT5Y2023.B25077-Data.csv"
B17001_FILE = "ACSDT5Y2023.B17001-Data.csv"

# HMDA does not use blank cells for "missing". It uses several text/number
# codes, each meaning something different. Profiling them separately matters:
# "NA" (not applicable) is not the same thing as "Exempt" (lender not required
# to report) or 1111 (exempt, coded-field version).
HMDA_SENTINELS = {
    "NA": "not applicable / not available",
    "Exempt": "lender partially exempt (text fields)",
    "1111": "lender partially exempt (coded fields)",
    "8888": "not applicable (age fields)",
    "9999": "no co-applicant (age fields)",
    "": "blank cell",
}

# Variables the analysis actually leans on. The other ~80 HMDA columns get the
# inventory treatment only.
HMDA_NUMERIC = ["loan_amount", "income", "interest_rate", "rate_spread",
                "loan_to_value_ratio", "property_value", "loan_term",
                "total_loan_costs", "tract_population",
                "tract_minority_population_percent",
                "tract_to_msa_income_percentage",
                "tract_median_age_of_housing_units"]

HMDA_CATEGORICAL = {
    "action_taken": {"1": "Originated", "2": "Approved, not accepted",
                     "3": "Denied", "4": "Withdrawn", "5": "File closed (incomplete)",
                     "6": "Purchased loan", "7": "Preapproval denied",
                     "8": "Preapproval approved, not accepted"},
    "loan_type": {"1": "Conventional", "2": "FHA", "3": "VA", "4": "USDA/FSA/RHS"},
    "loan_purpose": {"1": "Home purchase", "2": "Home improvement",
                     "31": "Refinance", "32": "Cash-out refinance",
                     "4": "Other purpose", "5": "Not applicable"},
    "occupancy_type": {"1": "Principal residence", "2": "Second residence",
                       "3": "Investment property"},
    "lien_status": {"1": "First lien", "2": "Subordinate lien"},
    "derived_race": None,
    "derived_sex": None,
    "debt_to_income_ratio": None,
    "county_code": None,
}


def md_table(df: pd.DataFrame, index=True) -> str:
    """DataFrame -> Markdown table without needing the 'tabulate' package."""
    d = df.reset_index() if index else df
    cols = [str(c) for c in d.columns]
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in d.iterrows():
        out.append("| " + " | ".join("" if pd.isna(x) else str(x) for x in r) + " |")
    return "\n".join(out)


def numeric_summary(s: pd.Series) -> dict:
    n = pd.to_numeric(s, errors="coerce")
    q = n.quantile([0.01, 0.25, 0.5, 0.75, 0.99])
    return {"n_numeric": int(n.notna().sum()), "min": n.min(), "p01": q[0.01],
            "p25": q[0.25], "median": q[0.5], "p75": q[0.75], "p99": q[0.99],
            "max": n.max(), "mean": round(n.mean(), 2)}


# ------------------------------------------------------------- loaders -----
def load_hmda(raw: Path) -> pd.DataFrame:
    # dtype=str + keep_default_na=False: read every cell exactly as published,
    # so "NA", "Exempt" and "" stay distinguishable instead of all becoming NaN,
    # and census_tract keeps its 11-character string form.
    return pd.read_csv(raw / HMDA_FILE, dtype=str, keep_default_na=False)


def load_acs(raw: Path, fname: str) -> pd.DataFrame:
    # Row 2 of a data.census.gov export is a row of human-readable labels,
    # not data -> skiprows=[1]. Trailing comma creates an empty 'Unnamed' column.
    df = pd.read_csv(raw / fname, dtype=str, skiprows=[1], keep_default_na=False)
    return df.loc[:, ~df.columns.str.startswith("Unnamed")]


# ------------------------------------------------------------ profilers ----
def profile_hmda(d: pd.DataFrame, out: list) -> pd.DataFrame:
    out.append("## 1. Primary: HMDA LAR, New York, 2024\n")
    out.append(f"- Rows: **{len(d):,}**  |  Columns: **{d.shape[1]}**")
    out.append(f"- activity_year values: {d['activity_year'].unique().tolist()}  |  "
               f"state_code values: {d['state_code'].unique().tolist()}")
    out.append(f"- Exact duplicate rows: **{d.duplicated().sum():,}** "
               "(public HMDA has no application ID, so identical rows are not "
               "automatically errors; see quality concerns)")
    out.append(f"- Distinct lenders (lei): {d['lei'].nunique():,}  |  "
               f"distinct census tracts: {d['census_tract'].nunique():,}\n")

    # Variable inventory: every column, with each sentinel code counted separately
    rows = []
    for c in d.columns:
        s = d[c]
        r = {"variable": c, "n_unique": s.nunique()}
        for code in HMDA_SENTINELS:
            r[f"n_{code or 'blank'}"] = int((s == code).sum())
        r["pct_any_sentinel"] = round(100 * s.isin(HMDA_SENTINELS).mean(), 1)
        num = pd.to_numeric(s, errors="coerce")
        r["pct_numeric"] = round(100 * num.notna().mean(), 1)
        r["example_values"] = "; ".join(s[~s.isin(HMDA_SENTINELS)].drop_duplicates().head(4))
        rows.append(r)
    inv = pd.DataFrame(rows)

    out.append("### 1a. Missing / sentinel codes in the analysis variables\n")
    key = ["census_tract", "action_taken", "loan_amount", "income", "interest_rate",
           "rate_spread", "loan_to_value_ratio", "property_value",
           "debt_to_income_ratio", "applicant_age", "derived_race", "derived_sex",
           "discount_points", "lender_credits"]
    show = inv.set_index("variable").loc[key, ["n_NA", "n_Exempt", "n_1111",
                                              "n_8888", "n_9999", "n_blank",
                                              "pct_any_sentinel"]]
    out.append(md_table(show) + "\n")

    out.append("### 1b. Structural missingness: interest_rate = 'NA' by action_taken\n")
    out.append("Pricing fields only exist for loans that closed. This is by design, "
               "not data loss, and it limits the pricing question to originations.\n")
    t = (d.assign(ir_na=d["interest_rate"].eq("NA"))
           .groupby("action_taken")
           .agg(rows=("ir_na", "size"), pct_interest_rate_NA=("ir_na", "mean")))
    t["pct_interest_rate_NA"] = (100 * t["pct_interest_rate_NA"]).round(1)
    t.index = [f"{i} {HMDA_CATEGORICAL['action_taken'].get(i, '')}" for i in t.index]
    out.append(md_table(t) + "\n")

    out.append("### 1c. Numeric variables (after coercing sentinels to missing)\n")
    num = pd.DataFrame({c: numeric_summary(d[c]) for c in HMDA_NUMERIC}).T
    out.append(md_table(num.round(2)) + "\n")
    la = pd.to_numeric(d["loan_amount"])
    out.append(f"- loan_amount values ending in ...5,000: **{100*(la % 10000 == 5000).mean():.1f}%** "
               "-> the public file reports the midpoint of a $10k bin, not the exact amount.")
    inc = pd.to_numeric(d["income"], errors="coerce")
    out.append(f"- income is in **$ thousands**. Negative: {(inc < 0).sum():,}; zero: "
               f"{(inc == 0).sum():,}; above $10M (10,000): {(inc > 10000).sum():,}.")
    ir = pd.to_numeric(d["interest_rate"], errors="coerce")
    out.append(f"- interest_rate == 0: {(ir == 0).sum():,}; above 15%: {(ir > 15).sum():,}.")
    age0 = d["tract_median_age_of_housing_units"].eq("0")
    out.append(f"- tract_median_age_of_housing_units == 0: **{age0.sum():,} rows** across "
               f"{d.loc[age0, 'census_tract'].nunique():,} tracts "
               f"({(age0 & d['census_tract'].eq('NA')).sum():,} of them have no tract). "
               "Top counties: "
               + ", ".join(f"{k} ({v:,})" for k, v in
                           d.loc[age0, 'county_code'].value_counts().head(5).items())
               + ". A median housing age of 0 is implausible for these counties; "
               "0 looks like a code, not a value.\n")

    out.append("### 1d. Categorical variables\n")
    for c, labels in HMDA_CATEGORICAL.items():
        vc = d[c].value_counts()
        out.append(f"**{c}** ({len(vc)} levels)\n")
        top = vc.head(12).rename("rows").to_frame()
        top["pct"] = (100 * top["rows"] / len(d)).round(1)
        if labels:
            top.index = [f"{i} {labels.get(i, '')}" for i in top.index]
        out.append(md_table(top) + "\n")
    return inv


def profile_acs(v: pd.DataFrame, p: pd.DataFrame, out: list) -> pd.DataFrame:
    out.append("## 2. Complement: ACS 2019-2023 5-year, tract level\n")
    out.append(f"- B25077 rows (tracts): **{len(v):,}**, columns: {v.shape[1]}")
    out.append(f"- B17001 rows (tracts): **{len(p):,}**, columns: {p.shape[1]}")
    out.append(f"- Same tract list in both tables: **{set(v.GEO_ID) == set(p.GEO_ID)}**")
    out.append(f"- GEO_ID format example: `{v.GEO_ID.iloc[0]}` -> strip `1400000US` "
               "to get the 11-digit tract FIPS used by HMDA.\n")

    out.append("### 2a. B25077 median home value: coded (non-numeric) cells\n")
    rows = []
    for c in ["B25077_001E", "B25077_001M"]:
        n = pd.to_numeric(v[c], errors="coerce")
        for val, cnt in v.loc[n.isna(), c].value_counts().items():
            rows.append({"column": c, "value": val, "tracts": cnt})
    out.append(md_table(pd.DataFrame(rows), index=False) + "\n")
    out.append("Meaning (Census ACS notes): `-` = too few sample observations to compute "
               "a median; `2,000,000+` / `10,000-` = median falls in the open-ended "
               "top / bottom interval; MOE `**` = no estimate to attach a margin to; "
               "MOE `***` = estimate is in an open-ended interval, so no margin.\n")

    est = pd.to_numeric(v["B25077_001E"], errors="coerce")
    moe = pd.to_numeric(v["B25077_001M"], errors="coerce")
    cv = (moe / 1.645) / est * 100
    out.append("Numeric median home value (tracts with a numeric estimate):\n")
    out.append(md_table(pd.DataFrame({"median_home_value": numeric_summary(v["B25077_001E"]),
                                      "moe": numeric_summary(v["B25077_001M"]),
                                      "cv_pct": numeric_summary(cv)}).T.round(1)) + "\n")
    out.append(f"- Coefficient of variation (CV = MOE/1.645/estimate): >30% in "
               f"**{(cv > 30).sum():,}** tracts, >15% in {(cv > 15).sum():,}.\n")

    out.append("### 2b. B17001 poverty status\n")
    tot = pd.to_numeric(p["B17001_001E"], errors="coerce")
    pov = pd.to_numeric(p["B17001_002E"], errors="coerce")
    pov_moe = pd.to_numeric(p["B17001_002M"], errors="coerce")
    tot_moe = pd.to_numeric(p["B17001_001M"], errors="coerce")
    em_cols = p.filter(regex=r"_0\d\d[EM]$")
    all_numeric = em_cols.apply(lambda s: pd.to_numeric(s, errors="coerce").notna().all()).all()
    out.append(f"- All {em_cols.shape[1]} estimate and MOE columns fully numeric: {all_numeric}")
    out.append(f"- Poverty universe (B17001_001E) = 0: **{(tot == 0).sum():,} tracts** "
               "-> poverty rate is 0/0, undefined (parks, airports, institutional tracts).")
    rate = (pov / tot).where(tot > 0) * 100
    # Census approximation for the MOE of a proportion (ACS handbook formula)
    prop = rate / 100
    inner = pov_moe**2 - prop**2 * tot_moe**2
    inner = inner.where(inner > 0, pov_moe**2 + prop**2 * tot_moe**2)
    rate_moe = (inner**0.5 / tot).where(tot > 0) * 100
    out.append("Derived poverty rate (%) and its MOE (percentage points):\n")
    out.append(md_table(pd.DataFrame({"poverty_rate_pct": numeric_summary(rate),
                                      "poverty_rate_moe_pp": numeric_summary(rate_moe)}).T.round(2)) + "\n")
    out.append(f"- Tracts where the poverty-rate MOE is larger than the rate itself: "
               f"**{(rate_moe > rate).sum():,}** -> those rates can't be told apart "
               "from much lower or higher values.\n")

    inv = pd.DataFrame([
        {"table": "B25077", "variable": "B25077_001E", "type": "numeric (with codes)",
         "description": "Median value of owner-occupied housing units ($)"},
        {"table": "B25077", "variable": "B25077_001M", "type": "numeric (with codes)",
         "description": "90% margin of error of median value"},
        {"table": "B17001", "variable": "B17001_001E", "type": "count",
         "description": "Population for whom poverty status is determined"},
        {"table": "B17001", "variable": "B17001_002E", "type": "count",
         "description": "Population with income below poverty level"},
        {"table": "B17001", "variable": "B17001_003E..059E", "type": "count",
         "description": "Sex x age breakdowns (not used)"},
        {"table": "both", "variable": "*M columns", "type": "numeric",
         "description": "90% margins of error for each estimate"},
    ])
    return inv


def profile_join(d: pd.DataFrame, v: pd.DataFrame, out: list) -> None:
    out.append("## 3. Integration preview: HMDA census_tract -> ACS GEOID\n")
    acs_tracts = set(v["GEO_ID"].str.replace("1400000US", "", regex=False))
    ct = d["census_tract"]
    has = ct.ne("NA")
    matched = ct.isin(acs_tracts)
    out.append(f"- HMDA tract codes are 11 characters: "
               f"{ct[has].str.len().eq(11).all()}")
    out.append(f"- Rows with a tract that matches ACS: **{matched.sum():,} "
               f"({100*matched.mean():.2f}%)**")
    out.append(f"- Rows with census_tract = 'NA': {(~has).sum():,}")
    un = d[has & ~matched]
    out.append(f"- Rows with a tract code NOT in ACS: **{len(un):,}**, in "
               f"{un['census_tract'].nunique()} distinct tracts, counties "
               f"{un['census_tract'].str[:5].value_counts().to_dict()}")
    out.append("  (the county part of every unmatched code does exist in ACS, so these "
               "are tract-level code differences, not bad state/county codes)\n")
    out.append(md_table(un["census_tract"].value_counts().rename("hmda_rows").to_frame()) + "\n")
    per_tract = d.loc[matched, "census_tract"].value_counts()
    out.append(f"- Cardinality: many HMDA rows -> one ACS tract (many-to-one). "
               f"Applications per matched tract: median {per_tract.median():.0f}, "
               f"max {per_tract.max():,}.")
    out.append(f"- ACS tracts with zero HMDA applications: "
               f"{len(acs_tracts - set(ct)):,} of {len(acs_tracts):,}.\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(PROJECT / "data" / "raw"))
    args = ap.parse_args()
    raw = Path(args.raw)
    outdir = PROJECT / "pipeline" / "profile_output"
    outdir.mkdir(parents=True, exist_ok=True)

    hmda = load_hmda(raw)
    b25077 = load_acs(raw, B25077_FILE)
    b17001 = load_acs(raw, B17001_FILE)

    out = ["# A3 raw-data profile (generated by pipeline/01_profile.py)\n",
           "Nicholas Ranaudo. Raw files read unchanged; nothing is cleaned here.\n"]
    hmda_inv = profile_hmda(hmda, out)
    acs_inv = profile_acs(b25077, b17001, out)
    profile_join(hmda, b25077, out)

    (outdir / "profile_report.md").write_text("\n".join(out), encoding="utf-8")
    hmda_inv.to_csv(outdir / "hmda_variable_inventory.csv", index=False)
    acs_inv.to_csv(outdir / "acs_variable_inventory.csv", index=False)
    print(f"Wrote profile to {outdir}")


if __name__ == "__main__":
    main()
