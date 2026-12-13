"""Notebook chart for the synthetic SPXW execution example. MPL-2.0."""
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def plot_path(book, trade, signal):
    """Show the first nine minutes. The bid series and stop are in option points."""
    zero = pd.Timestamp(signal.date + " 09:30")
    t0 = signal.accel * 60
    mask = (book.t > trade["opened"]) & (book.t <= t0 + 540)
    elapsed, bid = book.t[mask], book.bid[mask] / 100
    x = zero + pd.to_timedelta(elapsed, unit="s")
    filled = zero + pd.Timedelta(seconds=int(trade["opened"]))
    reached = np.maximum.accumulate(bid >= 2 * trade["entry"])
    stop = np.where(reached, trade["entry"], trade["floor"])
    ink, muted = "#102e42", "#536c7b"
    teal, coral, amber = "#007b70", "#b74734", "#b76608"
    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 10}):
        fig, ax = plt.subplots(figsize=(10.2, 4.65), dpi=120)
        fig.subplots_adjust(left=.072, right=.974, top=.775, bottom=.165)
        fig.text(.033, .914, "After the fill", fontsize=17, weight="bold", color=ink)
        fig.text(.967, .923, "SYNTHETIC   /   SPXW CALL", ha="right",
                 fontsize=9, weight="bold", color=teal)
        fig.text(.033, .85, "Option points   •   Minute-end observations   •   New York time",
                 color=muted, fontsize=10)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#dce6ea", lw=.8)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=8, labelsize=9.6, colors=muted)
        ax.set_ylim(6.3, 22.9)
        ax.set_xlim(zero + pd.Timedelta(seconds=t0 - 12), x[-1] + pd.Timedelta(seconds=15))
        ax.set_yticks([8, 12, 16, 20])
        ax.xaxis.set_major_locator(mdates.MinuteLocator(interval=1))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax.plot(x, bid, color=teal, marker="o", markersize=6, lw=2.5,
                markeredgecolor="white", label="Minute bid")
        ax.step([filled, *x], [trade["floor"], *stop], where="post",
                color=coral, lw=2, linestyle="--", label="Active stop")
        ax.scatter(filled, trade["entry"], c=amber, s=64, marker="D",
                   edgecolor="white", zorder=4, label="Entry ask")
        ax.annotate(f'Fill {trade["entry"]:.2f}', (filled, trade["entry"]),
                    xytext=(0, 13), textcoords="offset points", color=amber, weight="bold")
        ax.annotate(f'Initial stop {trade["floor"]:.2f}', (x[1], trade["floor"]),
                    xytext=(0, -15), textcoords="offset points", color=coral, ha="center")
        check = int(np.searchsorted(elapsed, t0 + 300))
        ax.annotate(f"5 min check  {bid[check]:.2f}", (x[check], bid[check]),
                    xytext=(-6, 40), textcoords="offset points", color=ink,
                    ha="right", arrowprops={"arrowstyle": "-", "color": muted})
        if reached.any():
            i = int(reached.argmax())
            ax.annotate(f'Bid ≥ 2× entry   •   {bid[i]:.2f}', (x[i], bid[i]),
                        xytext=(-14, -3), textcoords="offset points",
                        fontsize=10, weight="bold", color=teal, ha="right")
            ax.annotate(f'Stop → {stop[i]:.2f}', (x[-1], stop[-1]),
                        xytext=(0, 11), textcoords="offset points",
                        ha="right", color=coral, weight="bold")
        ax.legend(loc="upper left", frameon=False, ncol=3, borderaxespad=.05,
                  columnspacing=1.7, labelcolor=ink, fontsize=9.5)
        fig.text(.033, .025, "The chart stops at 10:44. The position remains open until PM settlement.",
                 color=muted, fontsize=9.5)
        return fig
