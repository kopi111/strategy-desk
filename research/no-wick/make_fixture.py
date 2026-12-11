"""Writes tests/fixtures/no-wick-parity.json: real candles plus the Python setups, so the JS port can be checked against them."""
import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "alerts"))
import no_wick_alerts as alerts  # noqa: E402  (builds the same Market the live alerts use)
import improve  # noqa: E402

OUT = HERE.parent.parent / "tests" / "fixtures" / "no-wick-parity.json"


def vix(symbol):
    """This function loads the last 3,000 saved 15m candles of one Vix market (real UTC times)."""
    return pd.read_csv(HERE.parent / "fvg-return" / "data" / f"{symbol}_15m.csv").tail(3000).reset_index(drop=True)


def forex(pair):
    """This function loads 3,000 15m candles of one pair from the HistData 1m, moved from the EST clock to UTC."""
    frame = improve.resample(improve.load_m1(pair), "15min").tail(3000)
    return pd.DataFrame({"time": improve.epoch(frame.index) + alerts.EST_SHIFT, **{k: frame[k].to_numpy() for k in
                                                                                     ("open", "high", "low", "close")}})


def main():
    """This function runs the Python rules on each sample and saves candles + setups."""
    cases = []
    for symbol, candles in (("R_75", vix("R_75")), ("1HZ25V", vix("1HZ25V")), ("frxEURUSD", forex("EURUSD")),
                            ("frxUSDJPY", forex("USDJPY"))):
        market = alerts.market_from(symbol, candles)
        setups = improve.find_setups(market, improve.Rules())
        cases.append({"symbol": symbol, "candles": candles[["time", "open", "high", "low", "close"]].to_dict("records"),
                      "setups": [{k: s[k] for k in ("bar", "side", "entry", "stop", "target", "cancel")} for s in setups]})
        print(symbol, len(setups), "setups")
    OUT.write_text(json.dumps(cases))


if __name__ == "__main__":
    main()
