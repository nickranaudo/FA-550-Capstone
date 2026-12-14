"""
02_pipeline.py  --  A3 cleaning + integration pipeline
Author: Nicholas Ranaudo (FA 550, A3)
AI note: first draft written with Claude (Anthropic); see amr_log.csv for what was checked.

A4 REVISIONS (see a3_validation.md and amr_log.csv):
  R1  in_core_sample now also requires loan_purpose == 1 (home purchase). The A3
      definition did not fix loan purpose, and denial rates differ ~4x by purpose
      (purchase 10% vs home improvement 41%) with a purpose mix that differs by
      neighbourhood. The A3 definition is kept as in_core_sample_a3 for comparison.
  R2  CSV is written with LF (Unix) line endings on every OS, so the SHA-256 in
      validation_report.md is the same on Windows, Mac and Linux.

Flow (each stage is one function, run in order by main()):

    load_hmda / load_acs        raw files read exactly as published (all text)
    clean_hmda                  decode HMDA missing-value codes, fix units, flag oddities
    clean_acs                   decode ACS coded cells, compute poverty rate + MOE,
                                handle top-coded home values (the main quality issue)
    integrate                   LEFT JOIN HMDA (many) -> ACS tract (one) on 11-digit tract
    transform                   analysis fields: outcome flags, core-sample flag, bands
    validate                    hard checks; the script stops if any check fails
    export                      data/clean/hmda_acs_ny_2024.csv + validation_report.md

Run:  python pipeline/02_pipeline.py            (reads data/raw, writes data/clean)
      python pipeline/02_pipeline.py --raw X --out Y
"""

import argparse
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parent.parent
HMDA_FILE = "state_NY_HMDA.csv"
B25077_FILE = "ACSDT5Y2023.B25077-Data.csv"
B17001_FILE = "ACSDT5Y2023.B17001-Data.csv"
OUT_FILE = "hmda_acs_ny_2024.csv"

# Missing-value codes used by the public HMDA file. All become NaN in numeric
# fields; "Exempt"/1111 are also recorded in a flag so that information survives.
HMDA_MISSING = ["NA", "Exempt", "1111", "8888", "9999", ""]

# Columns carried into the clean dataset (the other ~65 HMDA columns are
# multi-slot race/ethnicity/AUS/denial-reason detail not needed for A4).
HMDA_KEEP = [
    "lei", "county_code", "census_tract", "derived_msa-md",
    "action_taken", "loan_type", "loan_purpose", "lien_status", "occupancy_type",
    "business_or_commercial_purpose", "open-end_line_of_credit",
    "derived_loan_product_type", "derived_dwelling_category",
    "derived_race", "derived_ethnicity", "derived_sex", "applicant_age",
    "loan_amount", "income", "interest_rate", "rate_spread", "loan_to_value_ratio",
    "property_value", "debt_to_income_ratio", "loan_term", "denial_reason-1",
    "tract_minority_population_percent", "tract_to_msa_income_percentage",
    "ffiec_msa_md_median_family_income", "tract_median_age_of_housing_units",
]
HMDA_NUMERIC = ["loan_amount", "income", "interest_rate", "rate_spread",
                "loan_to_value_ratio", "property_value", "loan_term",
                "tract_minority_population_percent", "tract_to_msa_income_percentage",
                "ffiec_msa_md_median_family_income", "tract_median_age_of_housing_units"]

HOME_VALUE_TOP = 2_000_000      # ACS open-ended top interval "2,000,000+"
HOME_VALUE_BOTTOM = 10_000      # ACS open-ended bottom interval "10,000-"
CV_UNRELIABLE = 30.0            # CV above this = estimate flagged unreliable


# =========================================================== 1. LOAD =======
def load_hmda(raw: Path) -> pd.DataFrame:
    """Every cell as text, nothing auto-converted: keeps 'NA' vs 'Exempt' vs ''
    distinguishable and keeps census_tract as an 11-character string."""
    return pd.read_csv(raw / HMDA_FILE, dtype=str, keep_default_na=False)


def load_acs(raw: Path, fname: str) -> pd.DataFrame:
    """data.census.gov export: row 2 is a label row (skip it); a trailing comma
    adds an empty 'Unnamed' column (drop it)."""
    df = pd.read_csv(raw / fname, dtype=str, skiprows=[1], keep_default_na=False)
    return df.loc[:, ~df.columns.str.startswith("Unnamed")]


# ========================================================== 2. CLEAN =======
def clean_hmda(raw: pd.DataFrame) -> pd.DataFrame:
    d = raw[HMDA_KEEP].copy()

    # Partial-exemption lenders report "Exempt"/1111 in pricing fields. Record it
    # before decoding, so "not reported by law" is not confused with "not applicable".
    d["flag_exempt_lender"] = raw["interest_rate"].eq("Exempt")

    # Exact duplicates are KEPT (public HMDA has no application ID; two identical
    # rows can be two real applications) but flagged for A4 sensitivity checks.
    d["flag_exact_duplicate"] = raw.duplicated(keep=False)

    # Decode missing-value codes -> NaN, then convert to numbers.
    for c in HMDA_NUMERIC:
        d[c] = pd.to_numeric(d[c].replace(HMDA_MISSING, np.nan), errors="coerce")
    for c in ["census_tract", "applicant_age", "debt_to_income_ratio", "denial_reason-1"]:
        d[c] = d[c].replace(HMDA_MISSING, np.nan)
    d.loc[d["denial_reason-1"].eq("10"), "denial_reason-1"] = np.nan  # 10 = not applicable

    # Units: HMDA income is in $ thousands. Store dollars so it lines up with
    # loan_amount, property_value and ACS home value.
    d["income"] = d["income"] * 1000
    d = d.rename(columns={"income": "income_usd"})

    # Income <= 0 cannot be used as an income control. Set to NaN, keep a flag.
    d["flag_income_nonpositive"] = d["income_usd"].le(0)
    d.loc[d["flag_income_nonpositive"], "income_usd"] = np.nan

    # Implausible but not impossible values: flagged, not deleted.
    d["flag_rate_zero"] = d["interest_rate"].eq(0)          # mostly 0% 2nd-lien assistance loans
    d["flag_ltv_implausible"] = d["loan_to_value_ratio"].gt(250)
    d.loc[d["flag_ltv_implausible"], "loan_to_value_ratio"] = np.nan

    # tract_median_age_of_housing_units == 0 appears as a code (see profile):
    # converted to NaN with a flag rather than read as "brand-new housing".
    d["flag_housing_age_zero"] = d["tract_median_age_of_housing_units"].eq(0)
    d.loc[d["flag_housing_age_zero"], "tract_median_age_of_housing_units"] = np.nan
    return d


def clean_acs(b25077: pd.DataFrame, b17001: pd.DataFrame) -> pd.DataFrame:
    """One row per tract: median home value (+MOE, censoring, CV) and poverty
    rate (+MOE). Margins of error are kept, not dropped."""
    hv = b25077[["GEO_ID", "NAME", "B25077_001E", "B25077_001M"]].copy()
    est_raw = hv["B25077_001E"]

    # --- the main quality issue: open-ended (censored) medians -------------
    hv["home_value_censoring"] = np.select(
        [est_raw.eq("2,000,000+"), est_raw.eq("10,000-"), est_raw.eq("-")],
        ["top", "bottom", "no_estimate"], default="none")
    hv["median_home_value"] = pd.to_numeric(est_raw.str.replace(",", ""), errors="coerce")
    hv.loc[hv["home_value_censoring"].eq("top"), "median_home_value"] = HOME_VALUE_TOP
    hv.loc[hv["home_value_censoring"].eq("bottom"), "median_home_value"] = HOME_VALUE_BOTTOM
    # For a censored tract, 2,000,000 is a LOWER BOUND, not a value. It is safe
    # for ranking/banding (it is certainly in the top band) but not for means.
    hv["median_home_value_moe"] = pd.to_numeric(hv["B25077_001M"], errors="coerce")
    hv["median_home_value_cv"] = (hv["median_home_value_moe"] / 1.645
                                  / hv["median_home_value"] * 100)
    hv.loc[hv["home_value_censoring"].ne("none"), "median_home_value_cv"] = np.nan

    pv = b17001[["GEO_ID", "B17001_001E", "B17001_001M",
                 "B17001_002E", "B17001_002M"]].copy()
    for c in pv.columns[1:]:
        pv[c] = pd.to_numeric(pv[c])
    tot, totm = pv["B17001_001E"], pv["B17001_001M"]
    pov, povm = pv["B17001_002E"], pv["B17001_002M"]
    p = (pov / tot).where(tot > 0)                       # 0/0 tracts -> NaN
    # Census proportion MOE (ACS General Handbook, ch. 8); if the term under the
    # root is negative, the handbook says use the ratio formula (+) instead.
    inner = povm**2 - p**2 * totm**2
    inner = inner.where(inner >= 0, povm**2 + p**2 * totm**2)
    pv["poverty_rate"] = p * 100
    pv["poverty_rate_moe"] = np.sqrt(inner) / tot * 100
    pv.loc[tot.le(0), "poverty_rate_moe"] = np.nan
    pv = pv.rename(columns={"B17001_001E": "poverty_universe",
                            "B17001_001M": "poverty_universe_moe",
                            "B17001_002E": "pop_below_poverty",
                            "B17001_002M": "pop_below_poverty_moe"})

    acs = hv.merge(pv, on="GEO_ID", how="inner", validate="one_to_one")
    acs["tract"] = acs["GEO_ID"].str.replace("1400000US", "", regex=False)
    acs = acs.drop(columns=["GEO_ID", "B25077_001E", "B25077_001M"])
    acs = acs.rename(columns={"NAME": "acs_tract_name"})

    # Statewide tract-level bands. Quintiles are computed across TRACTS (not
    # applications) so a band means the same neighbourhood type everywhere.
    # Censored-top tracts sit in the top band either way.
    acs["home_value_quintile"] = pd.qcut(acs["median_home_value"], 5,
                                         labels=["Q1 lowest", "Q2", "Q3", "Q4", "Q5 highest"])
    # Adversarial-pass fix: '-' (no estimate) tracts are concentrated in
    # high-poverty Bronx/Brooklyn tracts with above-average denial rates, so they
    # get their own band instead of silently dropping out of home-value comparisons.
    acs["home_value_band"] = (acs["home_value_quintile"].astype(str)
                              .where(acs["home_value_censoring"].ne("no_estimate"),
                                     "No estimate"))
    acs["poverty_band"] = pd.cut(acs["poverty_rate"], [-0.01, 5, 10, 20, 30, 100],
                                 labels=["<5%", "5-10%", "10-20%", "20-30%", "30%+"])
    acs["flag_home_value_unreliable"] = acs["median_home_value_cv"].gt(CV_UNRELIABLE)
    acs["flag_poverty_moe_exceeds_rate"] = acs["poverty_rate_moe"].gt(acs["poverty_rate"])
    return acs


# ====================================================== 3. INTEGRATE ======
def integrate(h: pd.DataFrame, acs: pd.DataFrame) -> pd.DataFrame:
    """LEFT join: every HMDA application is kept whether or not ACS context
    exists; acs_match_status records why context is missing."""
    out = h.merge(acs, left_on="census_tract", right_on="tract", how="left",
                  validate="many_to_one", indicator=True)
    out["acs_match_status"] = np.select(
        [out["_merge"].eq("both"), out["census_tract"].isna()],
        ["matched", "no_tract_reported"], default="tract_not_in_acs")
    return out.drop(columns=["_merge", "tract"])


# ====================================================== 4. TRANSFORM ======
def transform(d: pd.DataFrame) -> pd.DataFrame:
    a = d["action_taken"]
    d["is_decided_application"] = a.isin(["1", "2", "3"])   # lender made a credit decision
    d["is_denied"] = a.eq("3")
    d["is_originated"] = a.eq("1")

    # Core comparison sample for A4: like-with-like owner-occupied home loans.
    # Investor/business loans are excluded here because lenders often don't rely
    # on income for them (59% have no usable income vs 2.7% owner-occupied).
    d["in_core_sample_a3"] = (
        d["is_decided_application"]
        & d["occupancy_type"].eq("1")
        & d["business_or_commercial_purpose"].eq("2")
        & d["lien_status"].eq("1")
        & d["derived_dwelling_category"].eq("Single Family (1-4 Units):Site-Built")
        & d["acs_match_status"].eq("matched")
        & d["income_usd"].notna()
    )
    # A4 revision R1: like-for-like on loan purpose too (1 = home purchase).
    d["in_core_sample"] = d["in_core_sample_a3"] & d["loan_purpose"].eq("1")
    d["income_band"] = pd.cut(d["income_usd"],
                              [0, 75_000, 125_000, 200_000, np.inf],
                              labels=["<$75k", "$75-125k", "$125-200k", "$200k+"])
    d["loan_to_income"] = d["loan_amount"] / d["income_usd"]
    return d


# ====================================================== 5. VALIDATE =======
def validate(raw_hmda: pd.DataFrame, acs: pd.DataFrame, d: pd.DataFrame) -> list:
    """Each check returns (name, passed, evidence). Any failure stops the run."""
    res = []

    def check(name, ok, evidence):
        res.append((name, bool(ok), evidence))

    # V1 Row conservation / join cardinality
    check("V1 Row count preserved through left join",
          len(d) == len(raw_hmda),
          f"raw HMDA rows {len(raw_hmda):,}; output rows {len(d):,}")

    # V2 Referential integrity of the key
    check("V2 ACS key unique and 11 digits",
          acs["tract"].is_unique and acs["tract"].str.fullmatch(r"\d{11}").all(),
          f"{len(acs):,} ACS tracts, {acs['tract'].nunique():,} unique")
    mrate = d["acs_match_status"].eq("matched").mean() * 100
    matched_missing_ctx = (d["acs_match_status"].eq("matched") & d["acs_tract_name"].isna()).sum()
    check("V2b Match rate >= 98% and every matched row carries ACS fields",
          mrate >= 98 and matched_missing_ctx == 0,
          f"match rate {mrate:.2f}%; matched rows missing ACS fields: {matched_missing_ctx}; "
          f"status counts {d['acs_match_status'].value_counts().to_dict()}")

    # V3 No missing-value codes survive in numeric columns; values in range
    num_cols = ["loan_amount", "income_usd", "interest_rate", "median_home_value",
                "poverty_rate", "poverty_rate_moe", "loan_to_value_ratio"]
    all_numeric = all(pd.api.types.is_numeric_dtype(d[c]) for c in num_cols)
    ranges = {
        "interest_rate": d["interest_rate"].between(0, 25) | d["interest_rate"].isna(),
        "poverty_rate": d["poverty_rate"].between(0, 100) | d["poverty_rate"].isna(),
        "median_home_value": d["median_home_value"].between(HOME_VALUE_BOTTOM, HOME_VALUE_TOP)
                             | d["median_home_value"].isna(),
        "income_usd": d["income_usd"].gt(0) | d["income_usd"].isna(),
    }
    bad = {k: int((~v).sum()) for k, v in ranges.items()}
    check("V3 Numeric columns are numeric and within valid ranges",
          all_numeric and sum(bad.values()) == 0,
          f"all numeric dtype: {all_numeric}; out-of-range counts: {bad}")

    # V4 Cross-field consistency
    has_rate = d["interest_rate"].notna()
    rate_on_nonclosed = (has_rate & d["action_taken"].isin(["3", "4", "5", "7"])).sum()
    cens_ok = (d["home_value_censoring"].eq("top")
               == d["median_home_value"].eq(HOME_VALUE_TOP)).all()
    denied_ok = (d["is_denied"] == d["action_taken"].eq("3")).all()
    check("V4 Cross-field consistency",
          cens_ok and denied_ok and rate_on_nonclosed / has_rate.sum() < 0.02,
          f"rows with an interest rate on a denied/withdrawn/closed file: {rate_on_nonclosed:,} "
          f"of {has_rate.sum():,} ({100*rate_on_nonclosed/has_rate.sum():.2f}%, tolerance 2%); "
          f"top-coded flag matches value: {cens_ok}; denied flag matches action_taken: {denied_ok}")

    # V5 Reconcile to the source's own published totals (HMDA Data Browser API,
    # aggregations?states=NY&years=2024, retrieved 2026-10-15)
    counts = d["action_taken"].value_counts()
    check("V5 Totals reconcile to HMDA Data Browser",
          counts.get("1", 0) == 208_818 and counts.get("3", 0) == 74_541,
          f"originated {counts.get('1', 0):,} (published 208,818); "
          f"denied {counts.get('3', 0):,} (published 74,541)")
    return res


# ======================================================== 6. EXPORT =======
def export(d: pd.DataFrame, results: list, outdir: Path, d_raw_len: int) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / OUT_FILE
    # A4 revision R2: fixed "\n" line endings so the hash does not depend on the OS.
    d.to_csv(path, index=False, float_format="%.6g", lineterminator="\n")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()

    lines = ["# Validation report (generated by pipeline/02_pipeline.py)\n",
             "Nicholas Ranaudo\n",
             f"- Output: `data/clean/{OUT_FILE}` — {len(d):,} rows x {d.shape[1]} columns",
             f"- SHA-256 of output: `{sha}`",
             f"- Core-sample rows (in_core_sample, home purchase): {int(d['in_core_sample'].sum()):,}",
             f"- A3 core-sample rows (in_core_sample_a3, all purposes): "
             f"{int(d['in_core_sample_a3'].sum()):,}\n",
             "| Check | Result | Evidence |", "|---|---|---|"]
    for name, ok, ev in results:
        lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {ev} |")
    lines += ["", "## Flags carried in the output", "",
              "| Flag | Rows |", "|---|---|"]
    for c in [c for c in d.columns if c.startswith("flag_")]:
        lines.append(f"| {c} | {int(d[c].fillna(False).sum()):,} |")
    (outdir / "validation_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(PROJECT / "data" / "raw"))
    ap.add_argument("--out", default=str(PROJECT / "data" / "clean"))
    args = ap.parse_args()
    raw, outdir = Path(args.raw), Path(args.out)

    raw_hmda = load_hmda(raw)
    acs = clean_acs(load_acs(raw, B25077_FILE), load_acs(raw, B17001_FILE))
    d = transform(integrate(clean_hmda(raw_hmda), acs))
    results = validate(raw_hmda, acs, d)
    export(d, results, outdir, len(raw_hmda))
    failed = [n for n, ok, _ in results if not ok]
    if failed:
        raise SystemExit(f"VALIDATION FAILED: {failed}")
    print("\nAll validation checks passed.")


if __name__ == "__main__":
    main()
