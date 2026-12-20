"""
Does a correction that knows the day type (and time of day) beat a single offset?

Models (each fit on all other days, tested on the held-out day = leave-one-day-out):
  raw      : the feed as published
  M1_global: one median offset per horizon bin                (the earlier test)
  M2_day   : offset per (service type, horizon bin)            weekday vs Sat/Sun/holiday
  M3_hour  : offset per (service type, horizon bin, hour band) falls back to M2 if thin

Service type comes from the timetable's service_id (Weekday vs SatSun), so holidays
that run a Sunday schedule (e.g. Thanksgiving, Oct 12) are labelled correctly.

No look-ahead: corrections are keyed on the PREDICTED horizon (pred_time - fetched_at)
and the hour the prediction was made, both known at prediction time. Results are
reported by the DISPLAYED horizon (pred_time - fetched_at); HORIZON=true for the true one.

Usage:  python day_type_test.py
"""
import numpy as np
import pandas as pd

pd.set_option("display.width", 200)
SCORED = "drt_data/scored_vs_vehicle_positions.csv"
SCHED = "drt_data/schedule.csv"
BINS = [0, 5, 10, 20, 30]
KEY_BINS = [-np.inf, 5, 10, 20, np.inf]          # predicted-horizon bins (open ends)
HOUR_BANDS = [0, 9, 12, 15, 19, 24]
HOUR_LABELS = ["<9", "9-12", "12-15", "15-19", "19+"]
MIN_N = 500                                       # min rows for an M3 cell
N_BOOT = 2000
TZ = "America/Toronto"
rng = np.random.default_rng(42)

cols = ["fetched_at", "start_date", "trip_id", "pred_time", "actual", "horizon_min", "feed_err"]
m = pd.read_csv(SCORED, usecols=cols, dtype={"start_date": str, "trip_id": str})
svc = pd.read_csv(SCHED, usecols=["trip_id", "service_id"], dtype=str).drop_duplicates("trip_id")
m = m.merge(svc, on="trip_id", how="left")
m["service"] = np.where(m.service_id.str.startswith("Weekday"), "weekday", "sat_sun_hol")
# Prediction range = the time shown in the app (pred_time - fetched_at), as used
# throughout the report. HORIZON=true groups by true time to arrival instead.
import os as _os
if _os.environ.get("HORIZON", "displayed") != "true":
    m["horizon_min"] = (m.pred_time - m.fetched_at) / 60
m["bin"] = pd.cut(m.horizon_min, BINS)                                   # for reporting
m["kbin"] = pd.cut((m.pred_time - m.fetched_at) / 60, KEY_BINS).astype(str)  # for fitting
hour = pd.to_datetime(m.fetched_at, unit="s", utc=True).dt.tz_convert(TZ).dt.hour
m["hband"] = pd.cut(hour, HOUR_BANDS, right=False, labels=HOUR_LABELS).astype(str)
m["trip_key"] = m.start_date + "_" + m.trip_id
m = m[m.bin.notna()].copy()

days = m.groupby("start_date").service.first()
print("Days by service type:")
print(days.reset_index().assign(dow=lambda d: pd.to_datetime(d.start_date).dt.day_name())
      .to_string(index=False))

MODELS = {"M1_global": ["kbin"],
          "M2_day": ["service", "kbin"],
          "M3_hour": ["service", "kbin", "hband"]}


def fit_apply(train, test):
    out = test[["start_date", "service", "bin", "trip_key", "feed_err"]].copy()
    prev = None
    for name, keys in MODELS.items():
        g = train.groupby(keys).feed_err.agg(["median", "size"])
        if name == "M3_hour":
            g = g[g["size"] >= MIN_N]
        off = test[keys].merge(g["median"].rename("off").reset_index(), on=keys, how="left")["off"]
        off = off.to_numpy()
        if prev is not None:                      # fall back to the coarser model
            off = np.where(np.isnan(off), prev, off)
        off = np.nan_to_num(off)                  # no info at all -> no correction
        out[name] = test.feed_err.to_numpy() - off
        prev = off
    return out


parts = [fit_apply(m[m.start_date != d], m[m.start_date == d]) for d in days.index]
cv = pd.concat(parts)
names = ["feed_err"] + list(MODELS)


def mae_table(df, by):
    g = df.groupby(by, observed=True)
    t = pd.DataFrame({"days": g.start_date.nunique(), "trips": g.trip_key.nunique()})
    for n in names:
        t[("raw" if n == "feed_err" else n) + "_MAE"] = g[n].apply(lambda s: s.abs().mean())
    for n in names:
        t[("raw" if n == "feed_err" else n) + "_>2min%"] = g[n].apply(lambda s: (s.abs() > 120).mean() * 100)
    return t.round(1)


print("\n=== MAE (s) and % of predictions off by >2 min, by service type and true horizon ===")
print(mae_table(cv, ["service", "bin"]).to_string())

last = cv["bin"].cat.categories[-1]
print("\n=== 20-30 min, MAE (s) by held-out day ===")
d = cv[cv["bin"] == last]
t = d.groupby(["start_date", "service"]).agg(
    trips=("trip_key", "nunique"),
    raw=("feed_err", lambda s: s.abs().mean()),
    **{k: (k, lambda s: s.abs().mean()) for k in MODELS})
for k in MODELS:
    t[k + "_%"] = (t[k] / t.raw - 1) * 100
print(t.round(1).to_string())


def boot(df, a, b):
    """95% CI of MAE(a) - MAE(b) in seconds, resampling whole trips (+ = b better)."""
    p = df.assign(ea=df[a].abs(), eb=df[b].abs()).groupby("trip_key").agg(
        n=("ea", "size"), sa=("ea", "sum"), sb=("eb", "sum"))
    n, sa, sb, k = p.n.to_numpy(), p.sa.to_numpy(), p.sb.to_numpy(), len(p)
    r = np.empty(N_BOOT)
    for i in range(N_BOOT):
        j = rng.integers(0, k, k)
        r[i] = (sa[j].sum() - sb[j].sum()) / n[j].sum()
    return np.percentile(r, [2.5, 50, 97.5])


print("\n=== 20-30 min: MAE reduction (s), 95% CI from trip bootstrap ===")
for s in ["weekday", "sat_sun_hol"]:
    ds = d[d.service == s]
    for a, b in [("feed_err", "M1_global"), ("feed_err", "M2_day"),
                 ("M1_global", "M2_day"), ("M2_day", "M3_hour")]:
        lo, mid, hi = boot(ds, a, b)
        print(f"{s:12s} {a:>9s} -> {b:9s}: {mid:6.1f} s  (CI {lo:6.1f} to {hi:6.1f})")
print("\nNote: the trip bootstrap captures trip-to-trip variation, not day-to-day;"
      "\nthe per-day table above is the check across days.")
