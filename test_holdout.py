"""test_holdout.py -- does the tool work on a lender's own file, run on its own?

For five large lenders, writes that lender's rows alone (every application, not just the core
sample, in the public LAR format) to results/holdout/<lei>.csv -- the file an analyst at that
lender would upload. Runs validate -> prepare -> gap on each file by itself and checks the
answer matches the same lender's result computed inside the full-state run (per_lender.csv).
Also checks that a broken file is rejected rather than estimated.
Usage: python scripts/test_holdout.py   (run per_lender.py first)
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import engine as E

tracts = pd.read_csv(ROOT / "data" / "tract_poverty.csv", dtype={"census_tract": str})
lar = E.read_lar(ROOT / "data" / "ny2024_lar.csv.gz")
ref = pd.read_csv(ROOT / "results" / "per_lender.csv")
# Held out: the 6th-10th largest lenders by core applications (the top five drive the statewide picture).
held = ref.drop_duplicates("lei").sort_values("core_apps", ascending=False).lei.iloc[5:10].tolist()
outdir = ROOT / "results" / "holdout"; outdir.mkdir(exist_ok=True)
lines, ok_all = [], True
for lei in held:
    path = outdir / f"{lei}.csv"
    lar[lar.lei == lei].to_csv(path, index=False)
    raw = E.read_lar(path)
    v = E.validate(raw, tracts)
    core = E.prepare(raw, tracts)
    for s in E.SCREENS:
        r = E.gap(core, "collateral", s, ["loan_type", "income_band"])
        x = ref[(ref.lei == lei) & (ref.screen == s) & (ref.outcome == "collateral")].iloc[0]
        same = np.isclose(r["gap"], x.gap, equal_nan=True) and np.isclose(r["ci"], x.ci, equal_nan=True)
        ok_all &= bool(same) and v["ok"]
        lines.append(f"{lei} rows {v['rows']:>6,} match {v['tract_match_rate']:.1%} core {len(core):>5,} | {s:8s} "
                     f"{E.verdict(r)[1]} | matches full run: {same}")
# A broken file must be rejected, not estimated.
broken = lar[lar.lei == held[0]].drop(columns=["denial_reason-1"])
v = E.validate(broken, tracts)
ok_all &= (not v["ok"]) and v["missing_columns"] == ["denial_reason-1"]
lines.append(f"Broken file (denial_reason-1 removed) rejected: {not v['ok']}, missing {v['missing_columns']}")
lines.append(f"ALL CHECKS PASS: {ok_all}")
(ROOT / "results" / "holdout_report.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
