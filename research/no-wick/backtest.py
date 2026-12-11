"""No-wick strategy (omarnowick, YouTube yl-nurM6Qgk) backtest on Deriv Volatility indices.

Rules from the video, coded as written:
  1. Trade with the trend only. Trend comes from market structure read on candle BODY closes:
     a break of structure (BOS) is a body close past the last high (uptrend) or low (downtrend).
     A trend only flips after 3 steps: change of character (body close past the confirmed
     higher low / lower high), a lower high / higher low that does not break the old extreme,
     then a BOS the new way ("A setup" only).
  2. Bullish trend + bullish candle with no bottom wick (open == low) -> buy limit at its open.
     Bearish trend + bearish candle with no top wick (open == high) -> sell limit at its open.
  3. Price must come back to the candle within 10 candles, or the order is cancelled.
     Cancelled too if a new BOS or a change of character prints before the tap,
     or if price reaches the 1:1 target before the tap.
  4. Stop at the confirmed higher low (buys) / lower high (sells) plus breathing room.
     Take profit fixed at 1:1. Minimum stop size applies. Set and forget.
  5. A valid no-wick setup against an open trade closes it (the one manual exit in the video).
There is no no-trading zone or news on synthetic indices, so those rules do not apply.
"""
import csv
import math
import random
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "fvg-return" / "data"
MARKETS = ["R_10", "R_25", "R_50", "R_75", "R_100", "1HZ10V", "1HZ25V", "1HZ50V", "1HZ75V", "1HZ100V",
           "R_15", "R_30", "R_90", "1HZ15V", "1HZ30V", "1HZ90V", "1HZ150V", "1HZ250V"]
# Same spread-as-share-of-price table the Desk uses in fvg-return/study.mjs.
SPREAD_SHARE = {"R_10": 0.6 / 4860, "R_25": 1.2 / 2930, "R_50": 0.05 / 99, "R_75": 25 / 34800, "R_100": 0.4 / 570,
                "1HZ10V": 0.6 / 4860, "1HZ25V": 1.2 / 2930, "1HZ50V": 0.05 / 99, "1HZ75V": 2 / 4660,
                "1HZ100V": 0.4 / 1315, "R_15": 12.7 / 103000, "R_30": 38.9 / 94800, "R_90": 98.9 / 141000,
                "1HZ15V": 1.7 / 13700, "1HZ30V": 2.5 / 6170, "1HZ90V": 9.3 / 30700, "1HZ150V": 0.02 / 54,
                "1HZ250V": 0.00007 / 0.24}
MAX_WAIT = 10
BREATHING = 0.10      # Breathing room as a share of the stop distance.
MIN_RISK_RANGES = 0.5  # Minimum stop (the "5 pips" rule) as a share of the 50-candle average range.
SWING = 2             # Candles each side that make a swing point.


def read_candles(symbol, timeframe):
    """This function loads one market's saved candles as a list of (open, high, low, close)."""
    with open(DATA / f"{symbol}_{timeframe}.csv") as handle:
        rows = list(csv.reader(handle))[1:]
    return [tuple(float(value) for value in row[1:5]) for row in rows]


def average_ranges(candles, bars=50):
    """This function gives the rolling 50-candle average high-low range at every candle."""
    out, total = [], 0.0
    for index, (_, high, low, _) in enumerate(candles):
        total += high - low
        if index >= bars:
            total -= candles[index - bars][1] - candles[index - bars][2]
        out.append(total / min(index + 1, bars))
    return out


class Structure:
    """This class reads the trend the video's way: body-close BOS, confirmed HL/LH, 3-step flip."""

    def __init__(self, candles):
        self.candles = candles
        self.trend = 0            # 1 up, -1 down, 0 unknown.
        self.extreme = None       # Last higher high (up) or lower low (down).
        self.extreme_index = 0
        self.protected = None     # Confirmed higher low (up) or lower high (down).
        self.flip = None          # In-progress reversal: {'low': level, 'low_index': i, 'swing_made': bool}.
        self.events = []          # (index, kind) where kind is 'bos' or 'choch'.

    def pullback_extreme(self, start, end, side):
        """This function finds the deepest pullback point between two candles (the 'snake' higher low / lower high)."""
        window = self.candles[start:end + 1]
        if side > 0:
            return min(candle[2] for candle in window)
        return max(candle[1] for candle in window)

    def step(self, index):
        """This function updates the trend with one closed candle and logs BOS / change of character."""
        open_, high, low, close = self.candles[index]
        body_high, body_low = max(open_, close), min(open_, close)
        if self.trend == 0:
            self.seed(index)
            return
        side = self.trend
        beyond = body_high > self.extreme if side > 0 else body_low < self.extreme
        if self.flip is None and beyond:
            self.protected = self.pullback_extreme(self.extreme_index, index, side)
            self.set_extreme(index, side)
            self.events.append((index, "bos"))
            return
        if self.flip is None:
            self.track_extreme_wick(index, side)
            broke = body_low < self.protected if side > 0 else body_high > self.protected
            if broke:
                self.flip = {"level": low if side > 0 else high, "index": index, "pulled": False}
                self.events.append((index, "choch"))
            return
        self.advance_flip(index, side, body_high, body_low, high, low)

    def track_extreme_wick(self, index, side):
        """This function keeps the trend extreme at the furthest wick seen before the next BOS."""
        _, high, low, _ = self.candles[index]
        if (side > 0 and high > self.extreme) or (side < 0 and low < self.extreme):
            self.extreme, self.extreme_index = (high if side > 0 else low), index

    def advance_flip(self, index, side, body_high, body_low, high, low):
        """This function runs steps 2 and 3 of a reversal: a failed retest, then a BOS the new way."""
        flip = self.flip
        if (side > 0 and body_high > self.extreme) or (side < 0 and body_low < self.extreme):
            self.flip = None
            self.protected = self.pullback_extreme(self.extreme_index, index, side)
            self.set_extreme(index, side)
            self.events.append((index, "bos"))
            return
        new_extreme = (low < flip["level"]) if side > 0 else (high > flip["level"])
        if not flip["pulled"] and new_extreme:
            flip["level"], flip["index"] = (low if side > 0 else high), index
            return
        if not flip["pulled"] and index - flip["index"] >= SWING:
            flip["pulled"] = True
        broke_new_way = body_low < flip["level"] if side > 0 else body_high > flip["level"]
        if flip["pulled"] and broke_new_way:
            self.trend = -side
            self.protected = self.pullback_extreme(flip["index"], index, -side)
            self.set_extreme(index, -side)
            self.flip = None
            self.events.append((index, "bos"))

    def set_extreme(self, index, side):
        """This function stores the new trend extreme at the break candle's wick."""
        _, high, low, _ = self.candles[index]
        self.extreme, self.extreme_index = (high if side > 0 else low), index

    def seed(self, index):
        """This function starts the trend from the first 50 candles: whichever extreme broke last."""
        if index < 50:
            return
        window = self.candles[index - 50:index]
        top = max(candle[1] for candle in window)
        bottom = min(candle[2] for candle in window)
        _, _, _, close = self.candles[index]
        if close > top:
            self.trend, self.protected = 1, bottom
            self.set_extreme(index, 1)
        elif close < bottom:
            self.trend, self.protected = -1, top
            self.set_extreme(index, -1)


def no_wick_side(candle):
    """This function says if a candle is a bullish no-bottom-wick (1), bearish no-top-wick (-1), or neither (0)."""
    open_, high, low, close = candle
    if close > open_ and open_ == low:
        return 1
    if close < open_ and open_ == high:
        return -1
    return 0


def backtest(candles, spread_share, against_exit=True):
    """This function runs the no-wick rules over one market and returns a list of trade results in R."""
    structure, ranges = Structure(candles), average_ranges(candles)
    trades, pending, position = [], None, None
    for index in range(len(candles)):
        open_, high, low, close = candles[index]
        if position:
            result = manage(position, candles[index], index)
            if result is not None:
                trades.append(result)
                position = None
        if pending and not position:
            pending, position = try_fill(pending, candles[index], index, structure)
        events_before = len(structure.events)
        structure.step(index)
        if pending and len(structure.events) > events_before:
            pending = None
        side = no_wick_side(candles[index])
        if side and side == structure.trend and structure.flip is None:
            setup = build_setup(candles[index], side, structure.protected, ranges[index], spread_share, index)
            if setup and position and position["side"] == -side and against_exit:
                trades.append(exit_at(position, close))
                position = None
            if setup and not position:
                pending = setup
    return trades


def build_setup(candle, side, protected, average_range, spread_share, index):
    """This function turns a valid no-wick candle into a limit order with stop, target and spread cost."""
    entry = candle[0]
    distance = (entry - protected) * side
    if distance <= 0:
        return None
    risk = distance * (1 + BREATHING)
    if distance < MIN_RISK_RANGES * average_range:
        return None
    return {"side": side, "entry": entry, "stop": entry - side * risk, "target": entry + side * risk,
            "risk": risk, "cost": spread_share * entry / risk, "made": index}


def try_fill(pending, candle, index, structure):
    """This function fills, keeps or cancels a waiting limit order on one new candle."""
    _, high, low, _ = candle
    side = pending["side"]
    if index - pending["made"] > MAX_WAIT:
        return None, None
    touched = low <= pending["entry"] if side > 0 else high >= pending["entry"]
    if not touched:
        ran_away = high >= pending["target"] if side > 0 else low <= pending["target"]
        return (None if ran_away else pending), None
    position = dict(pending, filled=index)
    stopped = low <= position["stop"] if side > 0 else high >= position["stop"]
    if stopped:
        return None, dict(position, closed_now=-1.0)
    return None, position


def manage(position, candle, index):
    """This function checks an open trade for stop or target; a candle that hits both counts as a loss."""
    if "closed_now" in position:
        return position["closed_now"] - position["cost"]
    if index <= position["filled"]:
        return None
    _, high, low, _ = candle
    side = position["side"]
    stopped = low <= position["stop"] if side > 0 else high >= position["stop"]
    target = high >= position["target"] if side > 0 else low <= position["target"]
    if stopped:
        return -1.0 - position["cost"]
    if target:
        return 1.0 - position["cost"]
    return None


def exit_at(position, price):
    """This function closes a trade early at a price (valid setup against us) and returns its R."""
    if "closed_now" in position:
        return position["closed_now"] - position["cost"]
    return (price - position["entry"]) * position["side"] / position["risk"] - position["cost"]


def random_walk_candles(count, ticks_per_candle, seed):
    """This function builds candles from a pure tick random walk, where no rule can have an edge."""
    generator, price, candles = random.Random(seed), 10000.0, []
    for _ in range(count):
        open_ = high = low = price
        for _ in range(ticks_per_candle):
            price = round(price + generator.gauss(0, 1.0), 2)
            high, low = max(high, price), min(low, price)
        candles.append((open_, high, low, price))
    return candles


def summarize(results):
    """This function reports trades, win rate, average R, t value and total R for a list of results."""
    count = len(results)
    if count < 2:
        return {"n": count, "win": 0, "mean": 0, "t": 0, "total": 0}
    mean = sum(results) / count
    deviation = math.sqrt(sum((value - mean) ** 2 for value in results) / (count - 1))
    return {"n": count, "win": sum(value > 0 for value in results) / count, "mean": mean,
            "t": mean / (deviation / math.sqrt(count)) if deviation else 0, "total": sum(results)}


def line(label, stats):
    """This function formats one result row."""
    return (f"{label:<14} trades {stats['n']:>5}  win {stats['win'] * 100:5.1f}%  "
            f"avg {stats['mean']:+.3f}R  t {stats['t']:+5.1f}  total {stats['total']:+8.1f}R")


def main():
    """This function runs the random-walk check, then every market on 5m and 15m, and prints the results."""
    print("== Random-walk check (no edge possible; win should be ~50%, avg ~0 before spread) ==")
    walk = random_walk_candles(60000, 300, 7)
    print(line("random walk", summarize(backtest(walk, 0.0))))
    for timeframe in ("5m", "15m"):
        print(f"\n== {timeframe}, one year of Deriv candles, after spread ==")
        everything, gross_all, up = [], [], 0
        for symbol in MARKETS:
            candles = read_candles(symbol, timeframe)
            results = backtest(candles, SPREAD_SHARE[symbol])
            gross = backtest(candles, 0.0)
            stats = summarize(results)
            up += stats["mean"] > 0
            everything += results
            gross_all += gross
            print(line(symbol, stats))
        print(line("ALL (gross)", summarize(gross_all)))
        print(line("ALL (net)", summarize(everything)) + f"  markets up {up}/{len(MARKETS)}")


if __name__ == "__main__":
    sys.exit(main())
