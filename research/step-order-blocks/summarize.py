"""Scores the backtest trades and writes output/summary.csv plus the figures used in RESULTS.md.

Run: python3 summarize.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

OUTPUT_FOLDER = Path(__file__).parent / "output"
KEYS = ["model", "exit", "quality", "swing_size"]
COLUMNS = ["symbol", "entry_time", "gross_r", "net_r"]


def score(trades):
    """This function gives trade count, win rate, average gross and net R, total net R and the t-value."""
    net = trades.net_r
    t_value = net.mean() / (net.std(ddof=1) / np.sqrt(len(net))) if len(net) > 1 and net.std() > 0 else 0.0
    return pd.Series({"trades": len(net), "win_rate": (trades.gross_r > 0).mean(), "gross_r_avg": trades.gross_r.mean(),
                      "net_r_avg": net.mean(), "net_r_total": net.sum(), "t_value": t_value})


def halves(trades):
    """This function gives total net R in the first and second half of the year."""
    middle = trades.entry_time.min() + (trades.entry_time.max() - trades.entry_time.min()) / 2
    return pd.Series({"first_half_r": trades[trades.entry_time < middle].net_r.sum(),
                      "second_half_r": trades[trades.entry_time >= middle].net_r.sum()})


def markets_up(trades):
    """This function counts in how many of the markets the version made money after spread."""
    by_market = trades.groupby("symbol").net_r.sum()
    return pd.Series({"markets_up": int((by_market > 0).sum()), "markets": len(by_market)})


def summarize(trades):
    """This function scores every version pooled over all markets."""
    grouped = trades.groupby(KEYS)
    table = pd.concat([grouped[COLUMNS].apply(score), grouped[COLUMNS].apply(halves), grouped[COLUMNS].apply(markets_up)], axis=1)
    return table.reset_index().sort_values("net_r_total", ascending=False)


if __name__ == "__main__":
    trades = pd.read_csv(OUTPUT_FOLDER / "trades.csv")
    table = summarize(trades)
    table.to_csv(OUTPUT_FOLDER / "summary.csv", index=False)
    pd.set_option("display.width", 200)
    print("Video default (all quality checks, swing size 3, 2.5R / 3R):")
    default = table[table.quality & (table.swing_size == 3) & table.exit.isin(["2.5R", "3R"])]
    print(default.round(3).to_string(index=False))
    print("\nTop 10 of all versions:")
    print(table.head(10).round(3).to_string(index=False))
    print("\nBy market, video default:")
    pick = trades[trades.quality & (trades.swing_size == 3) & trades.exit.isin(["2.5R", "3R"])]
    print(pick.groupby(["symbol", "model", "exit"])[COLUMNS].apply(score).round(3).to_string())
    print(f"\nVersions up after spread: {(table.net_r_total > 0).sum()} of {len(table)}")
