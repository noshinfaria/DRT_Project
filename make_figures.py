"""
Report/video figures for the route 302 analysis. Writes PNGs (300 dpi) and the
numbers behind each figure (CSV) to figures/.

Recomputes, leave-one-day-out on all logged days:
  Option A: schedule retimed to the 25th percentile of observed lateness
            (only predictions that echo the schedule change) -- see option_a_test.py
  Option B: day-type correction (M2, keyed on predicted horizon) -- see day_type_test.py

Usage:  python make_figures.py
"""
import os
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SCORED, SCHED, OUT = "drt_data/scored_vs_vehicle_positions.csv", "drt_data/schedule.csv", "figures"
BINS, LABELS = [0, 5, 10, 20, 30], ["0–5", "5–10", "10–20", "20–30"]
KEY_BINS = [-np.inf, 5, 10, 20, np.inf]
HB, HL = [0, 9, 12, 15, 19, 30], ["<9", "9-12", "12-15", "15-19", "19+"]
TZ, Q = "America/Toronto", 0.25
# reference palette (validated): blue, orange, aqua; inks and rules
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID, AXIS, GRAY = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#9c9c9c"
SVC = {"weekday": "Weekdays", "sat_sun_hol": "Sat / Sun / holiday"}
os.makedirs(OUT, exist_ok=True)

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": AXIS,
    "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.axisbelow": True, "figure.facecolor": "white", "axes.facecolor": "white",
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlecolor": INK,
    "axes.titlelocation": "left", "legend.frameon": False,
})
SOURCE = "Data: DRT GTFS Realtime, route 302, 13 days (Sep 30 – Nov 8, 2026), 652 trips."

# ------------------------------------------------------------------ data ---
cols = ["fetched_at", "start_date", "trip_id", "stop_sequence", "pred_time", "actual",
        "sched_epoch", "arrival_time", "horizon_min", "feed_err", "sched_err", "echo"]
m = pd.read_csv(SCORED, usecols=cols, dtype={"start_date": str, "trip_id": str,
                                             "arrival_time": str})
s = pd.read_csv(SCHED, usecols=["trip_id", "service_id", "direction_id"], dtype=str)
m = m.merge(s.drop_duplicates("trip_id"), on="trip_id", how="left")
m["service"] = np.where(m.service_id.str.startswith("Weekday"), "weekday", "sat_sun_hol")
# Prediction range = the time shown in the app (pred_time - fetched_at), as used
# throughout the report. HORIZON=true groups by true time to arrival instead.
import os as _os
if _os.environ.get("HORIZON", "displayed") != "true":
    m["horizon_min"] = (m.pred_time - m.fetched_at) / 60
m["bin"] = pd.cut(m.horizon_min, BINS, labels=LABELS)
m = m[m.bin.notna()].copy()
m["kbin"] = pd.cut((m.pred_time - m.fetched_at) / 60, KEY_BINS).astype(str)
m["hband"] = pd.cut(m.arrival_time.str.split(":").str[0].astype(int), HB,
                    right=False, labels=HL).astype(str)
VKEY = ["start_date", "trip_id", "stop_sequence"]
LEVELS = [["service", "direction_id", "stop_sequence", "hband"],
          ["service", "direction_id", "hband"], ["service", "hband"]]


def a_offsets(train_v, rows):
    off = pd.Series(np.nan, index=rows.index)
    for k in LEVELS:
        g = train_v.groupby(k).delay.agg(o=lambda x: x.quantile(Q), n="size")
        g = g[g.n >= 20]["o"].reset_index()
        off = off.fillna(pd.Series(rows[k].merge(g, on=k, how="left")["o"].to_numpy(),
                                   index=rows.index))
    return off.fillna(0.0)


parts = []
for d in sorted(m.start_date.unique()):
    tr, te = m[m.start_date != d], m[m.start_date == d].copy()
    b = tr.groupby(["service", "kbin"]).feed_err.median().rename("b").reset_index()
    te["B_err"] = te.feed_err - te[["service", "kbin"]].merge(
        b, on=["service", "kbin"], how="left")["b"].fillna(0).to_numpy()
    tv = tr.drop_duplicates(VKEY).assign(delay=lambda x: x.actual - x.sched_epoch)
    te["A_err"] = np.where(te.echo, te.sched_err + a_offsets(tv, te), te.feed_err)
    parts.append(te)
cv = pd.concat(parts)
mae = lambda x: x.abs().mean()


def save(fig, name, table):
    fig.savefig(f"{OUT}/{name}.png", dpi=300, bbox_inches="tight")
    table.to_csv(f"{OUT}/{name}.csv")
    plt.close(fig)
    print(f"{OUT}/{name}.png")
    print(table.round(1).to_string(), "\n")


def bar_labels(ax, bars, fmt):
    for r in bars:
        h = r.get_height()
        ax.annotate(fmt(h), (r.get_x() + r.get_width() / 2, h), ha="center",
                    va="bottom" if h >= 0 else "top", xytext=(0, 2 if h >= 0 else -2),
                    textcoords="offset points", fontsize=8, color=INK)


# ---- Fig 1: feed vs timetable error by prediction range ----
t1 = m.groupby("bin", observed=True).agg(feed=("feed_err", mae), timetable=("sched_err", mae))
fig, ax = plt.subplots(figsize=(7, 3.8))
x, w = np.arange(len(t1)), 0.38
b1 = ax.bar(x - w / 2 - 0.01, t1.feed, w, color=BLUE, label="Real-time feed")
b2 = ax.bar(x + w / 2 + 0.01, t1.timetable, w, color=ORANGE, label="Timetable only")
bar_labels(ax, list(b1) + list(b2), lambda v: f"{v:.0f}")
ax.set_xticks(x, [f"{l} min" for l in LABELS])
ax.set_xlabel("Prediction range: minutes ahead shown in the app")
ax.set_ylabel("Mean absolute error (seconds)")
ax.set_title("The feed beats the timetable, but its error grows with range")
ax.set_ylim(0, 370)
ax.legend(loc="upper left", ncol=2)
fig.text(0, -0.04, SOURCE, fontsize=7.5, color=INK2)
save(fig, "fig1_feed_vs_timetable", t1)

# ---- Fig 2: Option A vs B, % change in feed error, by day type and range ----
g = cv.groupby(["service", "bin"], observed=True)
t2 = pd.DataFrame({"raw": g.feed_err.apply(mae), "A": g.A_err.apply(mae), "B": g.B_err.apply(mae)})
t2["A_%"] = (t2.A / t2.raw - 1) * 100
t2["B_%"] = (t2.B / t2.raw - 1) * 100
fig, axs = plt.subplots(1, 2, figsize=(9, 3.8), sharey=True)
for ax, sv in zip(axs, ["weekday", "sat_sun_hol"]):
    d = t2.loc[sv]
    x = np.arange(len(d))
    ba = ax.bar(x - w / 2 - 0.01, d["A_%"], w, color=BLUE, label="A: retime schedule")
    bb = ax.bar(x + w / 2 + 0.01, d["B_%"], w, color=ORANGE, label="B: day-type correction")
    bar_labels(ax, list(ba) + list(bb), lambda v: f"{v:+.1f}")
    ax.axhline(0, color=AXIS, lw=1)
    ax.set_xticks(x, LABELS)
    ax.set_title(SVC[sv])
    ax.set_xlabel("Prediction range: minutes ahead shown in the app")
axs[0].set_ylabel("Change in feed error vs today (%)\n(below 0 = better)")
axs[0].legend(loc="lower left")
ylo, yhi = axs[0].get_ylim()
axs[0].set_ylim(ylo - 1.5, yhi + 1.5)
fig.suptitle("Option B leads on weekdays at 10–30 min; Option A gives smaller gains on both day types",
             x=0.0, ha="left", fontsize=12, fontweight="bold", color=INK, y=1.03)
fig.text(0, -0.05, SOURCE + " Each day tested with corrections fitted on the other days. "
         "A is an estimate (schedule-echo predictions only).", fontsize=7.5, color=INK2)
save(fig, "fig2_option_A_vs_B", t2)

# ---- Fig 3: per held-out day, 20-30 min ----
d = cv[cv.bin == "20–30"]
t3 = d.groupby(["start_date", "service"]).agg(raw=("feed_err", mae), A=("A_err", mae), B=("B_err", mae))
t3["A_%"], t3["B_%"] = (t3.A / t3.raw - 1) * 100, (t3.B / t3.raw - 1) * 100
t3 = t3.reset_index().sort_values(["service", "start_date"], ascending=[False, True])
lab = [pd.to_datetime(r).strftime("%a %b %d") for r in t3.start_date]
fig, ax = plt.subplots(figsize=(7, 5))
y = np.arange(len(t3))[::-1]
ax.grid(axis="x", color=GRID); ax.grid(axis="y", visible=False)
ax.axvline(0, color=AXIS, lw=1)
for yi, a, b in zip(y, t3["A_%"], t3["B_%"]):
    ax.plot([a, b], [yi, yi], color=GRID, lw=2, zorder=1)
ax.scatter(t3["A_%"], y + 0.12, s=55, color=BLUE, edgecolor="white", lw=1.5, zorder=3, label="A: retime schedule")
ax.scatter(t3["B_%"], y - 0.12, s=55, color=ORANGE, edgecolor="white", lw=1.5, marker="D", zorder=3,
           label="B: day-type correction")
ax.set_yticks(y, lab)
nwk = (t3.service == "weekday").sum()
ax.axhline(y[nwk - 1] - 0.5, color=AXIS, lw=0.8, ls="--")
ax.set_ylim(y[-1] - 0.7, y[0] + 1.1)
ax.text(ax.get_xlim()[0] + 0.3, y[0] + 0.6, "Weekdays", ha="left", fontsize=8.5, color=INK2)
ax.text(ax.get_xlim()[0] + 0.3, y[nwk] + 0.6, "Sat / Sun / holiday", ha="left", fontsize=8.5, color=INK2)
ax.set_xlabel("Change in 20–30 min feed error on that day (%, left = better)")
ax.set_title("Day by day: B is stronger on weekdays, A also helps on most weekend days")
ax.legend(loc="lower left", bbox_to_anchor=(0, -0.28), ncol=2)
fig.text(0, -0.16, "Oct 12 = Thanksgiving (Sunday schedule). " + SOURCE, fontsize=7.5, color=INK2)
save(fig, "fig3_per_day", t3.set_index("start_date"))

# ---- Fig 4: median lateness vs timetable by hour ----
v = m.drop_duplicates(VKEY).copy()
v["hour"] = pd.to_datetime(v.actual, unit="s", utc=True).dt.tz_convert(TZ).dt.hour
v["late"] = (v.actual - v.sched_epoch) / 60
t4 = v.groupby(["service", "hour"]).late.agg(["median", "size"]).reset_index()
t4 = t4[t4["size"] >= 100]
fig, ax = plt.subplots(figsize=(7, 3.8))
for sv, c, mk, dx, ha in [("weekday", BLUE, "o", 8, "left"), ("sat_sun_hol", ORANGE, "D", -8, "right")]:
    d = t4[t4.service == sv]
    ax.plot(d.hour, d["median"], color=c, lw=2, marker=mk, ms=6, mec="white", mew=1.2)
    r = d.iloc[d["median"].argmax()]
    ax.annotate(f"{SVC[sv]}: peak {r['median']:.1f} min", (r.hour, r["median"]),
                xytext=(dx, 8), textcoords="offset points", ha=ha, fontsize=8.5, color=INK)
ax.set_xticks(range(8, 24), [f"{h}:00" if h % 2 == 0 else "" for h in range(8, 24)])
ax.set_xlabel("Hour of day (arrival)")
ax.set_ylabel("Median minutes behind timetable")
ax.set_ylim(0, 7.5)
ax.set_title("Buses fall further behind through the afternoon")
ax.legend([SVC["weekday"], SVC["sat_sun_hol"]], loc="upper left")
fig.text(0, -0.04, SOURCE + " Hours with fewer than 100 stop visits omitted.", fontsize=7.5, color=INK2)
save(fig, "fig4_lateness_by_hour", t4.set_index(["service", "hour"]))
