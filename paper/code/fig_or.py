"""Figure 2: Oregon average wait for restoration admission."""
from __future__ import annotations
import os
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd

REPO = Path(__file__).resolve().parents[2]


def _results_dir() -> Path:
    here = Path(__file__).resolve().parent
    return (here.parent / "outputs") if here.name == "code" else here


def main():
    d = pd.read_parquet(REPO / "data/derived/or_osh.parquet")
    _wa_max_period = pd.read_parquet(REPO / "data/derived/wa_trueblood_panel.parquet")["period"].max()

    avg = d[d.metric == "waitlist_stock_avg_days"].sort_values("period").copy()
    avg = avg[avg.period <= _wa_max_period]
    avg["date"] = pd.to_datetime(avg["period"] + "-01")

    _print = os.environ.get('FIG_PRINT') == '1'
    if _print:
        plt.rcParams.update({"font.size": 13, "axes.labelsize": 13, "xtick.labelsize": 12, "ytick.labelsize": 12})
    fig, ax1 = plt.subplots(figsize=(10, 5.5))
    _bw = os.environ.get('FIG_BW') == '1'
    C_AVG = 'black' if _bw else '#c0392b'
    ax1.plot(avg["date"], avg["value"], color=C_AVG, lw=2.2, marker="o", ms=4,
             label="Average days waiting for admission")
    ax1.axhline(7, color=C_AVG, ls=":", lw=1.6 if _print else 1, alpha=0.9 if _print else 0.55, label="7-day Mink standard")
    ax1.set_ylabel("Average days waiting for restoration admission", color=C_AVG)
    ax1.tick_params(axis="y", labelcolor=C_AVG)
    ax1.set_ylim(0, max(avg["value"].max() * 1.15, 20))
    ax1.set_xlabel("")

    ax1.set_xlim(avg["date"].iloc[0] - pd.DateOffset(months=1), avg["date"].iloc[-1] + pd.DateOffset(months=1))
    ax1.xaxis.set_major_locator(mdates.YearLocator())
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))

    ax1.legend(loc="upper right", fontsize=12 if _print else 8, framealpha=0.9)
    fig.tight_layout()

    out = _results_dir() / "figures" / "fig_or.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    if _print:
        matplotlib.rcParams["pdf.fonttype"] = 42
        fig.savefig(out.with_name("fig_or_print.pdf"), bbox_inches="tight")
        print(f"wrote {out.with_name('fig_or_print.pdf')} (print mode; PNG/PDF untouched)")
        plt.close(fig)
        return
    fig.savefig(out, dpi=150, bbox_inches="tight")

    matplotlib.rcParams["pdf.fonttype"] = 42
    pdf_out = out.with_suffix(".pdf")
    fig.savefig(pdf_out, bbox_inches="tight")
    print(f"wrote {pdf_out}")
    plt.close(fig)
    print(f"wrote {out}")
    print(avg[["period", "value"]].to_string(index=False))


if __name__ == "__main__":
    main()
