# decisions.md — Capstone AMR log (Nicholas Ranaudo)

Logging under the Week 11 AMR rule was **not set up during the build**. The tool was built on 4 December with Claude, and no entries were written then. This log starts on 13 December and records only decisions made from that point, each written by Claude at the time it was made. Nothing before 13 December has been reconstructed into it.

The course's AMR rule (`amr-rule.md`) was given to Claude at 2026-12-13 21:44 EST and is copied into `CLAUDE.md` in this folder. Entries 1–3 were written before that, with verdict and reason left PENDING. They were completed under the rule at 2026-12-13 21:46 EST, when Nicholas chose each verdict and reason. Every entry from then on is written under the rule as the decision is made.

Format per entry: date and time, what Claude suggested, Nicholas's verdict, and his reason. A reason marked *(chosen from Claude's suggestions)* is one Nicholas picked from options Claude offered.

---

### 1. Multiple-comparison correction, chosen before the rerun
- **When:** 2026-12-13 21:28 EST
- **Suggested by:** Claude, after the check-in feedback (Brian Moriarty, 8 Dec) that the 22-of-49 count was uncorrected.
- **Suggestion:** Benjamini–Hochberg at a 5% false discovery rate, applied separately within each screen (poverty, minority) across all qualifying lenders' collateral-gap tests. Chosen over Holm/Bonferroni because the tool is a screen: the cost of the error that matters is sending a reviewer to a lender with no gap, and an FDR bounds the share of flagged lenders that are false. Holm controls the chance of even one false flag, which is stricter than a file-review decision needs. Fixed before any corrected count was computed; uncorrected counts are still reported, labeled as uncorrected.
- **Verdict:** Accept (given 2026-12-13 21:46 EST)
- **Reason:** It's a screening tool, so I care about the share of flagged lenders that are false, not about avoiding even one false flag. *(chosen from Claude's suggestions)*

### 2. Separating gap size from sample size
- **When:** 2026-12-13 21:29 EST
- **Suggested by:** Claude, to settle the check-in's least-confident item.
- **Suggestion:** compare the two screens on the size of each lender's gap, paired within the 43 lenders that qualify under both, with a sign test and a Wilcoxon test. Detection counts depend on group size and the minority groups are larger, so counts alone can't say which screen finds bigger gaps. Considered instead: downsampling the minority groups to the poverty group sizes and recounting detections; not chosen because the result would depend on the random draw and adds nothing the paired comparison doesn't show.
- **Result:** after BH, minority flags 17 lenders and poverty 3, but the minority gap is larger in only 26 of 43 lenders (sign test p = 0.222; median 1.84 vs 1.50 points). The minority screen's advantage is mostly precision.
- **Verdict:** Modify (given 2026-12-13 21:46 EST)
- **Reason:** Keep the paired test but also run the downsampling check as a second view. *(chosen from Claude's suggestions)*
- **Result of the modification** (run 2026-12-13 21:50 EST, 50 draws, seed 550): with each lender's minority groups cut to its poverty group sizes, the minority screen flags 10.4 lenders on average uncorrected (poverty 11) and 6.8 after BH (range 4–11; poverty 3).

### 3. How to state the central finding
- **When:** 2026-12-13 21:29 EST
- **Suggested by:** Claude.
- **Suggestion:** state the screen result as "minority share flags more lenders because it compares larger groups, not because its gaps are bigger," and recommend it as the screen for finding lenders to review, not as evidence that minority share drives the gap. Rejected alternative: "minority share is the better measure," which the paired test doesn't support.
- **Verdict:** Accept (given 2026-12-13 21:46 EST)
- **Reason:** The paired test didn't find bigger minority gaps (p = 0.22), so claiming it's the better measure would overclaim. *(chosen from Claude's suggestions)*

### 4. Wording of the screen finding after the downsampling check
- **When:** 2026-12-13 21:50 EST
- **Suggested by:** Claude, after the entry 2 result.
- **Suggestion:** change the documentation from "the minority screen's advantage is precision" to "most of the advantage is precision," and report the downsampling numbers: equal detections at matched sizes uncorrected (10.4 vs 11), and 6.8 vs 3 after BH.
- **Verdict:** Accept
- **Reason:** The downsampling showed precision explains most but not all of the gap after correction, so the claim should say 'most.' *(chosen from Claude's suggestions)*

### 5. How to fix the flattened GitHub upload
- **When:** 2026-12-13 22:33 EST
- **Suggested by:** Claude, after the browser upload to the public FA-550-Capstone repo lost the folder structure, which would stop the app finding its data.
- **Suggestion:** Claude installs Git on Nicholas's PC and pushes one commit restoring the folders. Alternative offered: Nicholas re-uploads the folders to a new repo in the browser.
- **Verdict:** Accept
- **Reason** (given 2026-12-13 22:40 EST): I wanted you to fix it because I was unsure if I had it in the right formatting or not and I'm not the most familiar with github, as the interface confuses me a bit.

### 6. Add scipy to requirements.txt
- **When:** 2026-12-13 22:41 EST
- **Suggested by:** Claude, after checking every script's imports.
- **Suggestion:** add `scipy` to `requirements.txt`, because `scripts/per_lender.py` imports it for the p-values and paired tests and the README's rebuild steps would fail without it. The app itself doesn't use it.
- **Verdict:** Accept
- **Reason** (given 2026-12-13 22:45 EST): I want to add the scipy so it is re-runable for anyone following the readme for their analysis. *(Nicholas's own words, after Claude offered examples)*

### 7. Reviewer's name in the public log
- **When:** 2026-12-13 22:41 EST
- **Suggested by:** Claude, before the final push to the public repo.
- **Suggestion:** optionally replace Brian Moriarty's name in entry 1 with "check-in feedback." Claude noted that the name would stay in the repo's history either way.
- **Verdict:** Reject (keep the name)
- **Reason** (given 2026-12-13 22:45 EST): I want to give my professor proper credit for his feedback. *(Nicholas's own words, after Claude offered examples)*
