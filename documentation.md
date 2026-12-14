---
title: "Denial-Gap Screening Tool: Documentation"
subtitle: "FA 550 Capstone, Interactive Tool track"
author: "Nicholas Ranaudo"
date: "13 December 2026"
---

## 1. The question

**Can a single lender's own HMDA file detect the neighbourhood collateral-denial gap found statewide in A5, and does screening on tract minority share detect it in more lenders than screening on tract poverty?**

A5 found that, across New York's 2024 home-purchase applications, a denial gap between high- and low-poverty tracts survives lender, loan product and income, and about half of it is collateral denials. That pooled result doesn't tell an individual lender whether its own file is big enough to show anything. This tool answers that for one lender at a time.

**What would show it was wrong**, fixed at the proposal: the claim fails if fewer than a quarter of qualifying lenders show a collateral gap whose interval clears zero under either screen, or if the poverty screen flags at least as many lenders as the minority screen.

**How the question moved.** Three changes since the November proposal, each forced by something specific:

- **A multiple-comparison correction.** The check-in feedback noted that the count of lenders with a gap was uncorrected. Counts are now after Benjamini–Hochberg at a 5% false discovery rate, chosen before the rerun (`decisions.md`, entry 1).
- **A second half to the screen comparison.** The minority screen compares larger groups, so it could flag more lenders through precision alone. The question now also asks whether its gaps are *larger*, tested within each lender, and how many lenders it flags at the poverty screen's group sizes.
- **The denominator is 49, not 46.** Slightly different lenders qualify under each screen, and 49 qualify under at least one.

## 2. The data

| Source | Size and coverage | Fields used |
|---|---|---|
| HMDA Loan/Application Register, New York, 2024 public file (FFIEC Data Browser) | 383,614 applications × 99 columns; 757 lenders | 14 columns: see `data_dictionary.md` |
| American Community Survey 2019–2023 5-year, table B17001 (poverty status), U.S. Census Bureau | 5,396 NY census tracts (2020 boundaries) | People below poverty, poverty universe, margins of error |

**Join key:** the 11-digit census tract FIPS code (`census_tract` in HMDA to the ACS GEOID). In the A3 pipeline, 98.70% of all HMDA rows matched; the rest had no tract (3,285) or a tract absent from ACS (1,691). In the app, 99.5% of rows with a tract match. Tract minority share comes from HMDA itself and needs no join.

**How it was collected.** Lenders report every application to regulators under Regulation C. The public file is modified for privacy: loan amounts are rounded to the nearest $10,000, debt-to-income is binned at the low and high ends, and credit scores, applicant age detail and exact dates are removed. Denial reasons are the lender's own stated reasons, up to four per file, and lenders code them differently. The ACS figures are survey estimates with margins of error; 272 tracts have a poverty margin of error larger than the rate itself.

**Redistribution.** Both sources are public. The app ships a 5 MB extract of the HMDA file (`data/ny2024_lar.csv.gz`) and a tract poverty table (`data/tract_poverty.csv`). Retrieval steps for the full raw files are in `README.md`.

## 3. What I did to it

The pipeline runs in three stages. Each stage can be rerun from the previous one.

**Stage 1: A3/A4 pipeline** (`pipeline/02_pipeline.py`, from A3, revised in A4). It reads the raw HMDA and ACS files as text and decodes HMDA's missing-value codes (`NA`, `Exempt`, 1111, 8888, 9999) to missing. It computes the tract poverty rate as people below poverty divided by the poverty universe, keeps margins of error and flags noisy tracts, then left-joins ACS onto HMDA by tract. Five validation checks pass, including reconciliation to the Data Browser's published totals (208,818 originated, 74,541 denied). The output has SHA-256 `ed950f12…`.

**Stage 2: Extract** (`scripts/build_extract.py`). It writes one row per tract with its poverty rate, from the Stage 1 output, and cuts the raw LAR to the 14 needed columns. The app then joins the two itself, so an uploaded file goes through exactly the same steps as the public one.

**Stage 3: Engine** (`app/engine.py`), used by the app and both scripts.

- **Core sample:** decided applications (originated, approved but not accepted, denied); owner-occupied; not for business purposes; first lien; 1–4 unit site-built; home purchase; income above zero; tract matched to ACS. This is the A4 definition. It gives 103,876 applications, against A4's 103,883; the 7-row difference is tracts with no ACS poverty estimate.
- **Screens:** high-poverty tracts have over 20% of residents in poverty, compared with 10% or under (A4's right-closed bands). High-minority tracts are 50% minority or more, compared with under 25%. Tracts in between are left out of each comparison.
- **Outcomes:** denied, and collateral denial (denied, with collateral as the first-listed reason).
- **Controls:** loan product (conventional, FHA, VA, USDA), applicant income band (<$75k, $75–125k, $125–200k, $200k+), and in the last ladder row, loan-to-value and debt-to-income bands.
- **Estimator:** the gap is the difference in outcome rates between high and low tracts, comparing applications in the same control cell. This is a linear regression with a fixed effect for each cell. Its 95% interval is clustered by census tract, because applications in one tract share a neighbourhood. No estimate is shown with fewer than 30 applications at either end.
- **Verdicts:** *gap detected* if the interval is entirely above zero. *No gap of practical size* if it includes zero and its upper end is below 2 points. *Can't tell* otherwise. The smallest detectable gap is 2.8 standard errors (80% power at the 5% level).

**Per-lender run** (`scripts/per_lender.py`). It runs the engine for every lender with 500 or more core applications, applies Benjamini–Hochberg within each screen, and compares the two screens' gap sizes within the lenders that qualify under both. It then cuts each lender's minority-screen groups at random to its poverty-screen group sizes and recounts detections, over 50 draws with a fixed seed.

**Held-out test** (`scripts/test_holdout.py`). It writes five lenders' rows to separate files in the upload format, runs each through the engine alone and confirms the answer matches the full-state run. It also checks that a file with a missing column is rejected.

## 4. Design decisions

One for every view, with the alternative I considered.

- **Tab 1, four headline numbers instead of a table.** Before trusting any estimate, the analyst needs to know if the file loaded, how much of it matched Census tracts and how much survived the sample rules. Four large numbers answer those at a glance; a table of the same counts would bury the match rate, which is the one most likely to be wrong.
- **Tab 1, blocking on errors instead of warning.** A missing required column stops the app with the column named, rather than estimating on what's left, because a silently wrong gap is worse than no gap.
- **Tab 2, a dot-and-interval ladder instead of bars.** Each row adds one control, so the reader sees how the gap moves as explanations are removed. Dots on a common scale with interval bars show both the estimate and its uncertainty; bars would invite comparing lengths from zero and hide the intervals.
- **Tab 2, both screens on one chart instead of two panels.** The question is a comparison between the screens, so they share an axis. Offsetting the rows slightly keeps them from overlapping.
- **Tab 2, a verdict sentence instead of a p-value.** The reader is a compliance analyst, not a statistician. "Can't tell: this file could only detect gaps of about 4 points" is a decision they can act on; "p = 0.14" isn't.
- **Tab 3, a table instead of a chart.** This tab exists to report exact figures for every test on the page, including the smallest detectable gap. A table holds four rows of exact values better than a chart, and the count of tests is stated under it.
- **"No gap of practical size" as a separate verdict.** Without it, a large file with a tight interval around zero and a small file with a wide interval both read "can't tell." The held-out test showed this: one lender's interval was -0.9 to 0.8 points, which rules a gap out.
- **Colour.** Blue for poverty and orange for minority share, the same in every view. The two passed a colour-blindness check, and neither is red or green, so neither reads as good or bad.
- **Static charts (matplotlib) instead of interactive (Plotly).** Hovering adds nothing when every value the reader needs is printed in Tab 3, and static charts look the same in the app, the screenshots and this document.

## 5. What I found

1. **A single large lender's file can often detect the collateral gap.** After correction, 18 of the 49 lenders with 500 or more core applications (37%) show a collateral-denial gap under at least one screen. Uncorrected, it was 22 (45%).
2. **For most lenders, the honest answer is "can't tell."** The median lender can detect only a collateral gap of about 4.4 points (poverty screen) or 3.4 points (minority screen). The statewide gap is about 2.3 points, so a typical lender's file is too small to see a gap of the size that exists across the state. Under the poverty screen, 24 of 46 lenders get "can't tell" and 10 can rule out a gap of practical size.
3. **The minority screen flags more lenders, but not because its gaps are bigger.** After correction, minority share flags 17 lenders and poverty 3. Comparing the two within the 43 lenders that qualify under both, the minority gap is larger in only 26 (sign test p = 0.22; median 1.84 vs. 1.50 points). Most of its advantage is precision: high-minority tracts hold more applications, so its intervals are narrower (median standard error 1.20 vs. 1.51 points). Cutting each lender's minority groups down to its poverty group sizes confirms this: uncorrected, the two screens then flag the same number of lenders (10.4 on average vs. 11). After correction the minority screen still flags somewhat more (6.8 on average, range 4–11 across 50 draws, vs. 3), so precision is most of the story but not all of it. For finding lenders to review, screen on minority share; don't read that as minority share driving the gap more than poverty does.
4. **The tool reproduces the statewide result.** Pooling all lenders, the engine gives A5's figures exactly: a 7.24-point raw denial gap, 4.53 points within lender, product and income band, and 2.32 points for collateral.

## 6. Limitations

1. **A gap is not evidence of discrimination, and the tool could mislead a reader into thinking it is.** Public HMDA has no credit scores, appraisals or property type, so a gap that survives product and income could still reflect legitimate underwriting. Co-op and condo eligibility in New York City is one plausible example. *What I did:* the verdicts say "gap detected," never "disparity" or "discrimination." A caption under every Tab 2 result says a gap is not evidence of discrimination, and the README opens with the same point.
2. **"Can't tell" could be misread as "no gap."** Most lenders' files are too small to detect a 2-point gap, and a reader who wants a clean answer will take a non-significant result as reassurance. *What I did:* "can't tell" is a separate verdict from "no gap of practical size." Every result prints the smallest gap the file could detect, and Tab 3 compares it with the statewide gap.
3. **The correction applies across lenders, not within the app.** The per-lender script corrects across all 49 lenders, but a single lender's page runs 4 tests uncorrected, and an analyst who tries several lenders or outcomes multiplies them. The 2-point practical-size threshold is also my choice, not a regulatory standard. *What I did:* Tab 3 states how many tests the page runs and that about 1 in 20 shows a gap by chance. The documented counts are the corrected ones.

Also out of scope: New York 2024 only, since earlier years use 2010 tract boundaries; home purchase only; first-listed denial reason only (A5 showed all four reasons give 2.6 points instead of 2.3).

## 7. Falsifiability

**Running `scripts/per_lender.py` unchanged on New York's 2025 HMDA file, when it is released, would overturn the central claim if fewer than 25% of qualifying lenders show a collateral-denial gap after the Benjamini–Hochberg correction under either screen.**

The screen finding has its own test: a paired comparison in the same rerun showing minority-share gaps significantly larger than poverty gaps (sign test p < 0.05) would overturn the claim that most of the minority screen's advantage is precision rather than gap size.
