"""Random-entry control: same stops, targets and fill rules as the backtest, but random times and directions.

On a pure random walk this should land near 0R before spread. If it does, the engine adds no hidden edge,
and any strategy result can be compared against it.
Run: python3 control.py
"""
import numpy as np
import pandas as pd

import backtest

TRADES_PER_MARKET = 20000
REWARD_MULTIPLES = (2.5, 3.0)


def random_trades(symbol, risks, generator):
    """This function opens random market trades with stop sizes drawn from the strategy's own stops."""
    market = backtest.Market(backtest.load_minutes(symbol))
    starts = generator.integers(100, len(market.time) - backtest.MAX_TRADE_MINUTES, TRADES_PER_MARKET)
    rows = []
    for start in starts:
        direction = int(generator.choice((-1, 1)))
        risk = float(generator.choice(risks))
        reward = float(generator.choice(REWARD_MULTIPLES))
        entry = market.arrays[direction][0][start]
        result = backtest.run_trade(market, direction, "market", entry, entry + risk, start, entry - reward * risk)
        if result:
            gross, _, used_risk = result
            rows.append({"symbol": symbol, "reward": reward, "gross_r": gross,
                         "net_r": gross - backtest.SPREADS[symbol] / used_risk})
    return rows


if __name__ == "__main__":
    generator = np.random.default_rng(7)
    strategy = pd.read_csv(backtest.OUTPUT_FOLDER / "trades.csv")
    rows = []
    for symbol in backtest.SPREADS:
        risks = strategy[(strategy.symbol == symbol) & strategy.model.str.startswith("A")].risk_points.to_numpy()
        rows += random_trades(symbol, risks, generator)
    control = pd.DataFrame(rows)
    table = control.groupby(["symbol", "reward"]).agg(trades=("gross_r", "size"),
                                                      win_rate=("gross_r", lambda r: (r > 0).mean()),
                                                      gross_r_avg=("gross_r", "mean"), net_r_avg=("net_r", "mean"))
    print(table.round(3).to_string())
    print(f"\nAll random trades: gross {control.gross_r.mean():+.3f}R, net {control.net_r.mean():+.3f}R per trade")
    control.to_csv(backtest.OUTPUT_FOLDER / "control.csv", index=False)
