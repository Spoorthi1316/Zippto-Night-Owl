"""Reproduces the timestamp bug described in the report (Section 2.1 and Section 7).

The first pass of the pipeline parsed EVERY created_at stamp as UTC. That is wrong:
only the Z-suffixed stamps (all from source_system = legacy_pos) are UTC; the naive
app stamps are already IST. The wrong parse shifts every app order by +5:30, so
evening orders land inside the 00:00-04:00 IST window and - because the shift also
moves dates - before the 28 Sep launch: tens of thousands of phantom pre-launch
night orders that cannot exist (night delivery started 28 Sep at 16 night-enabled
stores only - any pre-launch night order is by definition a parsing error).

Run:  python cleaning/audit_timezone_bug.py
"""
import os
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("ZIPPTO_DATA", os.path.join(ROOT, "data"))
LAUNCH = pd.Timestamp("2026-09-28 00:00", tz="Asia/Kolkata")

raw = pd.read_csv(os.path.join(SRC, "orders.csv"), dtype=str)
delivered = raw["status"] == "DELIVERED"

# --- WRONG parse (the original bug): every stamp treated as UTC -> IST ---
wrong = pd.to_datetime(raw["created_at"].str.replace(r"Z$", "", regex=True),
                       format="mixed", utc=True).dt.tz_convert("Asia/Kolkata")
phantom = int(((wrong.dt.hour < 4) & (wrong < LAUNCH) & delivered).sum())

# --- CORRECT parse (two bases, as in clean.py R5) ---
is_utc = raw["created_at"].str.strip().str.endswith("Z")
ts = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns, Asia/Kolkata]")
ts.loc[is_utc] = pd.to_datetime(raw.loc[is_utc, "created_at"], utc=True,
                                format="mixed").dt.tz_convert("Asia/Kolkata")
ts.loc[~is_utc] = pd.to_datetime(raw.loc[~is_utc, "created_at"],
                                 format="mixed").dt.tz_localize("Asia/Kolkata")
correct = int(((ts.dt.hour < 4) & (ts < LAUNCH) & delivered).sum())

print(f"WRONG parse (all stamps treated as UTC): {phantom:,} phantom pre-launch night orders")
print(f"CORRECT two-basis parse (Z = UTC, naive = IST): {correct} pre-launch night orders")
if phantom > 0 and correct == 0:
    print("Bug reproduced: the wrong parse fabricates pre-launch night demand; "
          "the correct parse yields exactly zero.")
