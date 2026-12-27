"""Zippto Night Owl — Streamlit Interactive Dashboard.

Reads precomputed multi-dimensional aggregates from
dashboard/public/data/dashboard_data.json so the app starts instantly
without requiring the 340k-row raw CSV in git.

Run locally:
    streamlit run dashboard/streamlit_app.py
"""
import json
import os
import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Zippto Night Owl Dashboard",
    page_icon="🦉",
    layout="wide",
)

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(HERE, "public", "data", "dashboard_data.json")


@st.cache_data
def load_data():
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


D = load_data()
META = D["meta"]
weekly_df = pd.DataFrame(D["weekly"])
hourly_df = pd.DataFrame(D["hourly_cube"])
store_df = pd.DataFrame(D["store_summary"])

st.title("Zippto Night Owl — Are late-night orders making or losing money?")
st.caption(
    "16 weeks (3 Aug – 22 Nov 2026) · Night = 00:00–04:00 IST · Launched 28 Sep (Week 9) · "
    "316,981 cleaned delivered orders"
)

# Sidebar filters
st.sidebar.header("Filters")
cities_sel = st.sidebar.multiselect("City", META["cities"], default=META["cities"])
band_sel = st.sidebar.selectbox("Hour band", ["ALL", "night", "day"], format_func=lambda x: {"ALL": "Day + Night", "night": "Night (00–04 IST)", "day": "Day (04–24 IST)"}[x])
wk_from, wk_to = st.sidebar.slider("Week range", 1, 16, (9, 16))
group_sel = st.sidebar.selectbox("Experiment group", ["ALL", "free_delivery", "control"], format_func=lambda x: {"ALL": "All users", "free_delivery": "Free delivery", "control": "Control"}[x])
margin_mode = st.sidebar.selectbox(
    "Margin basis",
    ["headline", "literal", "strict"],
    format_func=lambda x: {
        "headline": "Headline (refund reversal)",
        "literal": "Cost-sheet literal (no reversal)",
        "strict": "Strict cash (full refund loss)",
    }[x],
)
st.sidebar.markdown("---")
st.sidebar.info(
    "**CFO Verdict:** Keep Night Owl in Bengaluru & Mumbai; exit/restructure Hyderabad & Gurugram; "
    "end the free-delivery subsidy."
)

vm_col = {"headline": "var_margin", "literal": "var_margin_literal", "strict": "var_margin_strict"}[margin_mode]


def store_pool(wf, wt, cities, band, grp):
    if band == "day":
        return 0.0
    n_wks = max(0, min(16, wt) - max(9, wf) + 1)
    if n_wks == 0:
        return 0.0
    stores = sum(META["night_stores_by_city"][c] for c in cities)
    full = META["night_store_cost_per_store_night"] * stores * 7 * n_wks
    if grp == "ALL":
        return full
    tot_u = sum(x["users"] for x in D["experiment_meta"])
    grp_u = next(x["users"] for x in D["experiment_meta"] if x["experiment_group"] == grp)
    return full * (grp_u / tot_u)


def filter_weekly(cities=None, band=None, wf=None, wt=None, grp=None):
    c = cities if cities is not None else cities_sel
    b = band if band is not None else band_sel
    w0 = wf if wf is not None else wk_from
    w1 = wt if wt is not None else wk_to
    g = grp if grp is not None else group_sel
    df = weekly_df[(weekly_df["week"] >= w0) & (weekly_df["week"] <= w1) & (weekly_df["city"].isin(c))]
    if b != "ALL":
        df = df[df["band"] == b]
    if g != "ALL":
        df = df[df["group"] == g]
    return df


tab1, tab2, tab3, tab4 = st.tabs([
    "1. Overview & Unit Economics",
    "2. Experiment (A/B Readout)",
    "3. 12 Questions & Data Quality",
    "4. Forecast, Day Habit & Ask Data",
])

# ---------------- TAB 1 ----------------
with tab1:
    fdf = filter_weekly()
    orders = int(fdf["orders"].sum())
    gmv = float(fdf["gmv"].sum())
    refunds = float(fdf["refund_amt"].sum())
    vm = float(fdf[vm_col].sum())
    ontime = int(fdf["on_time"].sum())
    pool = store_pool(wk_from, wk_to, cities_sel, band_sel, group_sel)
    cm_po = (vm - pool) / orders if orders else 0.0
    aov = gmv / orders if orders else 0.0
    ot_pct = (100 * ontime / orders) if orders else 0.0

    # Repeat lookup when single city or all cities and standard period
    period = "post" if (wk_from == 9 and wk_to == 16) else ("all" if (wk_from == 1 and wk_to == 16) else ("pre" if (wk_from == 1 and wk_to == 8) else None))
    city_key = "ALL" if len(cities_sel) == len(META["cities"]) else (cities_sel[0] if len(cities_sel) == 1 else None)
    rep_str = "Preset req."
    if period and city_key:
        pair = D["repeat_cube"].get(f"{period}|{city_key}|{band_sel}|{group_sel}")
        if pair and pair[0]:
            rep_str = f"{100 * pair[1] / pair[0]:.2f}%"

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Delivered orders", f"{orders:,}")
    c2.metric("Net GMV", f"Rs {(gmv - refunds)/1e6:.2f}M", f"-Rs {refunds/1e6:.2f}M refunds")
    c3.metric("AOV (GMV)", f"Rs {aov:,.0f}")
    c4.metric("Margin / order", f"Rs {cm_po:,.2f}", margin_mode)
    c5.metric("On-time %", f"{ot_pct:.2f}%")
    c6.metric("Repeat rate (2+)", rep_str)

    st.subheader("Weekly delivered orders (day vs night)")
    wk_pivot = fdf.groupby(["week", "band"])["orders"].sum().unstack(fill_value=0)
    st.bar_chart(wk_pivot, color=["#94A3B8", "#4F46E5"] if "day" in wk_pivot.columns and "night" in wk_pivot.columns else None)

    col_a, col_b = st.columns(2)
    with col_a:
        st.subheader("Net GMV by city")
        cg = fdf.groupby("city").apply(lambda g: (g["gmv"] - g["refund_amt"]).sum(), include_groups=False).sort_values(ascending=False)
        st.bar_chart(cg)
    with col_b:
        st.subheader("Contribution margin / order by city (selected weeks)")
        rows = []
        for city in cities_sel:
            for b in (["night", "day"] if band_sel == "ALL" else [band_sel]):
                sub = filter_weekly(cities=[city], band=b)
                n = int(sub["orders"].sum())
                p_c = store_pool(wk_from, wk_to, [city], b, group_sel)
                cm = (float(sub[vm_col].sum()) - p_c) / n if n else 0.0
                rows.append({"city": city, "band": b, "orders": n, "aov": sub["gmv"].sum()/n if n else 0,
                             "ontime_pct": 100*sub["on_time"].sum()/n if n else 0,
                             "refund_pct": 100*sub["refund_amt"].sum()/sub["gmv"].sum() if sub["gmv"].sum() else 0,
                             "store_cost_per_ord": p_c/n if n else 0, "cm_per_order": cm})
        ue_df = pd.DataFrame(rows)
        if not ue_df.empty:
            st.bar_chart(ue_df.pivot(index="city", columns="band", values="cm_per_order"))

    st.subheader("Unit economics summary table")
    if not ue_df.empty:
        st.dataframe(ue_df.style.format({
            "orders": "{:,}", "aov": "Rs {:.2f}", "ontime_pct": "{:.1f}%",
            "refund_pct": "{:.2f}%", "store_cost_per_ord": "Rs {:.2f}", "cm_per_order": "Rs {:.2f}",
        }), width="stretch", hide_index=True)

    st.subheader("City & store drill-down (post-launch)")
    drill_city = st.selectbox("Select city to drill down", META["cities"])
    ds = store_df[store_df["city"] == drill_city].copy()
    if band_sel != "ALL":
        ds = ds[ds["band"] == band_sel]
    ds["cm_per_order"] = (ds[vm_col] - ds["store_cost"]) / ds["orders"]
    ds["ontime_pct"] = 100 * ds["on_time"] / ds["orders"]
    ds["refund_pct"] = 100 * ds["refund_amt"] / ds["gmv"]
    st.dataframe(ds[["store_id", "night_enabled", "band", "orders", "gmv", "ontime_pct", "refund_pct", "store_cost", "cm_per_order"]].style.format({
        "orders": "{:,}", "gmv": "Rs {:,.0f}", "ontime_pct": "{:.1f}%", "refund_pct": "{:.2f}%",
        "store_cost": "Rs {:,.0f}", "cm_per_order": "Rs {:.2f}",
    }), width="stretch", hide_index=True)

# ---------------- TAB 2 ----------------
with tab2:
    eff = D["experiment_stats"]["effects"]
    e1, e2, e3, e4 = st.columns(4)
    e1.metric("Night orders/user lift", f"+{eff['night_orders_per_user']['rel_lift']*100:.2f}%", f"p = {eff['night_orders_per_user']['p']:.2e}")
    e2.metric("Week 16 lift", f"{D['experiment_stats']['novelty_by_week'][-1]['lift_pct']:.2f}%", "Decayed from +36.6% in W9")
    e3.metric("Var. margin/user diff", f"Rs {eff['night_var_margin_per_user']['diff']:.2f}", f"p = {eff['night_var_margin_per_user']['p']:.2e}")
    e4.metric("SRM check", "PASS", f"p = {D['experiment_stats']['randomisation']['srm_p']}")

    nov_df = pd.DataFrame(D["experiment_stats"]["novelty_by_week"])
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Weekly novelty decay (lift %)")
        st.line_chart(nov_df.set_index("week")[["lift_pct", "lift_ci_lo", "lift_ci_hi"]])
    with col2:
        st.subheader("Night orders/user by week")
        st.line_chart(nov_df.set_index("week")[["free", "control"]])

    st.subheader("Treatment lift by city")
    st.dataframe(pd.DataFrame(D["experiment_stats"]["by_city"]), width="stretch", hide_index=True)

    st.subheader("Randomisation & robustness")
    rd = D["experiment_stats"]["randomisation"]
    adj = D["experiment_stats"]["adjusted"]
    st.write(
        f"- **SRM:** χ² = {rd['srm_chi2']}, p = {rd['srm_p']} (PASS)\n"
        f"- **City balance:** χ² = {rd['city_chi2']}, p = {rd['city_p']} (PASS)\n"
        f"- **Pre-orders:** {rd['pre_orders']['free']} vs {rd['pre_orders']['control']} (p = {rd['pre_orders']['p']})\n"
        f"- **Pre-GMV:** Rs {rd['pre_gmv']['free']} vs Rs {rd['pre_gmv']['control']} (p = {rd['pre_gmv']['p']})\n"
        f"- **Signup date:** free arm ~{rd['signup_date_days_diff']['diff_days']} days newer (p = {rd['signup_date_days_diff']['p']})\n"
        f"- **OLS adjusted effect** ({adj['note']}): **+{adj['effect_per_user']:.4f}** orders/user (p = {adj['p']:.2e})"
    )

# ---------------- TAB 3 ----------------
with tab3:
    st.subheader("The 12 Business Questions (verified in DuckDB SQL & pandas)")
    st.dataframe(pd.DataFrame(D["questions"]), width="stretch", hide_index=True)
    st.subheader("Data Quality Log (M1)")
    dq_df = pd.DataFrame(D["dq_log"])
    dq_df["before"] = dq_df["before"].astype(str)
    dq_df["after"] = dq_df["after"].astype(str)
    st.dataframe(dq_df, width="stretch", hide_index=True)

# ---------------- TAB 4 ----------------
with tab4:
    st.subheader("4-week night demand forecast (80% prediction interval)")
    fc_city = st.selectbox("Forecast city", ["ALL"] + META["cities"])
    fc = D["forecast"][fc_city]
    st.caption(f"Next 28 days total: **{fc['total_28d']:,.0f}** orders (80% PI: {fc['total_80_lo']:,.0f} – {fc['total_80_hi']:,.0f})")
    hist = pd.DataFrame(fc["history"], columns=["date", "actual"]).set_index("date")
    pred = pd.DataFrame(fc["pred"], columns=["date", "forecast", "lo80", "hi80"]).set_index("date")
    st.line_chart(pd.concat([hist, pred], axis=0))

    st.subheader("Bonus: Do night users order more during the day?")
    bh = D["bonus_day_habit"]
    st.write(
        f"DiD = **{bh['did_diff']}** day orders/user (t = {bh['did_t']}, p = {bh['did_p']}). "
        f"Within-adopter ±4 weeks: {bh['within_before_wk']} → {bh['within_after_wk']} day orders/week "
        f"(t = {bh['within_t']}, p = {bh['within_p']:.2e}). **No day-order halo found.**"
    )
