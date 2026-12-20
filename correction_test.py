import numpy as np
import pandas as pd

CSV = "drt_data/scored_vs_vehicle_positions.csv"
BINS = [0, 5, 10, 20, 30]
STAT = "median"      # "median" or "mean" for the correction estimate
N_BOOT = 2000
rng = np.random.default_rng(42)

m = pd.read_csv(CSV)
m = m[(m.horizon_min > 0) & (m.horizon_min <= 30)].copy()
m["bin"] = pd.cut(m.horizon_min, BINS)  # TRUE horizon: used only for reporting
# The offset is keyed on the PREDICTED horizon, which is known when the prediction
# is made. (The true horizon needs the actual arrival, which is look-ahead.)
m["kbin"] = pd.cut((m.pred_time - m.fetched_at) / 60,
                   [-np.inf, 5, 10, 20, np.inf]).astype(str)
m["trip_key"] = m.start_date.astype(str) + "_" + m.trip_id.astype(str)

days = sorted(m.start_date.unique())
print("days:", days)


def fit_bias(train):
    """Bias of the feed (seconds, signed) per predicted-horizon bin."""
    return train.groupby("kbin").feed_err.agg(STAT)


def apply_bias(test, bias):
    test = test.copy()
    # corrected prediction = prediction - bias, so error = feed_err - bias
    test["corr_err"] = test.feed_err - test["kbin"].map(bias).fillna(0).astype(float)
    return test


def summarize(df):
    g = df.groupby("bin", observed=True)
    out = pd.DataFrame({
        "n": g.size(),
        "trips": g.trip_key.nunique(),
        "raw_MAE_s": g.feed_err.apply(lambda s: s.abs().mean()),
        "corr_MAE_s": g.corr_err.apply(lambda s: s.abs().mean()),
        "raw_bias_s": g.feed_err.mean(),
        "corr_bias_s": g.corr_err.mean(),
        "raw_pct>120s": g.feed_err.apply(lambda s: (s.abs() > 120).mean() * 100),
        "corr_pct>120s": g.corr_err.apply(lambda s: (s.abs() > 120).mean() * 100),
    })
    out["MAE_change_%"] = (out.corr_MAE_s / out.raw_MAE_s - 1) * 100
    return out.round(1)


def trip_bootstrap(df, bin_label):
    """95% CI for the MAE reduction (s) in one bin, resampling whole trips."""
    d = df[df["bin"] == bin_label].copy()
    d["abs_raw"] = d.feed_err.abs()
    d["abs_corr"] = d.corr_err.abs()
    per_trip = d.groupby("trip_key").agg(
        n=("feed_err", "size"),
        sum_raw=("abs_raw", "sum"),
        sum_corr=("abs_corr", "sum"),
    )
    n = per_trip["n"].to_numpy()
    raw = per_trip["sum_raw"].to_numpy()
    cor = per_trip["sum_corr"].to_numpy()
    k = len(per_trip)
    diffs = np.empty(N_BOOT)
    for i in range(N_BOOT):
        idx = rng.integers(0, k, k)
        diffs[i] = (raw[idx].sum() - cor[idx].sum()) / n[idx].sum()
    return np.percentile(diffs, [2.5, 50, 97.5])


# ---- 1) Main test: train on all days except the last, test on the last ----
train = m[m.start_date != days[-1]]
test = m[m.start_date == days[-1]]
bias = fit_bias(train)
print(f"\nTrain days: {sorted(train.start_date.unique())} | Test day: {days[-1]}")
print(f"Correction ({STAT} signed error per PREDICTED-horizon bin, seconds):")
print(bias.round(1).to_string())

res = apply_bias(test, bias)
print("\n=== Out-of-sample result (test day) ===")
print(summarize(res).to_string())

last_bin = m["bin"].cat.categories[-1]
lo, mid, hi = trip_bootstrap(res, last_bin)
print(f"\n20-30 min MAE reduction on test day: {mid:.1f} s "
      f"(95% CI {lo:.1f} to {hi:.1f}, trip bootstrap, "
      f"{res[res['bin'] == last_bin].trip_key.nunique()} trips)")

# ---- 2) Leave-one-day-out cross-validation (uses every day as a test once) ----
print("\n=== Leave-one-day-out CV (all test days pooled) ===")
parts = []
for d in days:
    b = fit_bias(m[m.start_date != d])
    parts.append(apply_bias(m[m.start_date == d], b))
cv = pd.concat(parts)
print(summarize(cv).to_string())

# ---- 3) Per-day check at 20-30 min ----
print("\n=== 20-30 min bin, MAE by held-out day (leave-one-day-out) ===")
sub = cv[cv["bin"] == last_bin]
print(sub.groupby("start_date").agg(
    n=("feed_err", "size"),
    raw_MAE_s=("feed_err", lambda s: s.abs().mean()),
    corr_MAE_s=("corr_err", lambda s: s.abs().mean()),
).round(1).to_string())