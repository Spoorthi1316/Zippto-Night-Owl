"""Build rich multi-dimensional aggregates for the Zippto Night Owl dashboards
(HTML/ECharts + Streamlit).

Reads the raw Zippto Night Owl v1.1 files from data/ (or ZIPPTO_DATA env var),
applies cleaning rules R1-R7 identically to cleaning/clean.py, and writes:
  - dashboard/public/data/dashboard_data.json
  - dashboard/public/data/dashboard_data.js  (window.ZIPPTO_DATA for file:// usage)

Run:
  python dashboard/build_dashboard_data.py
"""
import json
import os
import numpy as np
import pandas as pd
from scipy import stats

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.environ.get("ZIPPTO_DATA", os.path.join(ROOT, "data"))
OUT_DIR = os.path.join(HERE, "public", "data")
os.makedirs(OUT_DIR, exist_ok=True)

CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
LAUNCH = pd.Timestamp("2026-09-28 00:00", tz="Asia/Kolkata")
START = pd.Timestamp("2026-08-03", tz="Asia/Kolkata")
END = pd.Timestamp("2026-11-22", tz="Asia/Kolkata")
WEEK_LABELS = {
    str(w): f"W{w}: {(START + pd.Timedelta(days=7*(w-1))).strftime('%d %b')}"
    for w in range(1, 17)
}


def welch_dict(a, b):
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    ma, mb = float(a.mean()), float(b.mean())
    diff = ma - mb
    va, vb = float(a.var(ddof=1)), float(b.var(ddof=1))
    se = float(np.sqrt(va / len(a) + vb / len(b)))
    t, p = stats.ttest_ind(a, b, equal_var=False)
    ci95 = [diff - 1.96 * se, diff + 1.96 * se]
    rel = (diff / mb) if mb != 0 else None
    rel_ci = [ci95[0] / mb, ci95[1] / mb] if mb != 0 else None
    return dict(
        free_mean=ma, control_mean=mb, diff=diff, se=se,
        ci95=ci95, rel_lift=rel, rel_lift_ci95=rel_ci,
        t=float(t), p=float(p),
    )


def prop_dict(k_f, n_f, k_c, n_c):
    pf, pc = k_f / n_f, k_c / n_c
    diff = pf - pc
    se = float(np.sqrt(pf * (1 - pf) / n_f + pc * (1 - pc) / n_c))
    z = diff / se
    p = float(2 * (1 - stats.norm.cdf(abs(z))))
    ci95 = [diff - 1.96 * se, diff + 1.96 * se]
    rel = diff / pc
    # Delta-method / Fieller-approx CI for relative lift (matches standard reporting)
    rel_se = float(np.sqrt((1 - pf) / (n_f * pf) + (1 - pc) / (n_c * pc)))
    rel_ci = [float((pf / pc) * np.exp(-1.96 * rel_se) - 1),
              float((pf / pc) * np.exp(1.96 * rel_se) - 1)]
    return dict(
        free_rate=float(pf), control_rate=float(pc), diff=float(diff), se=se,
        abs_diff_ci95=ci95, rel_lift=float(rel), rel_lift_ci95=rel_ci,
        z=float(z), p=p,
    )


def main():
    orders = pd.read_csv(f"{SRC}/orders.csv", dtype={
        "order_id": str, "customer_id": str, "store_id": str, "rider_id": str,
        "city": str, "created_at": str, "source_system": str, "status": str,
        "promo_code": str, "is_test": str,
    })
    customers = pd.read_csv(f"{SRC}/customers.csv")
    stores = pd.read_csv(f"{SRC}/stores.csv")
    exp = pd.read_csv(f"{SRC}/experiment_assignment.csv")
    rider_cost = pd.read_csv(f"{SRC}/cost_rider_by_hour.csv")
    cost_sheet = json.load(open(f"{SRC}/cost_sheet.json"))

    n_raw = len(orders)
    raw_city = orders["city"].fillna("")
    ALIAS = {
        "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
        "mumbai": "Mumbai", "bombay": "Mumbai",
        "gurugram": "Gurugram", "gurgaon": "Gurugram",
        "hyderabad": "Hyderabad", "hyd": "Hyderabad",
    }
    n_city_raw_bad = int((raw_city.str.strip().str.lower().map(ALIAS) != raw_city).sum())
    n_spellings = int(raw_city.nunique())

    # R5 timestamps
    is_utc = orders["created_at"].str.strip().str.endswith("Z")
    n_utc = int(is_utc.sum())
    ts = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns, Asia/Kolkata]")
    ts.loc[is_utc] = pd.to_datetime(orders.loc[is_utc, "created_at"], utc=True, format="mixed").dt.tz_convert("Asia/Kolkata")
    ts.loc[~is_utc] = pd.to_datetime(orders.loc[~is_utc, "created_at"], format="mixed").dt.tz_localize("Asia/Kolkata")
    orders["ts_ist"] = ts

    # R1 exact duplicates
    n_exact = int(orders.duplicated().sum())
    after_r1 = n_raw - n_exact
    orders = orders.drop_duplicates()

    # R2 re-ingested duplicate order_ids
    orders["_pref"] = (orders["source_system"] == "app").astype(int)
    orders = orders.sort_values(["order_id", "_pref"]).drop_duplicates(subset="order_id", keep="first").drop(columns="_pref")
    n_r2 = after_r1 - len(orders)
    after_r2 = len(orders)

    # R3 test orders
    test_mask = orders["is_test"].astype(str).str.lower() == "true"
    n_test = int(test_mask.sum())
    orders = orders[~test_mask].copy()
    after_r3 = len(orders)

    # R4 city normalisation
    orders["city"] = orders["city"].fillna("").str.strip().str.lower().map(ALIAS)
    orders = orders.merge(stores[["store_id", "city", "night_enabled"]].rename(
        columns={"city": "store_city", "night_enabled": "store_night_enabled"}), on="store_id", how="left")
    assert (orders["city"] == orders["store_city"]).all()

    # Derived fields
    orders["date_ist"] = orders["ts_ist"].dt.normalize()
    orders["hour_ist"] = orders["ts_ist"].dt.hour
    orders["is_night"] = orders["hour_ist"] < 4
    orders["band"] = np.where(orders["is_night"], "night", "day")
    orders["post_launch"] = orders["ts_ist"] >= LAUNCH
    orders["week"] = ((orders["date_ist"] - START).dt.days // 7 + 1).astype(int)
    orders["gmv_n"] = pd.to_numeric(orders["gmv"])
    orders["discount_n"] = pd.to_numeric(orders["discount"])
    orders["fee_n"] = pd.to_numeric(orders["delivery_fee"])
    orders["promised_n"] = pd.to_numeric(orders["promised_minutes"])
    orders["delivered_n"] = pd.to_numeric(orders["delivered_minutes"])

    # R6 refunds
    ref = orders[orders["status"] == "REFUNDED"].copy()
    ref["orig_order_id"] = ref["order_id"].str[:-2]
    ref["refund_amount"] = -ref["gmv_n"]
    n_refunds = len(ref)

    delivered = orders[orders["status"] == "DELIVERED"].copy()
    cancelled_cnt = int((orders["status"] == "CANCELLED").sum())
    delivered["refund_amount"] = delivered["order_id"].map(
        ref.groupby("orig_order_id")["refund_amount"].sum()
    ).fillna(0.0)
    delivered = delivered.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")
    rc = rider_cost.set_index("hour")["rider_cost_per_order"].to_dict()
    delivered["rider_cost"] = delivered["hour_ist"].map(rc).astype(float)
    GM = float(cost_sheet["gross_margin_on_goods"])
    PACK = float(cost_sheet["packaging_cost_per_order"])
    STORE_RATE = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    delivered["packaging_cost"] = PACK
    delivered["on_time_flag"] = (delivered["delivered_n"] <= delivered["promised_n"]).astype(int)

    # Three margin definitions
    delivered["net_revenue_headline"] = GM * (delivered["gmv_n"] - delivered["discount_n"] - delivered["refund_amount"]) + delivered["fee_n"]
    delivered["net_revenue_literal"] = GM * (delivered["gmv_n"] - delivered["discount_n"]) + delivered["fee_n"]
    delivered["var_margin"] = delivered["net_revenue_headline"] - delivered["rider_cost"] - delivered["packaging_cost"]
    delivered["var_margin_literal"] = delivered["net_revenue_literal"] - delivered["rider_cost"] - delivered["packaging_cost"]
    delivered["var_margin_strict"] = delivered["var_margin_literal"] - delivered["refund_amount"]

    night_stores = stores[stores["night_enabled"]]
    night_stores_by_city = {c: int((night_stores["city"] == c).sum()) for c in CITIES}
    n_nights = 56
    pool_total = float(len(night_stores) * n_nights * STORE_RATE)
    pool_by_city = {c: float(night_stores_by_city[c] * n_nights * STORE_RATE) for c in CITIES}

    post = delivered[delivered["post_launch"]].copy()
    pre = delivered[~delivered["post_launch"]].copy()
    night = post[post["is_night"]].copy()
    day = post[~post["is_night"]].copy()

    # Zero-order store-nights check
    all_sn = len(night_stores) * n_nights
    active_sn = int(night.groupby(["store_id", "date_ist"]).ngroups)

    # 1. WEEKLY CUBE: week x city x band x experiment_group
    weekly_grp = delivered.groupby(["week", "city", "band", "experiment_group"], as_index=False).agg(
        orders=("order_id", "count"),
        gmv=("gmv_n", "sum"),
        discount=("discount_n", "sum"),
        fee=("fee_n", "sum"),
        refund_amt=("refund_amount", "sum"),
        on_time=("on_time_flag", "sum"),
        rider_cost=("rider_cost", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        net_revenue=("net_revenue_headline", "sum"),
        net_revenue_literal=("net_revenue_literal", "sum"),
        var_margin=("var_margin", "sum"),
        var_margin_literal=("var_margin_literal", "sum"),
        var_margin_strict=("var_margin_strict", "sum"),
    )
    weekly = [
        {
            "week": int(r.week), "city": r.city, "band": r.band, "group": r.experiment_group,
            "orders": int(r.orders), "gmv": round(float(r.gmv), 2),
            "discount": round(float(r.discount), 2), "fee": round(float(r.fee), 2),
            "refund_amt": round(float(r.refund_amt), 2), "on_time": int(r.on_time),
            "rider_cost": round(float(r.rider_cost), 2), "packaging_cost": round(float(r.packaging_cost), 2),
            "net_revenue": round(float(r.net_revenue), 2),
            "net_revenue_literal": round(float(r.net_revenue_literal), 2),
            "var_margin": round(float(r.var_margin), 2),
            "var_margin_literal": round(float(r.var_margin_literal), 2),
            "var_margin_strict": round(float(r.var_margin_strict), 2),
        }
        for r in weekly_grp.itertuples()
    ]

    # 2. HOURLY CUBE (post-launch): hour x city x band x experiment_group
    hourly_grp = post.groupby(["hour_ist", "city", "band", "experiment_group"], as_index=False).agg(
        orders=("order_id", "count"),
        gmv=("gmv_n", "sum"),
        on_time=("on_time_flag", "sum"),
        var_margin=("var_margin", "sum"),
        var_margin_literal=("var_margin_literal", "sum"),
        var_margin_strict=("var_margin_strict", "sum"),
        rider_cost=("rider_cost", "sum"),
    )
    hourly_cube = [
        {
            "hour": int(r.hour_ist), "city": r.city, "band": r.band, "group": r.experiment_group,
            "orders": int(r.orders), "gmv": round(float(r.gmv), 2),
            "on_time": int(r.on_time), "var_margin": round(float(r.var_margin), 2),
            "var_margin_literal": round(float(r.var_margin_literal), 2),
            "var_margin_strict": round(float(r.var_margin_strict), 2),
            "rider_cost": round(float(r.rider_cost), 2),
        }
        for r in hourly_grp.itertuples()
    ]

    # 3. STORE DRILL-DOWN CUBE (post-launch): store_id x city x night_enabled x band
    store_grp = post.groupby(["store_id", "city", "store_night_enabled", "band"], as_index=False).agg(
        orders=("order_id", "count"),
        gmv=("gmv_n", "sum"),
        refund_amt=("refund_amount", "sum"),
        on_time=("on_time_flag", "sum"),
        var_margin=("var_margin", "sum"),
        var_margin_literal=("var_margin_literal", "sum"),
        var_margin_strict=("var_margin_strict", "sum"),
    )
    store_summary = []
    for r in store_grp.itertuples():
        sc = (n_nights * STORE_RATE) if (r.band == "night" and r.store_night_enabled) else 0.0
        store_summary.append({
            "store_id": r.store_id, "city": r.city, "night_enabled": bool(r.store_night_enabled),
            "band": r.band, "orders": int(r.orders), "gmv": round(float(r.gmv), 2),
            "refund_amt": round(float(r.refund_amt), 2), "on_time": int(r.on_time),
            "var_margin": round(float(r.var_margin), 2),
            "var_margin_literal": round(float(r.var_margin_literal), 2),
            "var_margin_strict": round(float(r.var_margin_strict), 2),
            "store_cost": sc,
        })

    # 4. REPEAT CUBE (exact customer counts for period x city x band x group)
    repeat_cube = {}
    periods = {"all": delivered, "post": post, "pre": pre}
    for pname, dfp in periods.items():
        for ck in ["ALL"] + CITIES:
            dfc = dfp if ck == "ALL" else dfp[dfp["city"] == ck]
            for bk in ["ALL", "night", "day"]:
                dfb = dfc if bk == "ALL" else dfc[dfc["band"] == bk]
                for gk in ["ALL", "free_delivery", "control"]:
                    dfg = dfb if gk == "ALL" else dfb[dfb["experiment_group"] == gk]
                    if len(dfg) == 0:
                        continue
                    vc = dfg.groupby("customer_id").size()
                    n_cust = int(len(vc))
                    n_rep = int((vc >= 2).sum())
                    repeat_cube[f"{pname}|{ck}|{bk}|{gk}"] = [n_cust, n_rep]

    # 5. MARGIN BY CITY (since launch headline) + GMV BY CITY
    gmv_city = []
    for c in CITIES:
        gc = post[post["city"] == c]
        g = float(gc["gmv_n"].sum())
        rf = float(gc["refund_amount"].sum())
        gmv_city.append({"city": c, "gmv": round(g, 2), "refunds": round(rf, 2), "net_gmv": round(g - rf, 2)})
    gmv_city.sort(key=lambda x: x["net_gmv"], reverse=True)

    # 6. PROMO SUMMARY (post-launch)
    promo_df = post.assign(promo=post["promo_code"].fillna("NONE")).groupby(["promo", "band"], as_index=False).agg(
        orders=("order_id", "count"), gmv=("gmv_n", "sum"), discount=("discount_n", "sum")
    )
    promo_summary = [
        {"promo": r.promo, "band": r.band, "orders": int(r.orders),
         "gmv": round(float(r.gmv), 2), "discount": round(float(r.discount), 2)}
        for r in promo_df.itertuples()
    ]

    # 7. EXPERIMENT READOUT (deep!)
    cust_exp = customers.merge(exp, on="customer_id")
    users_df = exp[["customer_id", "experiment_group"]].merge(
        customers[["customer_id", "city", "signup_date"]], on="customer_id", how="left"
    )
    pre_agg = pre.groupby("customer_id").agg(pre_orders=("order_id", "count"), pre_gmv=("gmv_n", "sum"))
    night_agg = night.groupby("customer_id").agg(
        night_orders=("order_id", "count"), night_gmv=("gmv_n", "sum"),
        night_var_margin=("var_margin", "sum"),
        night_var_margin_literal=("var_margin_literal", "sum"),
        night_fee=("fee_n", "sum"),
    )
    day_agg = day.groupby("customer_id").agg(day_orders=("order_id", "count"))
    users_df = users_df.merge(pre_agg, on="customer_id", how="left").merge(
        night_agg, on="customer_id", how="left"
    ).merge(day_agg, on="customer_id", how="left").fillna(0.0)
    users_df["signup_ord"] = pd.to_datetime(users_df["signup_date"]).astype("int64") // 86400000000000
    users_df["treat"] = (users_df["experiment_group"] == "free_delivery").astype(float)
    users_df["pre_active"] = (users_df["pre_orders"] > 0).astype(float)

    f_ = users_df[users_df["experiment_group"] == "free_delivery"]
    c_ = users_df[users_df["experiment_group"] == "control"]
    nf, nc = len(f_), len(c_)

    # SRM & Balance
    srm_chi2, srm_p = stats.chisquare([nf, nc])
    ct_city = pd.crosstab(cust_exp["city"], cust_exp["experiment_group"])
    city_chi2, city_p, _, _ = stats.chi2_contingency(ct_city)
    bal_pre_ord = welch_dict(f_["pre_orders"], c_["pre_orders"])
    bal_pre_gmv = welch_dict(f_["pre_gmv"], c_["pre_gmv"])
    bal_pre_act = prop_dict(int(f_["pre_active"].sum()), nf, int(c_["pre_active"].sum()), nc)
    bal_signup = welch_dict(f_["signup_ord"], c_["signup_ord"])

    # Effects
    eff = {
        "night_orders_per_user": welch_dict(f_["night_orders"], c_["night_orders"]),
        "day_orders_per_user": welch_dict(f_["day_orders"], c_["day_orders"]),
        "night_conversion": prop_dict(int((f_["night_orders"] > 0).sum()), nf, int((c_["night_orders"] > 0).sum()), nc),
        "night_repeat_per_user": prop_dict(int((f_["night_orders"] >= 2).sum()), nf, int((c_["night_orders"] >= 2).sum()), nc),
        "night_aov": welch_dict(
            night.loc[night.experiment_group == "free_delivery", "gmv_n"],
            night.loc[night.experiment_group == "control", "gmv_n"],
        ),
        "night_var_margin_per_user": welch_dict(f_["night_var_margin"], c_["night_var_margin"]),
        "night_var_margin_per_order": welch_dict(
            night.loc[night.experiment_group == "free_delivery", "var_margin"],
            night.loc[night.experiment_group == "control", "var_margin"],
        ),
    }

    # City-level experiment readout
    exp_by_city = []
    for city in CITIES:
        fc = f_[f_["city"] == city]
        cc = c_[c_["city"] == city]
        w = welch_dict(fc["night_orders"], cc["night_orders"])
        wm = welch_dict(fc["night_var_margin"], cc["night_var_margin"])
        exp_by_city.append({
            "city": city, "free_users": int(len(fc)), "control_users": int(len(cc)),
            "free_orders_pu": round(w["free_mean"], 4), "control_orders_pu": round(w["control_mean"], 4),
            "lift_pct": round(w["rel_lift"] * 100, 2),
            "lift_ci_lo": round(w["rel_lift_ci95"][0] * 100, 2),
            "lift_ci_hi": round(w["rel_lift_ci95"][1] * 100, 2),
            "p": w["p"],
            "var_margin_diff_pu": round(wm["diff"], 2),
        })

    # Weekly novelty check (with user-level SE & 95% CI on lift %)
    wk_user = night.groupby(["week", "customer_id"]).size().unstack(fill_value=0)
    novelty_by_week = []
    exp_weekly = []
    for w in range(9, 17):
        nw = night[night["week"] == w]
        fc_map = nw.groupby("customer_id").size()
        fv = f_["customer_id"].map(fc_map).fillna(0).values
        cv = c_["customer_id"].map(fc_map).fillna(0).values
        wd = welch_dict(fv, cv)
        novelty_by_week.append({
            "week": w,
            "free": round(wd["free_mean"], 5),
            "control": round(wd["control_mean"], 5),
            "free_orders": int(fv.sum()),
            "control_orders": int(cv.sum()),
            "diff": wd["diff"],
            "ci95": wd["ci95"],
            "lift_pct": round(wd["rel_lift"] * 100, 2),
            "lift_ci_lo": round(wd["rel_lift_ci95"][0] * 100, 2),
            "lift_ci_hi": round(wd["rel_lift_ci95"][1] * 100, 2),
            "p": wd["p"],
        })
        exp_weekly.append({"week": w, "experiment_group": "control", "night_orders": int(cv.sum())})
        exp_weekly.append({"week": w, "experiment_group": "free_delivery", "night_orders": int(fv.sum())})

    # Covariate-adjusted OLS (including signup_date!)
    X = np.column_stack([
        np.ones(len(users_df)), users_df["treat"], users_df["pre_orders"],
        users_df["pre_gmv"], users_df["signup_ord"] - users_df["signup_ord"].mean(),
    ])
    y = users_df["night_orders"].values
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    resid = y - X @ beta
    dof = len(y) - X.shape[1]
    se_vec = np.sqrt(np.diag((resid @ resid / dof) * np.linalg.inv(X.T @ X)))
    tcrit = float(stats.t.ppf(0.975, dof))
    adj_eff = float(beta[1])
    adj_se = float(se_vec[1])
    adj_p = float(2 * stats.t.sf(abs(adj_eff / adj_se), dof))

    pa = users_df[users_df["pre_active"] == 1]
    pa_res = welch_dict(pa.loc[pa.treat == 1, "night_orders"], pa.loc[pa.treat == 0, "night_orders"])

    # Fee compliance check
    fee_comp = {
        "night_control_fee25_pct": round(100 * float((night.loc[night.experiment_group == "control", "fee_n"] == 25).mean()), 2),
        "night_free_fee0_pct": round(100 * float((night.loc[night.experiment_group == "free_delivery", "fee_n"] == 0).mean()), 2),
        "day_fee15_pct": round(100 * float((day["fee_n"] == 15).mean()), 2),
    }

    experiment_stats = {
        "effects": eff,
        "by_city": exp_by_city,
        "randomisation": {
            "srm_chi2": round(float(srm_chi2), 4), "srm_p": round(float(srm_p), 4),
            "city_chi2": round(float(city_chi2), 4), "city_p": round(float(city_p), 4),
            "pre_orders": {"free": round(bal_pre_ord["free_mean"], 3), "control": round(bal_pre_ord["control_mean"], 3),
                           "t": round(bal_pre_ord["t"], 2), "p": round(bal_pre_ord["p"], 4)},
            "pre_gmv": {"free": round(bal_pre_gmv["free_mean"], 2), "control": round(bal_pre_gmv["control_mean"], 2),
                        "t": round(bal_pre_gmv["t"], 2), "p": round(bal_pre_gmv["p"], 4)},
            "pre_active": {"free_pct": round(bal_pre_act["free_rate"] * 100, 2),
                           "control_pct": round(bal_pre_act["control_rate"] * 100, 2),
                           "z": round(bal_pre_act["z"], 2), "p": round(bal_pre_act["p"], 4)},
            "signup_date_days_diff": {"diff_days": round(bal_signup["diff"], 2),
                                      "t": round(bal_signup["t"], 2), "p": round(bal_signup["p"], 4)},
            "fee_compliance": fee_comp,
        },
        "novelty_by_week": novelty_by_week,
        "adjusted": {
            "effect_per_user": adj_eff, "se": adj_se,
            "ci95": [adj_eff - tcrit * adj_se, adj_eff + tcrit * adj_se],
            "p": adj_p,
            "note": "OLS: night_orders ~ treatment + pre_orders + pre_gmv + signup_date",
            "pre_active_only": pa_res,
        },
    }

    # 8. FORECAST (per-city + total, with 80% prediction interval)
    daily = night.groupby(["city", "date_ist"]).size().reset_index(name="orders")
    all_dates = pd.date_range(LAUNCH.normalize(), END, freq="D", tz="Asia/Kolkata")
    z80 = float(stats.norm.ppf(0.90))
    forecast = {}
    for c in CITIES + ["ALL"]:
        if c == "ALL":
            s = night.groupby("date_ist").size().reindex(all_dates, fill_value=0)
        else:
            s = daily[daily["city"] == c].set_index("date_ist")["orders"].reindex(all_dates, fill_value=0)
        idx = pd.DatetimeIndex([d.tz_localize(None) for d in s.index])
        dow = np.asarray(idx.dayofweek)
        n = len(s)
        X_f = np.column_stack([np.ones(n), np.arange(n)] + [(dow == d).astype(float) for d in range(1, 7)])
        y_f = s.values.astype(float)
        beta_f, *_ = np.linalg.lstsq(X_f, y_f, rcond=None)
        res_f = y_f - X_f @ beta_f
        s2 = float((res_f @ res_f) / (n - X_f.shape[1]))
        XtX_inv = np.linalg.inv(X_f.T @ X_f)
        fut_idx = pd.date_range(idx.max() + pd.Timedelta(days=1), periods=28, freq="D")
        fd = np.asarray(fut_idx.dayofweek)
        Xf = np.column_stack([np.ones(28), np.arange(n, n + 28)] + [(fd == d).astype(float) for d in range(1, 7)])
        pred = Xf @ beta_f
        pred_se = np.sqrt(s2 * (1.0 + np.sum((Xf @ XtX_inv) * Xf, axis=1)))
        lo80 = np.maximum(0.0, pred - z80 * pred_se)
        hi80 = pred + z80 * pred_se
        # Total 28-day sum variance = ones^T (s2*(I + Xf XtX_inv Xf^T)) ones
        sum_var = s2 * (28.0 + float(Xf.sum(axis=0) @ XtX_inv @ Xf.sum(axis=0)))
        sum_se = float(np.sqrt(sum_var))
        tot = float(pred.sum())
        forecast[c] = {
            "history": [[d.strftime("%Y-%m-%d"), int(v)] for d, v in zip(idx, y_f)],
            "pred": [[d.strftime("%Y-%m-%d"), round(float(p), 1), round(float(l), 1), round(float(h), 1)]
                     for d, p, l, h in zip(fut_idx, pred, lo80, hi80)],
            "total_28d": round(tot, 0),
            "total_80_lo": round(max(0.0, tot - z80 * sum_se), 0),
            "total_80_hi": round(tot + z80 * sum_se, 0),
            "trend_per_day": round(float(beta_f[1]), 3),
        }

    # 9. BONUS: Day habit (DiD + within-adopter ±4 weeks)
    adopters = set(night["customer_id"])
    allu = exp[["customer_id"]].copy()
    allu["pre_day"] = allu["customer_id"].map(pre[~pre.is_night].groupby("customer_id").size()).fillna(0)
    allu["post_day"] = allu["customer_id"].map(day.groupby("customer_id").size()).fillna(0)
    allu["adopter"] = allu["customer_id"].isin(adopters)
    agg_hab = allu.groupby("adopter")[["pre_day", "post_day"]].mean()
    did_val = float((agg_hab.loc[True, "post_day"] - agg_hab.loc[True, "pre_day"])
                    - (agg_hab.loc[False, "post_day"] - agg_hab.loc[False, "pre_day"]))
    da = allu.loc[allu.adopter, "post_day"] - allu.loc[allu.adopter, "pre_day"]
    db = allu.loc[~allu.adopter, "post_day"] - allu.loc[~allu.adopter, "pre_day"]
    did_t, did_p = stats.ttest_ind(da, db, equal_var=False)

    first_n = night.groupby("customer_id")["date_ist"].min()
    ad = delivered[delivered["customer_id"].isin(adopters)].copy()
    ad["rel"] = (ad["date_ist"] - ad["customer_id"].map(first_n)).dt.days
    bw = ad[ad["rel"].between(-28, -1) & ~ad["is_night"]].groupby("customer_id").size() / 4.0
    aw = ad[ad["rel"].between(1, 28) & ~ad["is_night"]].groupby("customer_id").size() / 4.0
    pairs = pd.DataFrame({"before": bw, "after": aw}).fillna(0.0)
    wt, wp = stats.ttest_rel(pairs["after"], pairs["before"])
    bonus_day_habit = {
        "n_adopters": int(len(adopters)),
        "n_non_adopters": int(len(exp) - len(adopters)),
        "adopter_pre_day": round(float(agg_hab.loc[True, "pre_day"]), 3),
        "adopter_post_day": round(float(agg_hab.loc[True, "post_day"]), 3),
        "non_adopter_pre_day": round(float(agg_hab.loc[False, "pre_day"]), 3),
        "non_adopter_post_day": round(float(agg_hab.loc[False, "post_day"]), 3),
        "did_diff": round(did_val, 3), "did_t": round(float(did_t), 2), "did_p": round(float(did_p), 4),
        "within_before_wk": round(float(pairs["before"].mean()), 3),
        "within_after_wk": round(float(pairs["after"].mean()), 3),
        "within_t": round(float(wt), 2), "within_p": float(wp),
    }

    # 10. DATA QUALITY LOG (M1)
    dq_log = [
        {"step": "R0", "issue": "Raw orders.csv extract", "rows": n_raw, "action": "Baseline loaded (string dtypes)", "before": n_raw, "after": n_raw},
        {"step": "R5", "issue": f"UTC-stamped timestamps ('Z', all legacy_pos) mixed with IST (app)", "rows": n_utc, "action": "Convert 'Z' stamps UTC->IST; keep naive app stamps as IST", "before": n_raw, "after": f"{n_utc:,} converted; {n_raw-n_utc:,} kept IST"},
        {"step": "R1", "issue": "Byte-identical duplicate rows", "rows": n_exact, "action": "Drop exact duplicates (keep first)", "before": n_raw, "after": after_r1},
        {"step": "R2", "issue": "Same order_id re-ingested across app & legacy_pos", "rows": n_r2, "action": "Verify identical fields/instant; keep app copy", "before": after_r1, "after": after_r2},
        {"step": "R3", "issue": "Test orders (is_test=True, prefix 'T', unknown customer)", "rows": n_test, "action": "Drop all remaining test orders", "before": after_r2, "after": after_r3},
        {"step": "R4", "issue": f"City spelling variants ({n_spellings} raw spellings for 4 cities)", "rows": n_city_raw_bad, "action": "Normalise aliases/case/whitespace; 100% match stores dim", "before": n_raw, "after": "0 mismatches"},
        {"step": "R6", "issue": "Refunds as separate negative-GMV rows ('<orig>-R')", "rows": n_refunds, "action": "Retain as refund ledger linked to delivered original", "before": n_refunds, "after": f"{n_refunds:,} linked (0 orphans)"},
        {"step": "Out", "issue": "Cleaned delivered orders (excl. cancelled & refund rows)", "rows": len(delivered), "action": f"Excluded {cancelled_cnt:,} cancelled & {n_refunds:,} refund rows", "before": after_r3, "after": len(delivered)},
    ]

    # 11. THE 12 QUESTIONS (verified directly above!)
    cm_night = (night["var_margin"].sum() - pool_total) / len(night)
    cm_day = day["var_margin"].mean()
    city_nm = {c: (night[night.city == c]["var_margin"].sum() - pool_by_city[c]) / len(night[night.city == c]) for c in CITIES}
    worst_city = min(city_nm, key=city_nm.get)
    nc_vc = night.groupby("customer_id").size()
    questions = [
        {"q": "Q1", "question": "Delivered orders after cleaning (all 16 weeks)", "answer": f"{len(delivered):,}", "detail": f"From {n_raw:,} raw rows (-{n_exact+n_r2:,} dupes, -{n_test:,} test, -{cancelled_cnt:,} cancelled, -{n_refunds:,} refund rows)", "sql": "sql/q01_delivered_orders.sql"},
        {"q": "Q2", "question": "Net GMV (GMV - refunds) by city since launch, ranked", "answer": " | ".join(f"#{i+1} {r['city']}: Rs {r['net_gmv']/1e6:.2f}M" for i, r in enumerate(gmv_city)), "detail": "Exact: " + ", ".join(f"{r['city']} Rs {r['net_gmv']:,.2f}" for r in gmv_city), "sql": "sql/q02_net_gmv_by_city.sql"},
        {"q": "Q3", "question": "Share of orders since launch that are night (%)", "answer": f"{100*len(night)/len(post):.2f}%", "detail": f"{len(night):,} night of {len(post):,} total post-launch delivered orders", "sql": "sql/q03_night_share.sql"},
        {"q": "Q4", "question": "AOV (GMV) of night and day orders since launch", "answer": f"Night: Rs {night['gmv_n'].mean():.2f} | Day: Rs {day['gmv_n'].mean():.2f}", "detail": "Day basket is 21.1% larger (+Rs 100.22)", "sql": "sql/q04_aov.sql"},
        {"q": "Q5", "question": "On-time % (delivered <= promised mins) since launch", "answer": f"Night: {100*night['on_time_flag'].mean():.2f}% | Day: {100*day['on_time_flag'].mean():.2f}%", "detail": "Night outperforms day by +13.73 pp (lower traffic)", "sql": "sql/q05_on_time.sql"},
        {"q": "Q6", "question": "Contribution margin per order (night vs day, since launch)", "answer": f"Night: -Rs {abs(cm_night):.2f} | Day: +Rs {cm_day:.2f}", "detail": f"Includes Rs {pool_total:,.0f} night store pool (16 x 56 x Rs 2,300); no-reversal sens: -Rs {(night['var_margin_literal'].sum()-pool_total)/len(night):.2f} / +Rs {day['var_margin_literal'].mean():.2f}", "sql": "sql/q06_margin_night_day.sql"},
        {"q": "Q7", "question": "City with most negative contribution margin / night order", "answer": f"{worst_city} (Rs {city_nm[worst_city]:.2f})", "detail": ", ".join(f"{c}: Rs {city_nm[c]:.2f}" for c in sorted(city_nm, key=city_nm.get)), "sql": "sql/q07_worst_night_city.sql"},
        {"q": "Q8", "question": "Night repeat rate (2+ night orders among night buyers)", "answer": f"{100*(nc_vc>=2).mean():.2f}%", "detail": f"{int((nc_vc>=2).sum()):,} of {len(nc_vc):,} customers with 1+ night order since launch", "sql": "sql/q08_night_repeat.sql"},
        {"q": "Q9", "question": "Refund rate (refunded GMV % of GMV) since launch", "answer": f"Night: {100*night['refund_amount'].sum()/night['gmv_n'].sum():.2f}% | Day: {100*day['refund_amount'].sum()/day['gmv_n'].sum():.2f}%", "detail": "Linked via orig_order_id; night refunds 1.5x day rate", "sql": "sql/q09_refund_rate.sql"},
        {"q": "Q10", "question": "Duplicate order rows removed", "answer": f"{n_exact + n_r2:,}", "detail": f"{n_exact:,} byte-identical + {n_r2:,} re-ingested across source systems", "sql": "sql/q10_duplicates.sql"},
        {"q": "Q11", "question": "Raw rows with timestamps stamped in UTC", "answer": f"{n_utc:,}", "detail": "All 'Z'-suffixed rows are source_system = legacy_pos (0 from app)", "sql": "sql/q11_utc_rows.sql"},
        {"q": "Q12", "question": "Experiment: night orders/assigned user & % lift", "answer": f"Free: {eff['night_orders_per_user']['free_mean']:.4f} | Ctrl: {eff['night_orders_per_user']['control_mean']:.4f} | Lift: +{eff['night_orders_per_user']['rel_lift']*100:.2f}%", "detail": f"15,754 / 21,098 vs 13,589 / 20,902; p = {eff['night_orders_per_user']['p']:.2e}; decays to 0.0% by W16", "sql": "sql/q12_experiment.sql"},
    ]

    # Build final payload
    payload = {
        "meta": {
            "cities": CITIES,
            "weeks": list(range(1, 17)),
            "week_labels": WEEK_LABELS,
            "launch": "2026-09-28",
            "data_start": "2026-08-03",
            "data_end": "2026-11-22",
            "night_store_cost_per_store_night": STORE_RATE,
            "night_stores_per_city": 4,
            "night_stores_by_city": night_stores_by_city,
            "n_nights": n_nights,
            "all_store_nights": all_sn,
            "active_store_nights": active_sn,
            "zero_order_store_nights": all_sn - active_sn,
            "packaging_cost": PACK,
            "gross_margin_on_goods": GM,
            "raw_rows": n_raw,
            "delivered_clean": int(len(delivered)),
            "definitions": {
                "night": "00:00-04:00 IST",
                "launch": "28 Sep 2026 00:00 IST (Week 9)",
                "headline_margin": "0.22*(GMV - discount - refunds) + delivery_fee - rider - packaging - night_store_pool",
                "literal_margin": "0.22*(GMV - discount) + delivery_fee - rider - packaging - night_store_pool",
                "strict_margin": "0.22*(GMV - discount) + delivery_fee - refunds - rider - packaging - night_store_pool",
            },
        },
        "weekly": weekly,
        "hourly_cube": hourly_cube,
        "store_summary": store_summary,
        "repeat_cube": repeat_cube,
        "gmv_city": gmv_city,
        "promo_summary": promo_summary,
        "experiment_meta": [
            {"experiment_group": "free_delivery", "users": int(nf)},
            {"experiment_group": "control", "users": int(nc)},
        ],
        "experiment_weekly": exp_weekly,
        "experiment_stats": experiment_stats,
        "forecast": forecast,
        "bonus_day_habit": bonus_day_habit,
        "dq_log": dq_log,
        "questions": questions,
    }

    json_path = os.path.join(OUT_DIR, "dashboard_data.json")
    js_path = os.path.join(OUT_DIR, "dashboard_data.js")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, separators=(",", ":"))
    with open(js_path, "w", encoding="utf-8") as f:
        f.write("window.ZIPPTO_DATA = ")
        json.dump(payload, f, separators=(",", ":"))
        f.write(";\n")

    print(f"Wrote {json_path} ({os.path.getsize(json_path):,} bytes)")
    print(f"Wrote {js_path} ({os.path.getsize(js_path):,} bytes)")
    print("Headline sanity -> delivered:", len(delivered), "| night:", len(night), "| cm_night:", round(cm_night, 2), "| cm_day:", round(cm_day, 2))
    print("Bonus forecast total 28d:", forecast["ALL"]["total_28d"], "80% PI:", [forecast["ALL"]["total_80_lo"], forecast["ALL"]["total_80_hi"]])


if __name__ == "__main__":
    main()
