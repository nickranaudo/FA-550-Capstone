"""app.py -- Capstone: neighbourhood denial-gap screening tool for one lender's HMDA file.

Track: Interactive Tool. Purpose: let a fair-lending analyst load their own lender's HMDA
file and see (1) whether it loads and matches Census tracts, (2) whether it shows a denial
gap between high- and low-poverty / high- and low-minority tracts that survives loan
product, income and loan burden, and (3) whether the file is big enough to tell.

Run:  streamlit run app/app.py      (from the project folder)
Author: Nicholas Ranaudo (FA 550 capstone). AI note: first draft written with Claude.
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st
import engine as E

ROOT = Path(__file__).resolve().parent.parent
BLUE, ORANGE, GREY, INK = "#2a5fa8", "#c8553d", "#9a9a9a", "#222222"
COLOR = {"poverty": BLUE, "minority": ORANGE}
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.spines.left": False, "axes.grid": True, "axes.grid.axis": "x",
                     "grid.color": "#e4e4e4", "axes.axisbelow": True})

st.set_page_config(page_title="Denial-gap screen", layout="wide")


@st.cache_data
def load_tracts():
    return pd.read_csv(ROOT / "data" / "tract_poverty.csv", dtype={"census_tract": str})


@st.cache_data
def load_public():
    return E.read_lar(ROOT / "data" / "ny2024_lar.csv.gz")


@st.cache_data
def prepared(raw):
    return E.prepare(raw, load_tracts())


tracts = load_tracts()
st.title("Does my lender's file show a neighbourhood denial gap?")
st.caption("New York home-purchase applications, HMDA 2024 format. Compares applications in "
           "high- and low-poverty tracts, and high- and low-minority tracts, within the same lender.")

# ---------------------------------------------------------------- source
with st.sidebar:
    st.header("Data")
    source = st.radio("Source", ["New York 2024 public file", "Upload my own HMDA file"])
    if source == "Upload my own HMDA file":
        up = st.file_uploader("HMDA LAR in the public CSV format", type=["csv"])
        if up is None:
            st.info("Upload a CSV with the columns listed on the Load tab, or switch to the public file.")
            st.stop()
        raw = E.read_lar(up)
    else:
        raw = load_public()

check = E.validate(raw, tracts)
core_all = prepared(raw) if check["ok"] else None

with st.sidebar:
    lender = None
    if core_all is not None and len(core_all):
        sizes = core_all.groupby("lei").size().sort_values(ascending=False)
        if len(sizes) > 1:
            lender = st.selectbox("Lender (LEI, core applications)", sizes.index,
                                  format_func=lambda l: f"{l} ({sizes[l]:,})")
        else:
            lender = sizes.index[0]
    outcome = st.radio("Outcome", list(E.OUTCOMES), format_func=E.OUTCOMES.get, index=1)

tab1, tab2, tab3 = st.tabs(["1. Load and check", "2. Is there a gap?", "3. Can my file tell?"])

# ---------------------------------------------------------------- 1. load
with tab1:
    st.subheader("Does the file load?")
    if check["missing_columns"]:
        st.error("Missing required columns: " + ", ".join(check["missing_columns"]))
        st.write("Required columns:", ", ".join(E.REQUIRED))
        st.stop()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Rows in file", f"{check['rows']:,}")
    c2.metric("Lenders in file", f"{check['lenders']:,}")
    c3.metric("Tracts matched to Census", f"{check['tract_match_rate']:.1%}")
    c4.metric("Core applications", f"{len(core_all):,}")
    if check["bad_codes"]:
        st.warning("Unexpected codes (rows): " + ", ".join(f"{k}: {v:,}" for k, v in check["bad_codes"].items()))
    if not check["ok"]:
        st.error("Fewer than half the tracts match Census data, so estimates are not shown. "
                 "This tool covers New York tracts only.")
        st.stop()
    st.markdown(
        f"- **{check['no_tract']:,}** rows have no usable census tract and are dropped.\n"
        "- **Core sample** (same rules as A4): decided applications (originated, approved not accepted, "
        "denied), owner-occupied, first lien, 1–4 unit site-built, home purchase, positive income, "
        "tract matched to ACS 2019–2023.")
    with st.expander("Required columns"):
        st.write(", ".join(E.REQUIRED))

if lender is None:
    st.warning("No applications in this file meet the core-sample rules, so there is nothing to estimate.")
    st.stop()
core = core_all[core_all.lei == lender]

# ---------------------------------------------------------------- 2. gap
with tab2:
    st.subheader(f"{E.OUTCOMES[outcome]}: high- minus low-tract gap, adding one control at a time")
    lad = {s: E.ladder(core, outcome, s) for s in E.SCREENS}
    fig, ax = plt.subplots(figsize=(8, 3.2))
    steps = [n for n, _ in E.LADDER]
    for k, s in enumerate(E.SCREENS):
        L = lad[s]
        y = np.arange(len(steps)) + (k - 0.5) * 0.28
        ax.errorbar(L["gap"], y, xerr=L["ci"], fmt="o", ms=7, color=COLOR[s], elinewidth=2,
                    mec="white", label=E.SCREENS[s]["label"])
    ax.axvline(0, color=INK, lw=1)
    ax.set_yticks(range(len(steps)), steps); ax.set_ylim(len(steps) - 0.5, -0.5)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("Gap in percentage points (bars are 95% intervals, clustered by tract)")
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, fontsize=9)
    st.pyplot(fig); plt.close(fig)
    cols = st.columns(2)
    for col, s in zip(cols, E.SCREENS):
        r = lad[s].iloc[2].to_dict()
        kind, text = E.verdict(r)
        with col:
            st.markdown(f"**{E.SCREENS[s]['label']}** ({E.SCREENS[s]['high']} vs {E.SCREENS[s]['low']})")
            (st.success if kind == "gap" else st.info)(text)
            if not np.isnan(r["rate_high"]):
                st.caption(f"Raw rates: {r['rate_high']:.1f}% in high tracts (n={r['n_high']:,}) vs "
                           f"{r['rate_low']:.1f}% in low tracts (n={r['n_low']:,}).")
    st.caption("The verdict uses the third row: same loan product and income band. The last row drops "
               "applications missing LTV or DTI. A gap is not evidence of discrimination: public HMDA has "
               "no credit scores or appraisals.")

# ---------------------------------------------------------------- 3. power
with tab3:
    st.subheader("Is this file big enough to answer the question?")
    rows = []
    for s in E.SCREENS:
        for o in E.OUTCOMES:
            r = E.gap(core, o, s, ["loan_type", "income_band"])
            rows.append({"Screen": E.SCREENS[s]["label"], "Outcome": E.OUTCOMES[o],
                         "Gap (pts)": r["gap"], "95% CI ±": r["ci"],
                         "Smallest detectable gap (pts)": E.min_detectable(r),
                         "High / low applications": f"{r['n_high']:,} / {r['n_low']:,}",
                         "Reading": E.verdict(r)[1]})
    T = pd.DataFrame(rows)
    st.dataframe(T.style.format({"Gap (pts)": "{:.1f}", "95% CI ±": "{:.1f}",
                                 "Smallest detectable gap (pts)": "{:.1f}"}, na_rep="–"),
                 hide_index=True)
    st.markdown(
        f"- **Smallest detectable gap**: the gap this file would find 80% of the time at the 5% level. "
        f"The statewide collateral gap is about 2.3 points, so a file that can only detect gaps above "
        f"that can't answer the question either way.\n"
        f"- **No gap of practical size** means the whole interval sits below {E.PRACTICAL:.0f} points.\n"
        f"- **This page runs {len(rows)} tests.** At the 5% level, about 1 in 20 tests shows a gap by "
        f"chance, so treat a single borderline result with caution.")
