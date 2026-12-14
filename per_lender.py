"""per_lender.py -- the capstone question, lender by lender.

Q: can a single lender's own HMDA file detect the collateral-denial gap A5 found statewide,
and does the minority-share screen detect it in more lenders than the poverty screen?
Falsification test (from the proposal): fewer than a quarter of qualifying lenders show a
collateral gap whose 95% CI clears zero under either screen, OR the poverty screen flags at
least as many lenders as the minority screen.

Qualifying lender: 500+ core applications, and 30+ at each end of the screen being tested.
Controls: same loan product and income band (lender is fixed within its own file).
Multiple comparisons: Benjamini-Hochberg at 5% FDR, within each screen, across all qualifying
lenders' collateral tests (chosen before this rerun; decisions.md entry 1). Uncorrected counts
are also reported and labeled.
Screen comparison: detection counts depend on group size, so the two screens are also compared
on the size of the gap itself, paired within each lender that qualifies under both.
Writes results/per_lender.csv and results/per_lender_summary.txt.
Usage: python scripts/per_lender.py
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import engine as E

tracts = pd.read_csv(ROOT / "data" / "tract_poverty.csv", dtype={"census_tract": str})
core = E.prepare(E.read_lar(ROOT / "data" / "ny2024_lar.csv.gz"), tracts)
counts = core.groupby("lei").size()
big = counts[counts >= 500].index
rows = []
for lei in big:
    f = core[core.lei == lei]
    for s in E.SCREENS:
        for o in E.OUTCOMES:
            r = E.gap(f, o, s, ["loan_type", "income_band"])
            rows.append({"lei": lei, "core_apps": int(counts[lei]), "screen": s, "outcome": o,
                         **{k: r[k] for k in ("gap", "ci", "se", "n_high", "n_low")},
                         "verdict": E.verdict(r)[0], "min_detectable": E.min_detectable(r)})
R = pd.DataFrame(rows)
R["p"] = 2 * stats.norm.sf(np.abs(R["gap"] / R["se"]))
R["bh_reject"] = False
for (sc, oc), g in R[R.gap.notna()].groupby(["screen", "outcome"]):
    p = g["p"].sort_values(); m = len(p)
    ok = p.values <= 0.05 * np.arange(1, m + 1) / m
    k = np.max(np.nonzero(ok)[0]) + 1 if ok.any() else 0
    R.loc[p.index[:k], "bh_reject"] = True
R["gap_detected_bh"] = R["bh_reject"] & (R["gap"] > 0)
R.to_csv(ROOT / "results" / "per_lender.csv", index=False)

lines = [f"Core applications: {len(core):,}; lenders: {core.lei.nunique()}; with 500+ core applications: {len(big)}",
         "Collateral denials, within loan product and income band. BH = Benjamini-Hochberg, 5% FDR, within screen.", ""]
q = R[(R.outcome == "collateral") & R.gap.notna()]
for s_ in E.SCREENS:
    c = q[q.screen == s_]
    lines.append(f"{s_:9s} qualifying {len(c)} | detected uncorrected {int((c.verdict == 'gap').sum())} | "
                 f"detected after BH {int(c.gap_detected_bh.sum())} | no gap of practical size {int((c.verdict == 'no_gap').sum())} | "
                 f"can't tell {int((c.verdict == 'cant_tell').sum())} | median min. detectable {c.min_detectable.median():.1f} pts")
n_q = q.lei.nunique()
unc = set(q.lei[q.verdict == "gap"]); bh = set(q.lei[q.gap_detected_bh])
pc, mc = q[q.screen == "poverty"], q[q.screen == "minority"]
lines += ["", f"Lenders qualifying under either screen: {n_q}",
          f"Detected under either screen, uncorrected: {len(unc)} ({len(unc)/n_q:.0%})",
          f"Detected under either screen, after BH: {len(bh)} ({len(bh)/n_q:.0%})",
          f"FALSIFICATION 1 (fewer than 25% after BH): {'FALSIFIED' if len(bh)/n_q < .25 else 'not falsified'}",
          f"FALSIFICATION 2 (poverty flags >= minority, after BH: {int(pc.gap_detected_bh.sum())} vs {int(mc.gap_detected_bh.sum())}): "
          f"{'FALSIFIED' if pc.gap_detected_bh.sum() >= mc.gap_detected_bh.sum() else 'not falsified'}"]
w = pc.set_index("lei")[["gap", "se"]].join(mc.set_index("lei")[["gap", "se"]], lsuffix="_pov", rsuffix="_min", how="inner")
dlt = w.gap_min - w.gap_pov
bt = stats.binomtest(int((dlt > 0).sum()), len(dlt))
lines += ["", f"Paired gap size, {len(w)} lenders qualifying under both screens (ignores group size):",
          f"  median gap: poverty {w.gap_pov.median():.2f} pts, minority {w.gap_min.median():.2f} pts",
          f"  minority gap larger in {int((dlt > 0).sum())} of {len(w)} lenders (sign test p = {bt.pvalue:.3f})",
          f"  mean difference (minority - poverty) {dlt.mean():.2f} pts, Wilcoxon p = {stats.wilcoxon(dlt).pvalue:.3f}",
          f"  median SE: poverty {w.se_pov.median():.2f}, minority {w.se_min.median():.2f} (minority groups are larger)"]
# Downsampling check (decisions.md entry 2, Modify): shrink each lender's minority-screen groups to
# that lender's poverty-screen group sizes, re-estimate, and recount detections. 50 draws, fixed seed.
rng = np.random.default_rng(550)
K = ["loan_type", "income_band"]
DRAWS = 50
both = list(w.index)
counts_unc, counts_bh, skipped = [], [], 0
sizes = {}
for lei in both:
    f = core[core.lei == lei]
    pv = f[["collateral", "poverty", "census_tract"] + K].dropna()
    mn = f[["collateral", "minority", "census_tract"] + K].dropna()
    nh, nl = int(pv.poverty.eq(1).sum()), int(pv.poverty.eq(0).sum())
    hi, lo = mn[mn.minority.eq(1)], mn[mn.minority.eq(0)]
    sizes[lei] = (nh, nl, len(hi), len(lo))
for d in range(DRAWS):
    res = []
    for lei in both:
        nh, nl, mh, ml = sizes[lei]
        f = core[core.lei == lei]
        mn = f[["collateral", "minority", "census_tract"] + K].dropna()
        hi, lo = mn[mn.minority.eq(1)], mn[mn.minority.eq(0)]
        sub = pd.concat([hi.sample(min(nh, mh), random_state=int(rng.integers(1e9))),
                         lo.sample(min(nl, ml), random_state=int(rng.integers(1e9)))])
        r = E.gap(sub, "collateral", "minority", K)
        if not np.isnan(r["gap"]):
            res.append((r["gap"], 2 * stats.norm.sf(abs(r["gap"] / r["se"])) if r["se"] > 0 else 1.0))
    g = np.array(res)
    counts_unc.append(int(((g[:, 1] < 0.05) & (g[:, 0] > 0)).sum()))
    p_ = np.sort(g[:, 1]); m = len(p_); ok = p_ <= 0.05 * np.arange(1, m + 1) / m
    thr = p_[np.max(np.nonzero(ok)[0])] if ok.any() else -1
    counts_bh.append(int(((g[:, 1] <= thr) & (g[:, 0] > 0)).sum()))
n_smaller = sum(1 for v in sizes.values() if v[2] < v[0] or v[3] < v[1])
pb = int(pc[pc.lei.isin(both)].gap_detected_bh.sum()); pu = int((pc[pc.lei.isin(both)].verdict == "gap").sum())
lines += ["", f"Downsampling check, same {len(both)} lenders, minority groups cut to each lender's poverty group sizes ({DRAWS} draws):",
          f"  minority detections, uncorrected: mean {np.mean(counts_unc):.1f} (range {min(counts_unc)}-{max(counts_unc)}) vs poverty {pu}",
          f"  minority detections, after BH: mean {np.mean(counts_bh):.1f} (range {min(counts_bh)}-{max(counts_bh)}) vs poverty {pb}",
          f"  (in {n_smaller} lenders one minority group was already smaller than the matching poverty group and was kept whole, so the minority screen never gets more data than poverty)"]
(ROOT / "results" / "per_lender_summary.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
