#!/usr/bin/env python3
"""
Decision test: are Durham Region Transit (DRT) real-time predictions for
route 302 accurate?

Usage
-----
  pip install gtfs-realtime-bindings pandas requests

  python drt302.py log --hours 96        # collect data (leave running, laptop awake)
  python drt302.py analyze               # quick summary (uses last-prediction proxy)
  python drt302.py score                 # better: scores against vehicle positions

Data: DRT's open GTFS + GTFS-Realtime feeds. Read the Durham open data licence
before using the data in your report, and cite it.

How "actual" arrival is estimated
---------------------------------
`score` (used for the report): actual arrival at each stop is estimated from
logged vehicle positions -- the first STOPPED_AT observation at the stop, else
the midpoint of the two polls bracketing the bus passing it (kept only if they
are <= 120 s apart; mean gap is reported as timing uncertainty).
`analyze` (older, rough): uses the last prediction before arrival as a proxy.

Schedules: older logged days need their own timetable version. Import archived
GTFS from the Mobility Database (feed mdb-726):
  python drt302.py import-schedule drt_data/gtfs_archive/<file>.zip
"""
import argparse
import io
import os
import sys
import time
import zipfile

import numpy as np
import pandas as pd
import requests
from google.transit import gtfs_realtime_pb2

STATIC_URL = "https://maps.durham.ca/OpenDataGTFS/GTFS_Durham_TXT.zip"
TU_URL = "https://drtonline.durhamregiontransit.com/gtfsrealtime/TripUpdates"
VP_URL = "https://drtonline.durhamregiontransit.com/gtfsrealtime/VehiclePositions"
ROUTE = "302"
DATA_DIR = "drt_data"
TZ = "America/Toronto"

TU_COLS = ["fetched_at", "start_date", "trip_id", "stop_id",
           "stop_sequence", "pred_time", "delay", "sched_rel"]
VP_COLS = ["fetched_at", "trip_id", "lat", "lon",
           "current_stop_sequence", "current_status"]


# ----------------------------------------------------------------- setup ---
def fetch_static():
    """Download current static GTFS, merge its route-302 schedule, return id sets."""
    r = requests.get(STATIC_URL, timeout=120)
    r.raise_for_status()
    return load_static(zipfile.ZipFile(io.BytesIO(r.content)))


def load_static(z):
    """Extract route-302 schedule from a GTFS zip and MERGE it into schedule.csv.

    DRT trip_ids carry the timetable version (e.g. ..._Timetable_-_2026-09), so
    overwriting schedule.csv with only the current timetable would make older
    logged days unscoreable. Existing rows are kept; new trip_ids are added.
    """
    os.makedirs(DATA_DIR, exist_ok=True)

    def read(name):
        return pd.read_csv(z.open(name), dtype=str)

    routes, trips, st = read("routes.txt"), read("trips.txt"), read("stop_times.txt")
    short = routes["route_short_name"].astype(str).str.strip()
    route_ids = set(routes.loc[short == ROUTE, "route_id"])
    if not route_ids:
        sys.exit(f"Route {ROUTE} not found. Short names available: "
                 f"{sorted(short.dropna().unique())[:60]}")
    trips = trips[trips["route_id"].isin(route_ids)]
    st = st[st["trip_id"].isin(trips["trip_id"])]
    sched = st[["trip_id", "stop_id", "stop_sequence", "arrival_time"]].merge(
        trips[["trip_id", "service_id", "direction_id"]], on="trip_id")
    path = os.path.join(DATA_DIR, "schedule.csv")
    if os.path.exists(path):
        old = pd.read_csv(path, dtype=str)
        sched = pd.concat([old, sched]).drop_duplicates(["trip_id", "stop_sequence"])
    sched.to_csv(path, index=False)
    print(f"Route {ROUTE}: {len(route_ids)} route_id(s), {len(trips)} trips in this "
          f"feed; schedule.csv now has {sched['trip_id'].nunique()} trips.")
    return route_ids, set(trips["trip_id"])


def cmd_import_schedule(args):
    """Merge archived GTFS zips (e.g. from mobilitydatabase.org, mdb-726)."""
    for p in args.zips:
        print(p)
        load_static(zipfile.ZipFile(p))


def sched_epoch(start_date, arrival_time):
    """GTFS time -> epoch. GTFS times count from local noon minus 12 h (DST-safe)."""
    noon = (pd.to_datetime(start_date, format="%Y%m%d") + pd.Timedelta(hours=12)
            ).dt.tz_localize(TZ)
    t = noon - pd.Timedelta(hours=12) + pd.to_timedelta(arrival_time.map(hms_to_sec), unit="s")
    return (t - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds()


def get_feed(url):
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(r.content)
    return feed


def parse_trip_updates(feed, route_ids, trip_ids):
    rows = []
    ts = feed.header.timestamp or int(time.time())
    for e in feed.entity:
        if not e.HasField("trip_update"):
            continue
        tu = e.trip_update
        if tu.trip.route_id not in route_ids and tu.trip.trip_id not in trip_ids:
            continue
        for s in tu.stop_time_update:
            ev = s.arrival if (s.HasField("arrival") and s.arrival.time) else s.departure
            if not ev.time:
                continue
            rows.append([ts, tu.trip.start_date, tu.trip.trip_id, s.stop_id,
                         s.stop_sequence, ev.time, ev.delay, s.schedule_relationship])
    return rows


def parse_vehicle_positions(feed, route_ids, trip_ids):
    rows = []
    ts = feed.header.timestamp or int(time.time())
    for e in feed.entity:
        if not e.HasField("vehicle"):
            continue
        v = e.vehicle
        if v.trip.route_id not in route_ids and v.trip.trip_id not in trip_ids:
            continue
        rows.append([v.timestamp or ts, v.trip.trip_id, v.position.latitude,
                     v.position.longitude, v.current_stop_sequence, v.current_status])
    return rows


def append_rows(path, cols, rows):
    if not rows:
        return
    df = pd.DataFrame(rows, columns=cols)
    df.to_csv(path, mode="a", header=not os.path.exists(path), index=False)


# ------------------------------------------------------------------- log ---
def cmd_log(args):
    route_ids, trip_ids = fetch_static()
    tu_path = os.path.join(DATA_DIR, "trip_updates.csv")
    vp_path = os.path.join(DATA_DIR, "vehicle_positions.csv")
    end = time.time() + args.hours * 3600
    last_tu_ts, n = None, 0
    print(f"Logging every {args.interval}s for {args.hours}h. Ctrl+C to stop early.")
    while time.time() < end:
        try:
            feed = get_feed(TU_URL)
            if feed.header.timestamp != last_tu_ts:  # skip duplicate snapshots
                last_tu_ts = feed.header.timestamp
                append_rows(tu_path, TU_COLS, parse_trip_updates(feed, route_ids, trip_ids))
            append_rows(vp_path, VP_COLS,
                        parse_vehicle_positions(get_feed(VP_URL), route_ids, trip_ids))
            n += 1
            if n % 20 == 0:
                print(time.strftime("%Y-%m-%d %H:%M:%S"), f"- {n} polls done")
        except Exception as ex:  # keep going through network hiccups
            print("warning:", ex)
        time.sleep(args.interval)
    print("Done.")


# --------------------------------------------------------------- analyze ---
def hms_to_sec(s):
    h, m, sec = (int(x) for x in str(s).split(":"))
    return h * 3600 + m * 60 + sec


def build_estimates(tu):
    """Return every prediction row with horizon, error vs. proxy actual."""
    key = ["start_date", "trip_id", "stop_id"]
    tu = tu.sort_values("fetched_at")
    last = tu.groupby(key).tail(1)
    # keep visits whose final prediction was made 0-3 min before arrival
    last = last[(last["pred_time"] - last["fetched_at"]).between(0, 180)]
    actual = last[key + ["pred_time"]].rename(columns={"pred_time": "actual_est"})
    m = tu.merge(actual, on=key)
    m["horizon_min"] = (m["pred_time"] - m["fetched_at"]) / 60
    m["err_s"] = m["pred_time"] - m["actual_est"]
    return m, actual


def cmd_analyze(_):
    tu_path = os.path.join(DATA_DIR, "trip_updates.csv")
    sch_path = os.path.join(DATA_DIR, "schedule.csv")
    if not (os.path.exists(tu_path) and os.path.exists(sch_path)):
        sys.exit("No data yet. Run:  python drt302.py log --hours 96")
    tu = pd.read_csv(tu_path, dtype={"start_date": str, "trip_id": str, "stop_id": str})
    sch = pd.read_csv(sch_path, dtype=str)
    if tu.empty:
        sys.exit("trip_updates.csv is empty: no route-302 predictions were seen. "
                 "That itself is a finding (coverage), but check the times you ran.")

    days = tu["start_date"].nunique()
    trips_seen = tu[["start_date", "trip_id"]].drop_duplicates().shape[0]
    print(f"\n=== Coverage ===\nDays observed: {days}\nTrips with real-time "
          f"predictions: {trips_seen}")
    print("Compare with scheduled trips per day (schedule.csv, filter by service_id / "
          "weekday) to get % of trips with predictions.")

    m, actual = build_estimates(tu)
    if m.empty:
        sys.exit("Not enough complete stop visits yet. Collect more data.")

    print(f"\n=== Prediction error (vs. last-prediction proxy) ===")
    print(f"Stop visits scored: {len(actual)}")
    bins = [1, 5, 10, 20, 30]
    m["horizon_bin"] = pd.cut(m["horizon_min"], bins=bins)
    g = m.dropna(subset=["horizon_bin"]).groupby("horizon_bin", observed=True)["err_s"]
    out = pd.DataFrame({
        "n": g.size(),
        "MAE_s": g.apply(lambda x: x.abs().mean()),
        "median_abs_s": g.apply(lambda x: x.abs().median()),
        "pct_abs_err_gt_120s": g.apply(lambda x: 100 * (x.abs() > 120).mean()),
    }).round(1)
    print(out.to_string())

    # schedule adherence using proxy actuals
    a = actual.merge(sch, on=["trip_id", "stop_id"], how="inner")
    print(f"\n=== Schedule adherence ===")
    if a.empty:
        print("No trip/stop matches between real-time and static data "
              "(trip_id mismatch?). Check IDs manually.")
    else:
        delay = a["actual_est"] - sched_epoch(a["start_date"], a["arrival_time"])
        on_time = delay.between(-60, 300)  # 1 min early to 5 min late (common convention)
        print(f"Matched stop visits: {len(a)}")
        print(f"On time (-1 to +5 min): {100 * on_time.mean():.1f}%")
        print(f"Median delay: {delay.median() / 60:.1f} min; "
              f"90th percentile: {delay.quantile(0.9) / 60:.1f} min")

    out_path = os.path.join(DATA_DIR, "scored_predictions.csv")
    m.to_csv(out_path, index=False)
    print(f"\nDetailed rows saved to {out_path} (use for your own table/figure).")



# ----------------------------------------------------------------- score ---
def vp_truth(vp):
    """Estimate actual arrival time per (trip_id, stop_sequence) from vehicle positions.

    Arrival = first observation with status STOPPED_AT at that stop; otherwise the
    midpoint between the last observation before and the first after the bus passed
    the stop (kept only if those two observations are <= 120 s apart).
    """
    recs = []
    vp = vp.drop_duplicates(["trip_id", "fetched_at"])
    for trip, d in vp.groupby("trip_id"):
        d = d.sort_values("fetched_at")
        run = (d["fetched_at"].diff() > 7200).cumsum()  # same trip_id on another day
        for _, r in d.groupby(run):
            ts = r["fetched_at"].to_numpy()
            seq = r["current_stop_sequence"].to_numpy()
            stt = r["current_status"].to_numpy()
            for n in range(int(seq.min()), int(seq.max()) + 1):
                hit = np.where((seq > n) | ((seq == n) & (stt == 1)))[0]
                if len(hit) == 0:
                    continue
                i = hit[0]
                if seq[i] == n and stt[i] == 1:
                    est, gap = float(ts[i]), 0.0
                elif i > 0:
                    est, gap = (ts[i - 1] + ts[i]) / 2, float(ts[i] - ts[i - 1])
                else:
                    continue
                if gap <= 120:
                    recs.append((trip, n, est, gap))
    return pd.DataFrame(recs, columns=["trip_id", "stop_sequence", "actual", "gap_s"])


def cmd_score(_):
    tu_path = os.path.join(DATA_DIR, "trip_updates.csv")
    vp_path = os.path.join(DATA_DIR, "vehicle_positions.csv")
    sch_path = os.path.join(DATA_DIR, "schedule.csv")
    for pth in (tu_path, vp_path, sch_path):
        if not os.path.exists(pth):
            sys.exit(f"Missing {pth}. Run the logger first.")
    tu = pd.read_csv(tu_path, dtype={"start_date": str, "trip_id": str, "stop_id": str})
    vp = pd.read_csv(vp_path, dtype={"trip_id": str})
    sch = pd.read_csv(sch_path, dtype={"trip_id": str, "stop_id": str, "arrival_time": str})
    sch["stop_sequence"] = sch["stop_sequence"].astype(int)

    truth = vp_truth(vp)
    print(f"Stop visits with estimated actual arrival: {len(truth)} "
          f"(mean timing uncertainty {truth['gap_s'].mean():.0f} s)")
    m = tu.merge(truth, on=["trip_id", "stop_sequence"])
    m["horizon_min"] = (m["actual"] - m["fetched_at"]) / 60
    m = m[(m["horizon_min"] > 0) & (m["horizon_min"] <= 30)]  # also separates days
    missing = m.loc[~m["trip_id"].isin(set(sch["trip_id"])), "start_date"]
    if len(missing):
        print(f"WARNING: {len(missing)} prediction rows on dates "
              f"{sorted(missing.unique())} have no schedule match and are dropped. "
              f"Run: python drt302.py import-schedule <archived GTFS zip>")
    m = m.merge(sch[["trip_id", "stop_sequence", "arrival_time"]],
                on=["trip_id", "stop_sequence"])
    if m.empty:
        sys.exit("No overlap between predictions and observed arrivals yet.")
    m["sched_epoch"] = sched_epoch(m["start_date"], m["arrival_time"])
    m["feed_err"] = m["pred_time"] - m["actual"]      # + = predicted later than actual
    m["sched_err"] = m["sched_epoch"] - m["actual"]   # error if you just trusted the timetable
    m["echo"] = (m["pred_time"] - m["sched_epoch"]).abs() < 1
    m["horizon_bin"] = pd.cut(m["horizon_min"], [0, 5, 10, 20, 30])

    g = m.groupby("horizon_bin", observed=True)
    out = pd.DataFrame({
        "n": g.size(),
        "pct_equal_to_schedule": g["echo"].mean() * 100,
        "feed_MAE_s": g["feed_err"].apply(lambda x: x.abs().mean()),
        "sched_MAE_s": g["sched_err"].apply(lambda x: x.abs().mean()),
        "feed_pct_err>120s": g["feed_err"].apply(lambda x: (x.abs() > 120).mean() * 100),
        "sched_pct_err>120s": g["sched_err"].apply(lambda x: (x.abs() > 120).mean() * 100),
    }).round(1)
    print("\n=== Feed vs. timetable, scored against observed arrivals ===")
    print(out.to_string())

    v = m.drop_duplicates(["trip_id", "stop_sequence", "actual"])
    delay = v["actual"] - v["sched_epoch"]
    print(f"\n=== Observed schedule adherence ({len(v)} stop visits) ===")
    print(f"On time (-1 to +5 min): {100 * delay.between(-60, 300).mean():.1f}%")
    print(f"Median delay {delay.median() / 60:.1f} min; 90th percentile "
          f"{delay.quantile(0.9) / 60:.1f} min")
    path = os.path.join(DATA_DIR, "scored_vs_vehicle_positions.csv")
    m.to_csv(path, index=False)
    print(f"\nRows saved to {path}")

# ------------------------------------------------------------------ main ---
def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    lg = sub.add_parser("log", help="collect real-time data")
    lg.add_argument("--hours", type=float, default=96)
    lg.add_argument("--interval", type=int, default=30, help="seconds between polls")
    lg.set_defaults(fn=cmd_log)
    an = sub.add_parser("analyze", help="summarize collected data")
    an.set_defaults(fn=cmd_analyze)
    sc = sub.add_parser("score", help="score predictions against vehicle positions")
    sc.set_defaults(fn=cmd_score)
    im = sub.add_parser("import-schedule", help="merge archived GTFS zip(s) into schedule.csv")
    im.add_argument("zips", nargs="+")
    im.set_defaults(fn=cmd_import_schedule)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
