"""Data-flow diagram of the route 302 analysis pipeline (report Fig. 3)."""
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

BLUE, ORANGE, INK, INK2, LINE, FILL = "#257de0", "#f47230", "#191919", "#666666", "#9c9c9c", "#f4f4f4"

fig, ax = plt.subplots(figsize=(6.8, 2.9))
ax.set_xlim(-1, 101); ax.set_ylim(-1, 43); ax.axis("off")


def box(x, y, w, h, title, sub, edge=LINE, lw=1.0):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.2",
                                fc=FILL if edge == LINE else "white", ec=edge, lw=lw))
    ax.text(x + w / 2, y + h * 0.66, title, ha="center", va="center", fontsize=7.4,
            fontweight="bold", color=INK)
    ax.text(x + w / 2, y + h * 0.30, sub, ha="center", va="center", fontsize=6.6, color=INK2,
            linespacing=1.15)


def arrow(x0, y0, x1, y1):
    ax.annotate("", (x1, y1), (x0, y0),
                arrowprops=dict(arrowstyle="-|>", color=LINE, lw=1.1, shrinkA=0, shrinkB=0))


# row 1: data pipeline
W, H, Y1 = 22, 12, 30
xs = [0, 26, 52, 78]
row1 = [("DRT live feed", "GTFS-RT predictions\nand vehicle positions"),
        ("Logger", "polled every 30 s\n13 days, 08:00–23:00"),
        ("Arrival estimation", "from vehicle positions\n(±19 s)"),
        ("Scoring", "vs actual arrival and\narchived timetable")]
for x, (t, s) in zip(xs, row1):
    box(x, Y1, W, H, t, s)
for a, b in zip(xs[:-1], xs[1:]):
    arrow(a + W, Y1 + H / 2, b, Y1 + H / 2)

# row 2: options and test
Y2 = 6
box(78, Y2, W, H, "Scored dataset", "27,047 stop visits,\n1.5 M predictions")
arrow(89, Y1, 89, Y2 + H)
box(44, 13, 28, 10.5, "Option A: retime", "timetable set to 25th pct\nof observed lateness", edge=BLUE, lw=1.6)
box(44, 0, 28, 10.5, "Option B: correct", "subtract median error by\nday type × range", edge=ORANGE, lw=1.6)
arrow(78, Y2 + H / 2 + 2, 72, 18)
arrow(78, Y2 + H / 2 - 2, 72, 5)
box(10, Y2, 28, H, "Leave-one-day-out test", "fit on 12 days, test on 1;\ntrip bootstrap for 95% CIs")
arrow(44, 18, 38, Y2 + H / 2 + 2)
arrow(44, 5, 38, Y2 + H / 2 - 2)

fig.savefig("figures/fig0_pipeline.png", dpi=300, bbox_inches="tight", facecolor="white")
print("figures/fig0_pipeline.png")
