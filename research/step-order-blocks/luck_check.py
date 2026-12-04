"""Luck check: runs all 54 versions on shuffled histories, where by construction there is nothing to find.

Each shuffled history keeps every real 1-minute candle's shape and move, in random order, rebuilt into one price path.
If the real data's best version is no better than the best version on most shuffles, the result is luck.
Run: python3 luck_check.py [number_of_shuffles]
"""
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import backtest


def shuffled_minutes(minutes, seed):
    """This function rebuilds a price path from the real 1-minute candles in a random order."""
    order = np.random.default_rng(seed).permutation(len(minutes))
    o, h, l, c = (minutes[k].to_numpy()[order] for k in ("open", "high", "low", "close"))
    previous_close = minutes.close.to_numpy()[order - 1]
    move = c - previous_close
    new_close = minutes.close.iloc[0] + np.cumsum(move)
    shift = new_close - c
    return pd.DataFrame({"time": minutes.time.to_numpy(), "open": o + shift, "high": h + shift,
                         "low": l + shift, "close": new_close})


def one_shuffle(seed):
    """This function runs every version on one shuffled copy of every market and returns the summary table."""
    rows = []
    for number, symbol in enumerate(backtest.SPREADS):
        minutes = shuffled_minutes(backtest.load_minutes(symbol), seed * 10 + number)
        rows += backtest.test_market(symbol, minutes, backtest.all_settings())
    trades = pd.DataFrame(rows)
    table = trades.groupby(backtest_keys()).net_r.agg(["size", "sum", "mean"]).reset_index()
    table["seed"] = seed
    return table


def backtest_keys():
    """This function names the columns that identify one version."""
    return ["model", "exit", "quality", "swing_size"]


if __name__ == "__main__":
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    with ProcessPoolExecutor() as pool:
        tables = list(pool.map(one_shuffle, range(1, count + 1)))
    pd.concat(tables).to_csv(backtest.OUTPUT_FOLDER / "luck_check.csv", index=False)
    print(f"Saved {count} shuffled runs to output/luck_check.csv")
