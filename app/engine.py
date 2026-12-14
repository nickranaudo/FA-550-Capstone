"""engine.py -- shared calculations for the capstone screening tool.

Takes a file in the public HMDA LAR format (the FFIEC Data Browser download), applies the
A4 core-sample rules, attaches tract poverty from ACS, and estimates neighbourhood
denial gaps with tract-clustered 95% intervals. The app, scripts/per_lender.py and
scripts/test_holdout.py all call these functions, so every number comes from one code path.

Author: Nicholas Ranaudo (FA 550 capstone). AI note: first draft written with Claude.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

# Columns the tool needs from a HMDA LAR file.
REQUIRED = ["lei", "action_taken", "loan_purpose", "occupancy_type", "business_or_commercial_purpose",
            "lien_status", "derived_dwelling_category", "income", "census_tract", "loan_type",
            "denial_reason-1", "loan_to_value_ratio", "debt_to_income_ratio",
            "tract_minority_population_percent"]
CODES = {"action_taken": set("12345678"), "loan_purpose": {"1", "2", "4", "31", "32", "5"},
         "loan_type": set("1234"), "occupancy_type": set("123"), "lien_status": set("12")}
INCOME_BANDS = ["<$75k", "$75-125k", "$125-200k", "$200k+"]
SCREENS = {
    "poverty": {"label": "Tract poverty", "high": "over 20% of residents in poverty", "low": "10% or under"},
    "minority": {"label": "Tract minority share", "high": "50%+ minority", "low": "under 25% minority"},
}
OUTCOMES = {"denied": "All denials", "collateral": "Collateral denials"}
LADDER = [("No controls", []), ("+ same loan product", ["loan_type"]),
          ("+ same income band", ["loan_type", "income_band"]),
          ("+ LTV and DTI bands", ["loan_type", "income_band", "ltv_band", "dti_band"])]
MIN_GROUP = 30          # applications needed at each end of a screen
Z, Z_POWER = 1.96, 2.80  # 95% CI; 2.80 = 1.96 + 0.84 for 80% power
PRACTICAL = 2.0          # points: a gap below this is treated as not of practical size (statewide collateral gap is 2.3)


def read_lar(file) -> pd.DataFrame:
    """Read a LAR CSV with every column as text, as HMDA files are coded."""
    return pd.read_csv(file, dtype=str, low_memory=False)


def validate(raw: pd.DataFrame, tracts: pd.DataFrame) -> dict:
    """Checks a reader can see before any estimate is shown."""
    missing = [c for c in REQUIRED if c not in raw.columns]
    out = {"rows": len(raw), "missing_columns": missing, "bad_codes": {}, "ok": not missing}
    if missing:
        return out
    for col, allowed in CODES.items():
        bad = ~raw[col].isin(allowed) & raw[col].notna()
        if bad.any():
            out["bad_codes"][col] = int(bad.sum())
    tr = raw["census_tract"].astype(str).str.replace(r"\.0$", "", regex=True)
    has_tract = tr.str.fullmatch(r"\d{11}")
    out["lenders"] = int(raw["lei"].nunique())
    out["no_tract"] = int((~has_tract).sum())
    out["tract_match_rate"] = float(tr[has_tract].isin(tracts["census_tract"]).mean()) if has_tract.any() else 0.0
    out["ok"] = not missing and out["tract_match_rate"] > 0.5
    return out


def _dti_band(v):
    if pd.isna(v):
        return np.nan
    if v in ("<20%", "20%-<30%", "30%-<36%", "50%-60%", ">60%"):
        return v
    try:
        return "36-42%" if float(v) < 43 else "43-49%"
    except ValueError:
        return np.nan


def prepare(raw: pd.DataFrame, tracts: pd.DataFrame) -> pd.DataFrame:
    """Apply the A4 core-sample rules and build the fields the estimates need."""
    d = raw[REQUIRED].copy()
    d["census_tract"] = d["census_tract"].astype(str).str.replace(r"\.0$", "", regex=True)
    income = pd.to_numeric(d["income"], errors="coerce") * 1000
    core = (d["action_taken"].isin(["1", "2", "3"]) & d["occupancy_type"].eq("1")
            & d["business_or_commercial_purpose"].eq("2") & d["lien_status"].eq("1")
            & d["derived_dwelling_category"].eq("Single Family (1-4 Units):Site-Built")
            & d["loan_purpose"].eq("1") & income.gt(0))
    d = d[core].assign(income_usd=income[core])
    d = d.merge(tracts, on="census_tract", how="inner")          # matched to ACS, as in A4
    d["denied"] = d["action_taken"].eq("3").astype(float)
    d["collateral"] = (d["denial_reason-1"].eq("4") & d["action_taken"].eq("3")).astype(float)
    d["income_band"] = pd.cut(d["income_usd"], [0, 75_000, 125_000, 200_000, np.inf],
                              labels=INCOME_BANDS).astype(str)
    ltv = pd.to_numeric(d["loan_to_value_ratio"], errors="coerce").where(lambda s: s <= 250)
    d["ltv_band"] = pd.cut(ltv, [0, 60, 80, 90, 95, 100, np.inf]).astype(str).replace("nan", np.nan)
    d["dti_band"] = d["debt_to_income_ratio"].map(_dti_band)
    pov = d["poverty_rate"]
    d["poverty"] = np.where(pov > 20, 1.0, np.where(pov <= 10, 0.0, np.nan))   # A4 bands are right-closed
    mino = pd.to_numeric(d["tract_minority_population_percent"], errors="coerce")
    d["minority"] = np.where(mino >= 50, 1.0, np.where(mino < 25, 0.0, np.nan))
    return d.reset_index(drop=True)


def gap(df: pd.DataFrame, outcome: str, screen: str, controls: list[str]) -> dict:
    """High-minus-low gap in percentage points, comparing applications in the same
    control cell (fixed effects), with a 95% interval clustered by census tract."""
    t = df[[outcome, screen, "census_tract"] + controls].dropna()
    n_high, n_low = int(t[screen].eq(1).sum()), int(t[screen].eq(0).sum())
    res = {"gap": np.nan, "ci": np.nan, "se": np.nan, "n": len(t), "n_high": n_high, "n_low": n_low,
           "rate_high": t.loc[t[screen].eq(1), outcome].mean() * 100 if n_high else np.nan,
           "rate_low": t.loc[t[screen].eq(0), outcome].mean() * 100 if n_low else np.nan}
    if n_high < MIN_GROUP or n_low < MIN_GROUP:
        return res
    cell = t[controls].astype(str).agg("|".join, axis=1) if controls else pd.Series("all", index=t.index)
    y = t[outcome] - t[outcome].groupby(cell).transform("mean")
    x = t[screen] - t[screen].groupby(cell).transform("mean")
    sxx = (x * x).sum()
    if sxx == 0:
        return res
    b = (x * y).sum() / sxx
    score = (x * (y - b * x)).groupby(t["census_tract"]).sum()
    se = np.sqrt((score ** 2).sum()) / sxx
    res.update(gap=b * 100, se=se * 100, ci=Z * se * 100)
    return res


def ladder(df, outcome, screen):
    return pd.DataFrame([{"step": name, **gap(df, outcome, screen, c)} for name, c in LADDER])


def verdict(r: dict) -> tuple[str, str]:
    """Plain-language reading. 'Can't tell' is the honest answer for a small file."""
    if np.isnan(r["gap"]):
        return "too_small", (f"Too few applications to estimate: {r['n_high']} high and {r['n_low']} low "
                             f"(needs {MIN_GROUP} at each end).")
    lo, hi = r["gap"] - r["ci"], r["gap"] + r["ci"]
    mde = Z_POWER * r["se"]
    if lo > 0:
        return "gap", f"Gap detected: {r['gap']:.1f} points (95% CI {lo:.1f} to {hi:.1f})."
    if hi < 0:
        return "reverse", f"Reverse gap: {r['gap']:.1f} points (95% CI {lo:.1f} to {hi:.1f})."
    if hi < PRACTICAL:
        return "no_gap", (f"No gap of practical size: the interval ({lo:.1f} to {hi:.1f}) rules out a gap of "
                          f"{PRACTICAL:.0f} points or more.")
    return "cant_tell", (f"Can't tell. The interval ({lo:.1f} to {hi:.1f}) includes zero, and this file "
                         f"could reliably detect only gaps of about {mde:.1f} points or more.")


def min_detectable(r: dict) -> float:
    """Smallest gap this file would detect with 80% power at the 5% level."""
    return Z_POWER * r["se"] if not np.isnan(r["se"]) else np.nan
