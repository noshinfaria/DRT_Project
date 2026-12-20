"""
Option A estimate: what if route 302's schedule were retimed from observed running times?

This is a COUNTERFACTUAL ESTIMATE built from real logged data, not a measurement.
State it that way in the report.

Method (leave-one-day-out, like the other tests):
  1. On the training days, compute the median observed lateness (actual - scheduled)
     per (service type, direction, stop_sequence, scheduled-hour band). Thin cells
     fall back to (service, direction, hour band), then (service, hour band).
  2. Retimed schedule on the held-out day = original schedule + that median.
     Everything used is known in advance (the scheduled hour, not the actual one).
  3. Effects measured on the held-out day:
     a) the timetable itself: on-time %, MAE, % off by >2 min (riders who use the
        printed/static schedule or trip planners without real-time data);
     b) feed predictions: only the ones that simply ECHO the schedule are changed
        (pred == schedule -> pred = retimed schedule). Predictions the feed already
        adjusted are left as they are. This is an assumption: how DRT's prediction
        engine would react to a new schedule is unknown, so treat (b) as a
        conservative estimate.

Limitations: real retiming must respect headways, layovers, blocks and driver
schedules, so it cannot shift every stop time freely; this is an upper bound for
the timetable effect and a lower bound for the feed effect (echo rows only).

Usage:  python option_a_test.py
"""
import numpy as np
import pandas as pd

pd.set_option("display.width", 200)
SCORED = "drt_data/scored_vs_vehicle_positions.csv"
SCHED = "drt_data/schedule.csv"
BINS = [0, 5, 10, 20, 30]
HOUR_BANDS = [0, 9, 12, 15, 19, 30]          # GTFS hours can exceed 24
HOUR_LABELS = ["<9", "9-12", "12-15", "15-19", "19+"]
MIN_N = 20                                    # min stop visits for a cell
import sys
# Lateness quantile to retime to. 0.25 (default) keeps buses rarely early; the
# median (0.5) centres the schedule but makes ~half of buses "early", which drops
# on-time % in the asymmetric -1/+5 min window. Tested: 0.5, 0.25, 0.15.
Q = float(sys.argv[1]) if len(sys.argv) > 1 else 0.25
print(f"Retiming to the {Q:.0%} quantile of observed lateness")

cols = ["fetched_at", "pred_time", "start_date", "trip_id", "stop_sequence", "actual", "sched_epoch", "arrival_time",
        "horizon_min", "feed_err", "sched_err", "echo"]
m = pd.read_csv(SCORED, usecols=cols, dtype={"start_date": str, "trip_id": str,
                                             "arrival_time": str})
s = pd.read_csv(SCHED, usecols=["trip_id", "service_id", "direction_id"], dtype=str)
m = m.merge(s.drop_duplicates("trip_id"), on="trip_id", how="left")
m["service"] = np.where(m.service_id.str.startswith("Weekday"), "weekday", "sat_sun_hol")
m["hband"] = pd.cut(m.arrival_time.str.split(":").str[0].astype(int), HOUR_BANDS,
                    right=False, labels=HOUR_LABELS).astype(str)
# Prediction range = the time shown in the app (pred_time - fetched_at), as used
# throughout the report. HORIZON=true groups by true time to arrival instead.
import os as _os
if _os.environ.get("HORIZON", "displayed") != "true":
    m["horizon_min"] = (m.pred_time - m.fetched_at) / 60
m["bin"] = pd.cut(m.horizon_min, BINS)
m["trip_key"] = m.start_date + "_" + m.trip_id
m = m[m.bin.notna()].copy()

# one row per stop visit (for the timetable metrics and for fitting)
VKEY = ["start_date", "trip_id", "stop_sequence"]
visits = m.drop_duplicates(VKEY).copy()
visits["delay"] = visits.actual - visits.sched_epoch

LEVELS = [["service", "direction_id", "stop_sequence", "hband"],
          ["service", "direction_id", "hband"],
          ["service", "hband"]]


def retime_offsets(train_visits, test_rows):
    """Quantile Q of lateness from training days, looked up for each test row (seconds)."""
    off = pd.Series(np.nan, index=test_rows.index)
    for keys in LEVELS:
        g = train_visits.groupby(keys).delay.agg(q=lambda x: x.quantile(Q), size="size")
        g = g[g["size"] >= MIN_N]["q"].rename("o").reset_index()
        o = test_rows[keys].merge(g, on=keys, how="left")["o"].to_numpy()
        off = off.fillna(pd.Series(o, index=test_rows.index))
    return off.fillna(0.0)


vparts, mparts = [], []
for d in sorted(m.start_date.unique()):
    tr = visits[visits.start_date != d]
    tv = visits[visits.start_date == d].copy()
    tv["new_delay"] = tv.delay - retime_offsets(tr, tv)
    vparts.append(tv)
    tm = m[m.start_date == d].copy()
    o = retime_offsets(tr, tm)
    tm["new_sched_err"] = tm.sched_err + o
    tm["new_feed_err"] = np.where(tm.echo, tm.sched_err + o, tm.feed_err)
    mparts.append(tm)
V, M = pd.concat(vparts), pd.concat(mparts)


def ontime(x):
    return x.between(-60, 300).mean() * 100


print("=== (a) The timetable itself, per stop visit (held-out days) ===")
g = V.groupby("service")
print(pd.DataFrame({
    "days": g.start_date.nunique(), "visits": g.size(),
    "on_time%_now": g.delay.apply(ontime), "on_time%_retimed": g.new_delay.apply(ontime),
    "early>1min%_now": g.delay.apply(lambda x: (x < -60).mean() * 100),
    "early>1min%_retimed": g.new_delay.apply(lambda x: (x < -60).mean() * 100),
    "median_late_min_now": g.delay.median() / 60,
    "median_late_min_retimed": g.new_delay.median() / 60,
    "MAE_s_now": g.delay.apply(lambda x: x.abs().mean()),
    "MAE_s_retimed": g.new_delay.apply(lambda x: x.abs().mean()),
}).round(1).to_string())

print("\n=== (b) Feed predictions: share that echo the schedule, and MAE (s) ===")
g = M.groupby(["service", "bin"], observed=True)
t = pd.DataFrame({
    "echo%": g.echo.mean() * 100,
    "feed_MAE_now": g.feed_err.apply(lambda x: x.abs().mean()),
    "feed_MAE_retimed": g.new_feed_err.apply(lambda x: x.abs().mean()),
    "feed_>2min%_now": g.feed_err.apply(lambda x: (x.abs() > 120).mean() * 100),
    "feed_>2min%_retimed": g.new_feed_err.apply(lambda x: (x.abs() > 120).mean() * 100),
    "timetable_MAE_now": g.sched_err.apply(lambda x: x.abs().mean()),
    "timetable_MAE_retimed": g.new_sched_err.apply(lambda x: x.abs().mean()),
})
t["feed_change%"] = (t.feed_MAE_retimed / t.feed_MAE_now - 1) * 100
print(t.round(1).to_string())

print("\n=== (b) 20-30 min feed MAE (s) by held-out day ===")
last = M["bin"].cat.categories[-1]
d = M[M["bin"] == last]
t = d.groupby(["start_date", "service"]).agg(
    echo_pct=("echo", lambda x: x.mean() * 100),
    now=("feed_err", lambda x: x.abs().mean()),
    retimed=("new_feed_err", lambda x: x.abs().mean()))
t["change%"] = (t.retimed / t.now - 1) * 100
print(t.round(1).to_string())
