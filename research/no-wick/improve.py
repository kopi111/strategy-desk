"""Tries to make the no-wick strategy better, the honest way (see Desktop/Trading/strategy-improvement-prompt.txt).

Markets: 8 forex/gold pairs (HistData 1m, Oct 2023 - Sep 2026; signals on 15m and 5m built from the same 1m)
and 18 Deriv Vix (1 year, 15m and 5m; fills checked on 5m). Each idea is changed one at a time from the
video's rules, picked on the FIRST half of each market's data, then checked on the SECOND half.
A win only counts when the trade made money after spread.
"""
import pickle
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from backtest import MARKETS as VIX, SPREAD_SHARE, Structure, average_ranges, no_wick_side, read_candles, summarize

HERE = Path(__file__).resolve().parent
M1 = HERE.parent / "backtest-3y" / "m1"
CACHE = HERE / "cache"
FOREX = ["AUDUSD", "EURUSD", "GBPUSD", "NZDUSD", "USDCAD", "USDCHF", "USDJPY", "XAUUSD"]
NTZ_START, NTZ_END = 15 * 60 + 45, 18 * 60 + 15  # No-trading zone in HistData time (EST): covers the NY rollover in summer and winter.
LONDON_NY = (2 * 60, 12 * 60)                     # London open to NY lunch, EST.


@dataclass(frozen=True)
class Rules:
    """This class holds one version of the rules; the defaults are the video's rules."""
    rr: float = 1.0
    breathing: float = 0.10
    htf: bool = False          # Only trade when the 1h trend agrees.
    fresh: bool = False        # Only the first no-wick after each break of structure.
    omar: bool = True          # Forex: enter 2 pips early when the stop is over 10 pips.
    ntz: bool = True           # Forex: no-trading zone (close trades before it, no setups in it).
    session: bool = False      # Forex: London + New York hours only.
    max_wait: int = 10


@dataclass
class Market:
    """This class holds one market's signal candles, finer candles for fills, and costs."""
    name: str
    times: np.ndarray       # Signal candle open times (epoch seconds).
    candles: list           # Signal candles (open, high, low, close).
    fine_times: np.ndarray  # Finer candle open times.
    fine: np.ndarray        # Finer candles, shape (n, 4).
    step: int               # Signal candle length in seconds.
    htf_trend: np.ndarray   # 1h trend known at each signal candle's close (0 if unknown).
    spread: float           # Spread in price.
    pip: float              # Pip size (0 for Vix: pip rules off).
    min_risk: object        # Minimum stop distance at each signal candle (price).
    forex: bool


def load_m1(pair):
    """This function loads one pair's 1-minute HistData candles as a time-indexed DataFrame (cached)."""
    CACHE.mkdir(exist_ok=True)
    cached = CACHE / f"{pair}_m1.pkl"
    if cached.exists():
        return pd.read_pickle(cached)
    parts = [pd.read_csv(path, sep=";", header=None, names=["t", "open", "high", "low", "close", "v"])
             for path in sorted(M1.glob(f"DAT_ASCII_{pair}_M1_*.csv"))]
    frame = pd.concat(parts)
    frame.index = pd.to_datetime(frame.pop("t"), format="%Y%m%d %H%M%S")
    frame = frame[~frame.index.duplicated()].sort_index()[["open", "high", "low", "close"]]
    frame.to_pickle(cached)
    return frame


def resample(frame, rule):
    """This function builds bigger candles from 1-minute candles."""
    out = frame.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"})
    return out.dropna()


def epoch(index):
    """This function turns a DatetimeIndex into epoch seconds (EST clock kept as-is)."""
    return (index.asi8 // 10**9).astype(np.int64)


def trend_series(candles):
    """This function gives the trend known at the close of every candle (1 up, -1 down, 0 unknown)."""
    structure, out = Structure(candles), []
    for index in range(len(candles)):
        structure.step(index)
        out.append(structure.trend if structure.flip is None else 0)
    return np.array(out)


def htf_for(signal_times, step, htf_times, htf_trends):
    """This function maps each signal candle to the 1h trend from the last 1h candle CLOSED by then."""
    closes = signal_times + step
    position = np.searchsorted(htf_times + 3600, closes, side="right") - 1
    return np.where(position >= 0, htf_trends[np.clip(position, 0, None)], 0)


def forex_market(pair, rule):
    """This function prepares one forex/gold pair on a signal timeframe ('15min' or '5min')."""
    frame = load_m1(pair)
    signal, hour = resample(frame, rule), resample(frame, "1h")
    candles = list(signal.itertuples(index=False, name=None))
    times, step = epoch(signal.index), int(pd.Timedelta(rule).total_seconds())
    pip = 0.1 if pair == "XAUUSD" else (0.01 if "JPY" in pair else 0.0001)
    spread = 0.3 if pair == "XAUUSD" else (0.012 if "JPY" in pair else 0.00012)
    hour_candles = list(hour.itertuples(index=False, name=None))
    htf = htf_for(times, step, epoch(hour.index), trend_series(hour_candles))
    return Market(pair, times, candles, epoch(frame.index), frame.to_numpy(), step, htf, spread, pip,
                  [5 * pip] * len(candles), True)


def hourly(times, candles):
    """This function builds 1h candles from 5m candles, grouped on the clock hour."""
    frame = pd.DataFrame(candles, columns=["open", "high", "low", "close"], index=pd.to_datetime(times, unit="s"))
    hour = resample(frame, "1h")
    return epoch(hour.index), hour.to_numpy()


def vix_market(symbol, timeframe):
    """This function prepares one Deriv Vix market; fills are checked on 5m candles."""
    def load(tf):
        frame = pd.read_csv(HERE.parent / "fvg-return" / "data" / f"{symbol}_{tf}.csv")
        return frame["time"].to_numpy(np.int64), frame[["open", "high", "low", "close"]].to_numpy()
    times, array = load(timeframe)
    fine_times, fine = load("5m")
    hour_times, hour = hourly(fine_times, fine)
    candles = [tuple(row) for row in array]
    step = 900 if timeframe == "15m" else 300
    htf = htf_for(times, step, hour_times, trend_series([tuple(row) for row in hour]))
    ranges = average_ranges(candles)
    spread = SPREAD_SHARE[symbol] * float(np.median(array[:, 3]))
    return Market(symbol, times, candles, fine_times, fine, step, htf, spread, 0.0,
                  [0.5 * value for value in ranges], False)


def minute_of_day(timestamp):
    """This function gives the minute of the day for an epoch time on the EST clock."""
    return (int(timestamp) % 86400) // 60


def in_ntz(timestamp):
    """This function says if a time is inside the forex no-trading zone."""
    return NTZ_START <= minute_of_day(timestamp) < NTZ_END


def find_setups(market, rules):
    """This function walks the signal candles and lists every valid no-wick limit order the rules allow."""
    structure, setups, last_bos_used, last_bos = Structure(market.candles), [], -1, -1
    for index, candle in enumerate(market.candles):
        events = len(structure.events)
        structure.step(index)
        if len(structure.events) > events:
            last_bos = index if structure.events[-1][1] == "bos" else last_bos
            if setups and setups[-1]["cancel"] is None and index > setups[-1]["bar"]:
                setups[-1]["cancel"] = index
        side = no_wick_side(candle)
        if not side or side != structure.trend or structure.flip is not None:
            continue
        close_time = int(market.times[index]) + market.step
        if not allowed(market, rules, side, index, close_time):
            continue
        if rules.fresh and last_bos == last_bos_used:
            continue
        setup = build(market, rules, side, index, candle[0], structure.protected)
        if setup:
            last_bos_used = last_bos
            if setups and setups[-1]["cancel"] is None:
                setups[-1]["cancel"] = index
            setups.append(setup)
    return setups


def allowed(market, rules, side, index, close_time):
    """This function applies the time and higher-timeframe filters to one setup candle."""
    if market.forex and rules.ntz and (in_ntz(market.times[index]) or in_ntz(close_time - 60)):
        return False
    if market.forex and rules.session:
        minute = minute_of_day(market.times[index])
        if not LONDON_NY[0] <= minute < LONDON_NY[1]:
            return False
    return not rules.htf or market.htf_trend[index] == side


def build(market, rules, side, index, entry, protected):
    """This function sets entry, stop and target for one setup, with the minimum stop and Omar entry."""
    distance = (entry - protected) * side
    if distance <= 0 or distance < market.min_risk[index]:
        return None
    stop = entry - side * distance * (1 + rules.breathing)
    if market.forex and rules.omar and distance > 10 * market.pip:
        entry += side * 2 * market.pip
    risk = (entry - stop) * side
    return {"bar": index, "side": side, "entry": entry, "stop": stop, "target": entry + side * risk * rules.rr,
            "risk": risk, "cancel": None, "close_time": int(market.times[index]) + market.step}


def simulate(market, rules):
    """This function fills and closes the orders on the finer candles; one trade at a time per market."""
    setups = find_setups(market, rules)
    opposite = {1: [], -1: []}
    for setup in setups:
        opposite[setup["side"]].append(setup["close_time"])
    trades, busy_until = [], 0
    for setup in setups:
        if setup["close_time"] < busy_until:
            continue
        trade = run_order(market, rules, setup, opposite[-setup["side"]])
        if trade:
            trades.append(trade)
            busy_until = trade["exit_time"]
    return trades


def window(market, rules, setup):
    """This function gives the fine-candle range where the limit order is live."""
    last_bar = setup["bar"] + rules.max_wait
    if setup["cancel"] is not None:
        last_bar = min(last_bar, setup["cancel"])
    last_bar = min(last_bar, len(market.times) - 1)
    start, end = setup["close_time"], int(market.times[last_bar]) + market.step
    return np.searchsorted(market.fine_times, start), np.searchsorted(market.fine_times, end)


def run_order(market, rules, setup, opposite_times):
    """This function waits for the fill, then walks the trade to stop, target or a forced exit."""
    first, last = window(market, rules, setup)
    side, entry = setup["side"], setup["entry"]
    for i in range(first, last):
        open_, high, low, close = market.fine[i]
        if market.forex and rules.ntz and in_ntz(market.fine_times[i]):
            return None
        touched = low <= entry if side > 0 else high >= entry
        if not touched:
            if (high >= setup["target"]) if side > 0 else (low <= setup["target"]):
                return None
            continue
        return walk(market, rules, setup, i, opposite_times)
    return None


def walk(market, rules, setup, fill, opposite_times):
    """This function follows a filled trade; a candle touching both stop and target counts as a loss."""
    side, risk = setup["side"], setup["risk"]
    cost = market.spread / risk
    later = np.searchsorted(opposite_times, market.fine_times[fill], side="right")
    next_against = opposite_times[later] if later < len(opposite_times) else None
    for i in range(fill, len(market.fine)):
        open_, high, low, close = market.fine[i]
        time = int(market.fine_times[i])
        if i > fill and market.forex and rules.ntz and in_ntz(time):
            return result(setup, (open_ - setup["entry"]) * side / risk - cost, time)
        if i > fill and next_against is not None and time >= next_against:
            return result(setup, (open_ - setup["entry"]) * side / risk - cost, time)
        stopped = low <= setup["stop"] if side > 0 else high >= setup["stop"]
        if stopped:
            return result(setup, -1.0 - cost, time)
        if i > fill and ((high >= setup["target"]) if side > 0 else (low <= setup["target"])):
            return result(setup, rules.rr - cost, time)
    return None


def result(setup, net, time):
    """This function packs one finished trade."""
    return {"net": net, "time": setup["close_time"], "exit_time": time, "risk": setup["risk"]}


def evaluate(markets, rules):
    """This function runs one rule version on all markets and splits every market's trades into halves."""
    first, second, up, risks = [], [], 0, []
    by_market = {}
    for market in markets:
        trades = simulate(market, rules)
        middle = (int(market.times[0]) + int(market.times[-1])) // 2
        first += [t["net"] for t in trades if t["time"] < middle]
        second += [t["net"] for t in trades if t["time"] >= middle]
        by_market[market.name] = trades
        risks += [t["risk"] / market.spread for t in trades]
        up += sum(t["net"] for t in trades) > 0
    return {"first": first, "second": second, "up": up, "markets": len(markets),
            "stop_spreads": float(np.median(risks)) if risks else 0, "by_market": by_market}


def row(label, rules, outcome):
    """This function formats one idea's line: win, break-even win, R, t, halves, markets up, stop size."""
    every = outcome["first"] + outcome["second"]
    stats, one, two = summarize(every), summarize(outcome["first"]), summarize(outcome["second"])
    needed = 100 / (1 + rules.rr)
    return (f"{label:<26} {stats['n']:>6} {stats['win'] * 100:5.1f}% {needed:5.1f}% {stats['total']:+8.1f}R "
            f"{stats['mean']:+.3f} t{stats['t']:+5.1f} | 1st {one['total']:+7.1f}R t{one['t']:+5.1f} | "
            f"2nd {two['total']:+7.1f}R t{two['t']:+5.1f} | up {outcome['up']}/{outcome['markets']} | stop {outcome['stop_spreads']:.0f} spreads")


IDEAS = [
    ("video rules (baseline)", Rules()),
    ("target 0.5R", Rules(rr=0.5)),
    ("target 0.75R", Rules(rr=0.75)),
    ("target 1.5R", Rules(rr=1.5)),
    ("1h trend agrees", Rules(htf=True)),
    ("first no-wick after BOS", Rules(fresh=True)),
    ("wider stop (25% room)", Rules(breathing=0.25)),
    ("London+NY only (forex)", Rules(session=True)),
    ("no Omar entry (forex)", Rules(omar=False)),
]


def load_group(group, timeframe):
    """This function loads every market of one group on one timeframe (cached)."""
    cached = CACHE / f"{group}_{timeframe}.pkl"
    if cached.exists():
        return pickle.loads(cached.read_bytes())
    if group == "forex":
        markets = [forex_market(pair, "15min" if timeframe == "15m" else "5min") for pair in FOREX]
    else:
        markets = [vix_market(symbol, timeframe) for symbol in VIX]
    CACHE.mkdir(exist_ok=True)
    cached.write_bytes(pickle.dumps(markets))
    return markets


def main():
    """This function runs every idea, one at a time, on forex and Vix, 15m and 5m."""
    groups = sys.argv[1:] or ["forex", "vix"]
    header = f"{'idea':<26} {'trades':>6} {'win':>6} {'need':>6} {'total':>9} {'avg':>6} {'t':>6}"
    for group in groups:
        for timeframe in ("15m", "5m"):
            markets = load_group(group, timeframe)
            print(f"\n===== {group.upper()} {timeframe} (after spread; win = made money) =====\n{header}", flush=True)
            for label, rules in IDEAS:
                if not markets[0].forex and ("forex" in label):
                    continue
                print(row(label, rules, evaluate(markets, rules)), flush=True)


if __name__ == "__main__":
    main()
