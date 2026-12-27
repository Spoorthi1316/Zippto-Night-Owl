"""Zippto Night Owl - cleaning pipeline (M1).
Produces the cleaned DuckDB database used by every SQL answer, plus the
data-quality log with before/after counts.

Rules (documented in the report):
  R1 Exact duplicate rows dropped (byte-identical).
  R2 Remaining duplicate order_id rows (same order re-ingested by a second
     source system; same instant after TZ normalisation, same business
     fields) - keep one canonical row, prefer source_system='app'.
  R3 Test orders dropped: is_test=True, order_id prefixed 'T', customer not
     present in customers dim.
  R4 City normalised (trim/case/aliases: bangalore, blr, bombay, gurgaon,
     hyd ...) and cross-checked against the store dimension.
  R5 Timestamps: 'Z'-suffixed = UTC (all legacy_pos) -> converted to IST;
     naive timestamps = IST (all app). Q11 counts raw UTC-stamped rows.
  R6 Refund rows: status REFUNDED, negative gmv, order_id = '<orig>-R'.
     Kept as separate rows, linked to the delivered original by stripping
     '-R'; refund amount = -gmv (partial refunds allowed).
  R7 Night = 00:00-04:00 IST of order created_at; launch = >= 2026-09-28
     00:00 IST. Week = Mon-Sun, week 1 starts Mon 3 Aug 2026.

Margin definition (headline, disclosed in the report and README):
  net revenue  = 0.22 * (GMV - discount - refunds) + delivery_fee
  contribution = net revenue - rider cost - packaging cost
                 (night orders additionally carry the allocated night store cost)
  i.e. the 22% goods margin is earned on net-of-refund merchandise, consistent
  with the net-GMV treatment in Q2. Sensitivities disclosed in the report:
  cost-sheet literal (no reversal): 0.22*(GMV - discount) + fee;
  strict cash view (no-return refunds): 0.22*(GMV-discount) + fee - refund.
"""
import pandas as pd
import numpy as np
import duckdb, json, os

# Paths are repo-relative by default: put the dataset CSVs in <repo>/data/ and run
# `python cleaning/clean.py` from the repo root (README reproduce step 3).
# Environment overrides let the canonical build run elsewhere:
#   ZIPPTO_DATA=<dir holding the 7 dataset files>  ZIPPTO_WORK=<output dir>
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("ZIPPTO_DATA", os.path.join(ROOT, "data"))
WORK = os.environ.get("ZIPPTO_WORK", os.path.join(ROOT, "work"))
DB = f"{WORK}/zippto.duckdb"
os.makedirs(WORK, exist_ok=True)
if os.path.exists(DB):
    os.remove(DB)

dq = []  # data-quality log entries

def log(step, issue, rows_affected, action, before, after):
    dq.append(dict(step=step, issue=issue, rows_affected=rows_affected,
                   action=action, before=before, after=after))

# ---------------- load ----------------
orders = pd.read_csv(f"{SRC}/orders.csv", dtype={"order_id":str,"customer_id":str,"store_id":str,
        "rider_id":str,"city":str,"created_at":str,"source_system":str,"status":str,
        "promo_code":str,"is_test":str})
customers = pd.read_csv(f"{SRC}/customers.csv")
stores = pd.read_csv(f"{SRC}/stores.csv")
riders = pd.read_csv(f"{SRC}/riders.csv")
exp = pd.read_csv(f"{SRC}/experiment_assignment.csv")
rider_cost = pd.read_csv(f"{SRC}/cost_rider_by_hour.csv")
cost_sheet = json.load(open(f"{SRC}/cost_sheet.json"))

n_raw = len(orders)
log("R0", "Raw extract", n_raw, "baseline", n_raw, n_raw)

# raw-file bases for the DQ log (independent of dedup order -> fully reproducible)
_raw_test = orders["is_test"].astype(str).str.lower() == "true"
n_test_raw = int(_raw_test.sum())
_gmv0 = pd.to_numeric(orders["gmv"], errors="coerce")
_disc0 = pd.to_numeric(orders["discount"], errors="coerce")
_disc_gt = (_disc0 > _gmv0) & (_gmv0 > 0)   # positive-GMV rows only; negative-GMV
                                            # refund rows satisfy > trivially and are
                                            # excluded from this diagnostic
disc_gt_gmv_raw = int(_disc_gt.sum())
disc_gt_gmv_test = int((_disc_gt & _raw_test).sum())
city_raw = orders["city"].fillna("")

# ---------------- R5 timestamps ----------------
is_utc = orders["created_at"].str.strip().str.endswith("Z")
n_utc = int(is_utc.sum())
ts = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns, Asia/Kolkata]")
ts.loc[is_utc] = pd.to_datetime(orders.loc[is_utc, "created_at"], utc=True, format="mixed").dt.tz_convert("Asia/Kolkata")
ts.loc[~is_utc] = pd.to_datetime(orders.loc[~is_utc, "created_at"], format="mixed").dt.tz_localize("Asia/Kolkata")
orders["ts_ist"] = ts
log("R5", "Timestamps stamped UTC (Z-suffix, all source_system=legacy_pos); naive timestamps are IST (app)",
    n_utc, "Parsed Z-suffixed stamps as UTC and converted to IST (IST = UTC+5:30); kept naive stamps as IST",
    n_raw, f"{n_utc} rows converted; {n_raw-n_utc} already IST")

# ---------------- R1 exact duplicates ----------------
before = len(orders)
exact_dupes = int(orders.duplicated().sum())
orders = orders.drop_duplicates()
log("R1", "Byte-identical duplicate rows", exact_dupes, "Dropped exact duplicates (kept first occurrence)",
    before, len(orders))

# ---------------- R2 remaining duplicate order_id ----------------
before = len(orders)
dup_groups = orders[orders.duplicated(subset="order_id", keep=False)]
n_groups = dup_groups["order_id"].nunique()
# verify all remaining dup groups share identical business content
chk = dup_groups.groupby("order_id")[["customer_id","store_id","rider_id","status","gmv","discount",
        "delivery_fee","promo_code","promised_minutes","delivered_minutes","is_test"]].nunique(dropna=False)
assert chk.max().max() == 1, "unexpected business-field conflict inside duplicate groups"
# canonical copy: prefer app, then legacy_pos; tie -> first
orders["_pref"] = (orders["source_system"] == "app").astype(int)
orders = orders.sort_values(["order_id","_pref"]).drop_duplicates(subset="order_id", keep="first").drop(columns="_pref")
n_r2 = before - len(orders)
log("R2", f"Same order re-ingested twice via different source systems ({n_groups} order_ids; city spelling and/or timestamp format differ; verified same instant & same business fields)",
    before - len(orders), "Kept one canonical row per order_id (prefer source_system='app'); dropped extra rows",
    before, len(orders))

# ---------------- R3 test orders ----------------
before = len(orders)
test_mask = orders["is_test"].astype(str).str.lower() == "true"
n_test = int(test_mask.sum())
assert orders.loc[test_mask, "customer_id"].isin(set(customers["customer_id"])).sum() == 0
orders = orders[~test_mask]
log("R3", f"Test orders (is_test=True, order_id prefixed 'T', customer_id absent from customers dim) - "
          f"{n_test_raw} in the raw file; {n_test_raw - n_test} were already removed by R1-R2 dedup",
    n_test, "Dropped all remaining test-order rows", before, len(orders))

# ---------------- R4 city normalisation ----------------
ALIAS = {"bengaluru":"Bengaluru","bangalore":"Bengaluru","blr":"Bengaluru",
         "mumbai":"Mumbai","bombay":"Mumbai",
         "gurugram":"Gurugram","gurgaon":"Gurugram",
         "hyderabad":"Hyderabad","hyd":"Hyderabad"}
raw_city = orders["city"].fillna("")
canon = raw_city.str.strip().str.lower().map(ALIAS)
n_bad = int((canon != raw_city).sum() + canon.isna().sum())
orders["city_clean"] = canon
assert orders["city_clean"].notna().all(), "unmapped city spelling found"
# cross-check vs store dim
orders = orders.merge(stores[["store_id","city","night_enabled"]].rename(
        columns={"city":"store_city","night_enabled":"store_night_enabled"}), on="store_id", how="left")
mismatch = int((orders["city_clean"] != orders["store_city"]).sum())
assert mismatch == 0, f"{mismatch} rows still mismatch store city"
orders = orders.drop(columns=["city"]).rename(columns={"city_clean":"city"})
canon_raw = city_raw.str.strip().str.lower().map(ALIAS)
n_city_raw = int((canon_raw != city_raw).sum() + canon_raw.isna().sum())
n_spellings = int(city_raw.nunique())
log("R4", f"City spelling mess (case, trailing spaces, aliases: 'bangalore','blr','bombay','gurgaon','hyd') - "
          f"{n_spellings} raw spellings across {n_city_raw} rows counted on the raw file before deduplication",
    n_city_raw, "Normalised to 4 canonical cities; verified 100% match with store dimension city",
    n_raw, "0 mismatches after cleaning")

# ---------------- final cleaned order rows ----------------
orders["date_ist"] = orders["ts_ist"].dt.normalize()
orders["hour_ist"] = orders["ts_ist"].dt.hour
orders["is_night"] = orders["hour_ist"] < 4
LAUNCH = pd.Timestamp("2026-09-28 00:00", tz="Asia/Kolkata")
orders["post_launch"] = orders["ts_ist"] >= LAUNCH
orders["week"] = ((orders["date_ist"] - pd.Timestamp("2026-08-03", tz="Asia/Kolkata")).dt.days // 7 + 1)
orders["gmv_n"] = pd.to_numeric(orders["gmv"])
orders["discount_n"] = pd.to_numeric(orders["discount"])
orders["fee_n"] = pd.to_numeric(orders["delivery_fee"])
orders["promised_n"] = pd.to_numeric(orders["promised_minutes"])
orders["delivered_n"] = pd.to_numeric(orders["delivered_minutes"])

# ---------------- R6 refunds ----------------
ref = orders[orders["status"] == "REFUNDED"].copy()
ref["orig_order_id"] = ref["order_id"].str[:-2]
delivered_ids = set(orders.loc[orders["status"] == "DELIVERED", "order_id"])
assert ref["orig_order_id"].isin(delivered_ids).all(), "refund without delivered original"
orig_small = orders.loc[orders["status"] == "DELIVERED", ["order_id", "ts_ist", "gmv_n"]].rename(
    columns={"order_id": "orig_order_id", "ts_ist": "orig_created", "gmv_n": "orig_gmv"})
ref = ref.merge(orig_small, on="orig_order_id", how="left")
ref["refund_amount"] = -ref["gmv_n"]
assert (ref["refund_amount"] > 0).all()
assert (ref["refund_amount"] <= ref["orig_gmv"]).all(), "refund larger than original gmv"
assert (ref["ts_ist"] >= ref["orig_created"]).all(), "refund earlier than original order"
ref = ref.drop(columns=["orig_gmv"])
ref = ref[["order_id","orig_order_id","customer_id","store_id","city","ts_ist","refund_amount","orig_created"]]
log("R6", "Refunds stored as separate negative-gmv rows (status REFUNDED, order_id='<orig>-R')",
    len(ref), "Kept as refund ledger; linked each to its delivered original via order_id; refund amount = -gmv; all refunds verified <= original GMV and later than original order",
    len(ref), "linked")

# ---------------- analysis tables ----------------
delivered = orders[orders["status"] == "DELIVERED"].copy()
cancelled = orders[orders["status"] == "CANCELLED"].copy()

# refund aggregation at order level
ref_by_orig = ref.groupby("orig_order_id")["refund_amount"].sum()
delivered["refund_amount"] = delivered["order_id"].map(ref_by_orig).fillna(0.0)

# join experiment group
delivered = delivered.merge(exp[["customer_id","experiment_group"]], on="customer_id", how="left")
assert delivered["experiment_group"].notna().all(), "delivered order without experiment assignment"

# rider cost by hour
rc = rider_cost.set_index("hour")["rider_cost_per_order"].to_dict()
delivered["rider_cost"] = delivered["hour_ist"].map(rc).astype(float)

# net revenue & margin build-up
# HEADLINE DEFINITION (disclosed in report/README/methodology): the 22% goods margin
# is earned on net-of-refund merchandise ->
#   net revenue = 0.22*(GMV - discount - refunds) + delivery fee.
# net_revenue_pre_refund keeps the cost-sheet-literal variant (no reversal) for the
# sensitivity table in the report.
GM = cost_sheet["gross_margin_on_goods"]
PACK = cost_sheet["packaging_cost_per_order"]
delivered["net_revenue_pre_refund"] = GM * (delivered["gmv_n"] - delivered["discount_n"]) + delivered["fee_n"]
delivered["net_revenue"] = delivered["net_revenue_pre_refund"] - GM * delivered["refund_amount"]
delivered["packaging_cost"] = PACK

# night store cost allocation (city level, incl. zero-order store-nights)
night_dates = pd.date_range(LAUNCH, pd.Timestamp("2026-11-22", tz="Asia/Kolkata"), freq="D")
n_nights = len(night_dates)
night_stores = stores[stores["night_enabled"]]
n_night_stores_by_city = night_stores.groupby("city").size().to_dict()
night_store_cost_by_city = {c: n * n_nights * cost_sheet["night_store_cost_per_store_per_night_inr"]
                            for c, n in n_night_stores_by_city.items()}

# ---------------- write duckdb ----------------
con = duckdb.connect(DB)
orders_out = orders.copy()
orders_out["ts_ist"] = orders_out["ts_ist"].astype(str)  # ISO with tz for readability
delivered_out = delivered.copy()
delivered_out["ts_ist"] = delivered_out["ts_ist"].astype(str)
ref_out = ref.copy()
ref_out["ts_ist"] = ref_out["ts_ist"].astype(str)
ref_out["orig_created"] = ref_out["orig_created"].astype(str)

con.register("o", orders_out)
con.register("d", delivered_out)
con.register("r", ref_out)
con.register("c", customers)
con.register("s", stores)
con.register("rd", riders)
con.register("e", exp)
con.register("rc", rider_cost)

con.execute("CREATE TABLE orders_clean AS SELECT * FROM o")
con.execute("CREATE TABLE delivered_clean AS SELECT * FROM d")
con.execute("CREATE TABLE refunds_clean AS SELECT * FROM r")
con.execute("CREATE TABLE customers_dim AS SELECT * FROM c")
con.execute("CREATE TABLE stores_dim AS SELECT * FROM s")
con.execute("CREATE TABLE riders_dim AS SELECT * FROM rd")
con.execute("CREATE TABLE experiment_assignment AS SELECT * FROM e")
con.execute("CREATE TABLE rider_cost_by_hour AS SELECT * FROM rc")
# raw file copy for auditing questions (Q10, Q11)
raw_csv = pd.read_csv(f"{SRC}/orders.csv", dtype=str)
con.register("raw", raw_csv)
con.execute("CREATE TABLE orders_raw AS SELECT * FROM raw")
con.execute("""CREATE TABLE night_store_nights AS
               SELECT s.city, COUNT(*) AS night_stores, {N} AS nights,
                      COUNT(*) * {N} * {C} AS night_store_cost
               FROM stores_dim s WHERE night_enabled GROUP BY s.city""".format(N=n_nights, C=cost_sheet["night_store_cost_per_store_per_night_inr"]))

# summary
summary = dict(
    n_raw=n_raw,
    exact_dupes=exact_dupes,
    dup_extra_rows=before - len(orders) if False else 0,  # replaced below
    n_test=n_test,
    n_utc=n_utc,
    n_nights=n_nights,
    night_store_cost_by_city=night_store_cost_by_city,
    delivered_clean=len(delivered),
    refund_rows=len(ref),
    cancelled_clean=len(cancelled),
    rows_after_clean=len(orders_out),
    city_mix_delivered=delivered["city"].value_counts().to_dict(),
    night_orders_post=len(delivered[delivered.is_night & delivered.post_launch]),
    day_orders_post=len(delivered[~delivered.is_night & delivered.post_launch]),
    night_orders_pre=len(delivered[delivered.is_night & ~delivered.post_launch]),
    discount_gt_gmv_raw=disc_gt_gmv_raw,
    discount_gt_gmv_all_test=bool(disc_gt_gmv_raw == disc_gt_gmv_test),
    discount_gt_gmv_delivered=int((delivered["discount_n"] > delivered["gmv_n"]).sum()),
)
summary["dup_extra_rows"] = exact_dupes + n_r2  # 1,133 exact + 2,569 re-ingested copies
# night store allocation check: store-nights with zero night orders
night_orders_by_store_date = delivered[delivered.is_night & delivered.post_launch].groupby(["store_id","date_ist"]).size()
all_store_nights = len(night_stores) * n_nights
zero_order_store_nights = all_store_nights - len(night_orders_by_store_date)
summary["all_store_nights"] = int(all_store_nights)
summary["store_nights_with_orders"] = int(len(night_orders_by_store_date))
summary["zero_order_store_nights"] = int(zero_order_store_nights)

json.dump(dict(dq_log=dq, summary=summary), open(f"{WORK}/dq_log.json","w"), indent=2, default=str)
print(json.dumps(summary, indent=2, default=str))
print("\n--- DQ LOG ---")
for e in dq:
    print(f"[{e['step']}] {e['issue'][:80]} | rows: {e['rows_affected']} | {e['action'][:70]} | {e['before']} -> {e['after']}")
print("\nDuckDB saved:", DB)
