"""Combines the ideas that lost least on the FIRST half, then checks them on the second half; also tries 1h signals."""
import pickle

import numpy as np

import improve as I
import __main__

__main__.Market = I.Market  # The cached market files were saved from improve.py run as a script.


def one_hour(group):
    """This function loads every market with 1h signal candles (fills still on 1m forex / 5m Vix), cached."""
    cached = I.CACHE / f"{group}_1h.pkl"
    if cached.exists():
        return pickle.loads(cached.read_bytes())
    if group == "forex":
        markets = [I.forex_market(pair, "1h") for pair in I.FOREX]
    else:
        markets = []
        for symbol in I.VIX:
            base = I.vix_market(symbol, "5m")
            times, candles = I.hourly(base.fine_times, base.fine)
            ranges = I.average_ranges([tuple(row) for row in candles])
            markets.append(I.Market(symbol, times, [tuple(row) for row in candles], base.fine_times, base.fine, 3600,
                                    np.zeros(len(times), int), base.spread, 0.0, [0.5 * v for v in ranges], False))
    cached.write_bytes(pickle.dumps(markets))
    return markets


def main():
    """This function prints the combined version on 15m and the video rules + combo on 1h."""
    combo = I.Rules(htf=True, breathing=0.25, session=True)
    for group in ("forex", "vix"):
        print(f"\n===== {group.upper()} =====")
        markets = I.load_group(group, "15m")
        print(I.row("15m combo", combo, I.evaluate(markets, combo)))
        print(I.row("15m combo, target 0.5R", I.replace(combo, rr=0.5), I.evaluate(markets, I.replace(combo, rr=0.5))))
        hourly = one_hour(group)
        print(I.row("1h video rules", I.Rules(), I.evaluate(hourly, I.Rules())))
        loose = I.Rules(breathing=0.25, session=True)
        print(I.row("1h wider stop (+session fx)", loose, I.evaluate(hourly, loose)))


if __name__ == "__main__":
    main()
