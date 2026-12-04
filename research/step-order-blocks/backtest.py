"""Backtest of the Smart Risk "high-quality order block" strategy (YouTube 1AzedMTVSJU) on Deriv Step indices.

Rules are in RULES.md. Every trade is filled and managed on 1-minute candles. If the stop and target are both
inside one candle, the stop is counted (the safe assumption). The spread is charged once per trade.
Run: python3 backtest.py            (writes output/trades.csv and output/summary.csv)
"""
from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
DATA_FOLDER = HERE / "data"
OUTPUT_FOLDER = HERE / "output"

# Deriv's quoted spread for Step 100; the other four are ASSUMED to grow with the step size (same as the Desk).
SPREADS = {"stpRNG": 0.1, "stpRNG2": 0.2, "stpRNG3": 0.3, "stpRNG4": 0.4, "stpRNG5": 0.5}

SETUP_WINDOW = 20          # Higher-timeframe candles allowed between the sweep and the break of structure.
ZONE_LIFE = 96             # Higher-timeframe candles an order block stays tradable after it forms.
ENTRY_WINDOW_MINUTES = 120  # Minutes after price touches the order block to find the lower-timeframe entry.
FVG_LOOKBACK_MINUTES = 30  # A 1m gap may have formed up to this long before the touch.
LIMIT_LIFE_MINUTES = 60    # A limit order not filled within this long is cancelled.
MAX_TRADE_MINUTES = 3 * 1440  # A trade still open after three days is closed at the market.
TARGET_LOOKBACK = 7 * 1440    # Swing points older than a week are not used as liquidity targets.


@dataclass
class Settings:
    """One version of the strategy to test."""
    model: str        # "A1" 15m+1m market entry, "A2" 15m+1m limit at the IFVG, "B" 30m+5m limit at the 5m OB.
    exit: str         # "2.5R", "3R" or "liquidity" (nearest untaken higher-timeframe swing, at least 1R away).
    quality: bool     # True = all four high-quality checks; False = only sweep + body-close break.
    swing_size: int   # Candles each side that make a swing high or low.


@dataclass
class Zone:
    """One order block on the higher timeframe."""
    direction: int    # -1 = bearish (sell), +1 = bullish (buy).
    top: float
    bottom: float
    active_from: int  # Epoch second when the order block is known (close of the break candle).
    expires: int


def load_minutes(symbol):
    """This function reads the saved 1-minute candles for one market."""
    return pd.read_csv(DATA_FOLDER / f"{symbol}_1m.csv").sort_values("time").reset_index(drop=True)


def resample(minutes, size_minutes):
    """This function builds bigger candles from the 1-minute candles."""
    group = minutes.time // (size_minutes * 60) * (size_minutes * 60)
    candles = minutes.groupby(group).agg(open=("open", "first"), high=("high", "max"),
                                         low=("low", "min"), close=("close", "last"))
    return candles.reset_index().rename(columns={"index": "time"})


def swing_points(high, low, size):
    """This function marks swing highs and lows (highest/lowest of `size` candles each side)."""
    count = len(high)
    swing_high = np.zeros(count, bool)
    swing_low = np.zeros(count, bool)
    for i in range(size, count - size):
        window_high = high[i - size:i + size + 1]
        window_low = low[i - size:i + size + 1]
        swing_high[i] = high[i] == window_high.max() and (window_high == high[i]).sum() == 1
        swing_low[i] = low[i] == window_low.min() and (window_low == low[i]).sum() == 1
    return swing_high, swing_low


def last_known_swings(is_swing, prices, size):
    """This function gives, for each candle, the latest swing price already confirmed before that candle opened."""
    known = np.full(len(prices), np.nan)
    latest = np.nan
    for i in range(len(prices)):
        confirmed = i - 1 - size
        if confirmed >= 0 and is_swing[confirmed]:
            latest = prices[confirmed]
        known[i] = latest
    return known


def flip(candles):
    """This function mirrors candles upside down, so the bullish case can reuse the bearish code."""
    return candles.assign(open=-candles.open, high=-candles.low, low=-candles.high, close=-candles.close)


def order_block_before(o, h, c, first, last):
    """This function finds the last up-close candle (or run of them) between two candles, as (start, end) or None."""
    end = next((i for i in range(last, first - 1, -1) if c[i] > o[i]), None)
    if end is None:
        return None
    start = end
    while start - 1 >= first and c[start - 1] > o[start - 1]:
        start -= 1
    return start, end


def has_bearish_gap(h, l, first, last):
    """This function checks for a bearish fair value gap (candle low above the high two candles later)."""
    return any(l[j - 2] > h[j] for j in range(max(first, 2), last + 1))


def bearish_zones(candles, size, quality, candle_seconds):
    """This function finds bearish order blocks: sweep of a swing high, body close below a swing low, last up candle."""
    o, h, l, c, t = (candles[k].to_numpy() for k in ("open", "high", "low", "close", "time"))
    swing_high, swing_low = swing_points(h, l, size)
    known_high = last_known_swings(swing_high, h, size)
    known_low = last_known_swings(swing_low, l, size)
    zones = []
    for sweep in range(len(c)):
        level = known_high[sweep]
        if np.isnan(level) or not (h[sweep] > level and c[sweep] < level):
            continue
        for brk in range(sweep + 1, min(sweep + SETUP_WINDOW, len(c))):
            if h[brk] > h[sweep]:
                break  # A new high after the sweep cancels the setup.
            if np.isnan(known_low[brk]) or c[brk] >= known_low[brk]:
                continue
            block = order_block_before(o, h, c, max(sweep - 2, 0), brk - 1)
            if block and (not quality or quality_block(h, l, block, brk)):
                start, end = block
                ready = int(t[brk]) + candle_seconds
                zones.append(Zone(-1, h[start:end + 1].max(), l[start:end + 1].min(), ready,
                                  ready + ZONE_LIFE * candle_seconds))
            break
    return zones


def quality_block(h, l, block, brk):
    """This function applies the video's order-block checks: a gap in the move away and a sweep of the previous high."""
    start, end = block
    swept_previous = start >= 1 and h[start:end + 1].max() > h[start - 1]
    return swept_previous and has_bearish_gap(h, l, end + 2, brk)


def all_zones(candles, size, quality, candle_seconds):
    """This function finds bearish and bullish order blocks (bullish = bearish on flipped candles)."""
    bearish = bearish_zones(candles, size, quality, candle_seconds)
    bullish = [Zone(1, -z.bottom, -z.top, z.active_from, z.expires)
               for z in bearish_zones(flip(candles), size, quality, candle_seconds)]
    return sorted(bearish + bullish, key=lambda z: z.active_from)


class Market:
    """One market's candles as arrays, kept in 'sell view' (bullish trades use the flipped copy)."""

    def __init__(self, minutes):
        self.time = minutes.time.to_numpy()
        self.views = {-1: minutes, 1: flip(minutes)}
        self.arrays = {d: tuple(v[k].to_numpy() for k in ("open", "high", "low", "close")) for d, v in self.views.items()}

    def index_at(self, epoch):
        """This function gives the first 1-minute candle at or after a time."""
        return int(np.searchsorted(self.time, epoch))


def touch_index(market, zone):
    """This function finds the first minute price trades into the order block, or None if it never does in time."""
    o, h, l, c = market.arrays[-1] if zone.direction == -1 else market.arrays[1]
    bottom = zone.bottom if zone.direction == -1 else -zone.top
    top = zone.top if zone.direction == -1 else -zone.bottom
    first, last = market.index_at(zone.active_from), min(market.index_at(zone.expires), len(h))
    touches = np.nonzero(h[first:last] >= bottom)[0]
    # A candle closing through the far side also touches, so the touch candle is checked by the entry model.
    return first + int(touches[0]) if len(touches) else None


def entry_model_a(market, zone, touch, limit_entry):
    """This function looks on 1m for a bullish gap broken by a close below it (inversion FVG) and returns an order."""
    o, h, l, c = market.arrays[zone.direction]
    top = zone.top if zone.direction == -1 else -zone.bottom
    end = min(touch + ENTRY_WINDOW_MINUTES, len(c) - 1)
    # Gaps from just before the touch that price has not yet closed below.
    live_gaps = [h[k - 2] for k in range(max(touch - FVG_LOOKBACK_MINUTES, 2), touch)
                 if l[k] > h[k - 2] and c[k:touch].min() >= h[k - 2]]
    for m in range(touch, end):
        if c[m] > top:
            return None  # Price closed above the order block: it failed.
        if m - 1 >= max(touch, 2) and l[m - 1] > h[m - 3]:
            live_gaps.append(h[m - 3])
        broken = [gap_bottom for gap_bottom in live_gaps if c[m] < gap_bottom]
        if broken:
            stop = h[touch:m + 1].max()
            if limit_entry:
                return ("limit", max(broken), stop, m + 1)
            return ("market", o[m + 1], stop, m + 1)
    return None


def entry_model_b(market5, zone, size):
    """This function waits on 5m for a structure shift after the touch, then a limit at the new 5m order block."""
    candles = market5.views[zone.direction]
    o, h, l, c, t = (candles[k].to_numpy() for k in ("open", "high", "low", "close", "time"))
    bottom = zone.bottom if zone.direction == -1 else -zone.top
    top = zone.top if zone.direction == -1 else -zone.bottom
    first, last = market5.index_at(zone.active_from), market5.index_at(zone.expires)
    touch = next((i for i in range(first, min(last, len(c))) if h[i] >= bottom), None)
    if touch is None or c[first:touch + 1].max(initial=-np.inf) > top:
        return None
    known_low = market5.known_low[zone.direction]
    # The newest closed 5m candle may be the shift, so the live alert sees it as soon as it closes.
    for m in range(touch, min(touch + ENTRY_WINDOW_MINUTES // 5, len(c))):
        if c[m] > top:
            return None
        if np.isnan(known_low[m]) or c[m] >= known_low[m]:
            continue
        peak = touch + int(np.argmax(h[touch:m + 1]))
        block = order_block_before(o, h, c, max(peak - 2, 0), m - 1)
        if not block or not quality_block(h, l, block, m):
            return None
        start, end = block
        return ("limit", l[start:end + 1].min(), h[touch:m + 1].max(), int(t[m]) + 300)
    return None


def liquidity_target(htf_view, htf_swing_low, entry, risk, entry_time, candle_seconds, swing_size):
    """This function finds the nearest untaken higher-timeframe swing low at least 1R below the entry, or None."""
    t, l = htf_view["time"], htf_view["low"]
    # A swing is only known `swing_size` candles after it, so it must be confirmed before the entry.
    end = int(np.searchsorted(t, entry_time - candle_seconds * (swing_size + 1)))
    start = int(np.searchsorted(t, entry_time - TARGET_LOOKBACK * 60))
    # Only candles that have fully closed by the entry count, so the rest of the current candle is not seen.
    now = int(np.searchsorted(t, entry_time - candle_seconds, side="right"))
    candidates = start + np.nonzero(htf_swing_low[start:end] & (l[start:end] <= entry - risk))[0]
    untaken = [l[i] for i in candidates if l[i + 1:now].min(initial=np.inf) >= l[i]]
    return max(untaken) if untaken else None


def run_trade(market, direction, kind, price, stop, start, target):
    """This function fills and manages one sell (in sell view) on 1m candles and returns (R, minutes held) or None."""
    o, h, l, c = market.arrays[direction]
    if kind == "limit":
        fill = next((i for i in range(start, min(start + LIMIT_LIFE_MINUTES, len(h))) if h[i] >= price), None)
        if fill is None or l[start:fill].min(initial=np.inf) <= target:
            return None  # Never filled, or the target was reached first.
        price = max(price, o[fill])  # A gap above the limit fills at the open.
    else:
        fill = start
    risk = stop - price
    if risk <= 0:
        return None
    end = min(fill + MAX_TRADE_MINUTES, len(h))
    stop_hits = np.nonzero(h[fill:end] >= stop)[0]
    target_hits = np.nonzero(l[fill:end] <= target)[0]
    first_stop = stop_hits[0] if len(stop_hits) else np.inf
    first_target = target_hits[0] if len(target_hits) else np.inf
    if first_stop <= first_target and first_stop < np.inf:
        return -1.0, fill, risk
    if first_target < np.inf:
        return (price - target) / risk, fill, risk
    return (price - c[end - 1]) / risk, fill, risk


def target_price(settings, entry, stop, htf, htf_swing_low, entry_time, candle_seconds):
    """This function sets the take-profit for a sell in sell view, or None when the liquidity rule finds no target."""
    risk = stop - entry
    if settings.exit.endswith("R"):
        return entry - float(settings.exit[:-1]) * risk
    return liquidity_target(htf, htf_swing_low, entry, risk, entry_time, candle_seconds, settings.swing_size)


def room_to_target(settings, htf, htf_swing_low, entry, stop, target, entry_time, candle_seconds):
    """This function is quality check 4: an untaken higher-timeframe swing low must sit at or beyond the target."""
    liquidity = liquidity_target(htf, htf_swing_low, entry, stop - entry, entry_time, candle_seconds,
                                 settings.swing_size)
    return liquidity is not None and liquidity <= target


def test_market(symbol, minutes, settings_list):
    """This function runs every version of the strategy on one market and returns one row per trade."""
    market = Market(minutes)
    cache = {}

    def cached(key, build):
        """This function builds a shared piece of work once and reuses it for every version that needs it."""
        if key not in cache:
            cache[key] = build()
        return cache[key]

    rows = []
    for settings in settings_list:
        htf_minutes = 15 if settings.model.startswith("A") else 30
        htf_seconds = htf_minutes * 60
        size = settings.swing_size
        htf = cached(("htf", htf_minutes), lambda: resample(minutes, htf_minutes))
        htf_arrays = cached(("arrays", htf_minutes), lambda: {
            d: {k: v[k].to_numpy() for k in ("time", "high", "low")} for d, v in ((-1, htf), (1, flip(htf)))})
        htf_swing_low = cached(("swings", htf_minutes, size), lambda: {
            d: swing_points(a["high"], a["low"], size)[1] for d, a in htf_arrays.items()})
        market5 = cached(("five", size), lambda: five_minute_market(minutes, size)) if settings.model == "B" else None
        zones = cached(("zones", htf_minutes, size, settings.quality),
                       lambda: all_zones(htf, size, settings.quality, htf_seconds))
        for zone in zones:
            order = place_order(market, market5, zone, settings)
            if order is None:
                continue
            kind, entry, stop, start = order
            start_index = start if settings.model.startswith("A") else market.index_at(start)
            if start_index >= len(market.time):
                continue
            entry_time = int(market.time[start_index])
            d = zone.direction
            target = target_price(settings, entry, stop, htf_arrays[d], htf_swing_low[d], entry_time, htf_seconds)
            if target is None or stop <= entry:
                continue
            if settings.quality and not room_to_target(settings, htf_arrays[d], htf_swing_low[d], entry, stop, target,
                                                       entry_time, htf_seconds):
                continue
            result = run_trade(market, d, kind, entry, stop, start_index, target)
            if result is None:
                continue
            gross, fill, risk = result
            rows.append({"symbol": symbol, **settings.__dict__, "direction": "sell" if d == -1 else "buy",
                         "entry_time": int(market.time[fill]), "risk_points": risk, "gross_r": gross,
                         "net_r": gross - SPREADS[symbol] / risk})
    return rows


def place_order(market, market5, zone, settings):
    """This function turns an order block into an order with the chosen entry model, or None."""
    if settings.model == "B":
        return entry_model_b(market5, zone, settings.swing_size)
    touch = touch_index(market, zone)
    if touch is None:
        return None
    return entry_model_a(market, zone, touch, limit_entry=settings.model == "A2")


def five_minute_market(minutes, size):
    """This function builds the 5-minute candles from 1-minute candles, with swing lows."""
    return five_minute_market_from(resample(minutes, 5), size)


def five_minute_market_from(five, size):
    """This function wraps 5-minute candles plus the last known swing low for each, in both views."""
    market5 = Market(five)
    market5.known_low = {}
    for d, view in market5.views.items():
        h, l = view.high.to_numpy(), view.low.to_numpy()
        market5.known_low[d] = last_known_swings(swing_points(h, l, size)[1], l, size)
    return market5


def all_settings():
    """This function lists every version tested: 3 models x 3 exits x quality on/off x 3 swing sizes = 54."""
    return [Settings(m, e, q, s) for m, e, q, s in product(("A1", "A2", "B"), ("2.5R", "3R", "liquidity"),
                                                          (True, False), (2, 3, 5))]


if __name__ == "__main__":
    import sys
    OUTPUT_FOLDER.mkdir(exist_ok=True)
    symbols = sys.argv[1:] or list(SPREADS)
    trades = []
    for symbol in symbols:
        trades += test_market(symbol, load_minutes(symbol), all_settings())
        print(f"{symbol}: done, {len(trades):,} trades so far", flush=True)
    pd.DataFrame(trades).to_csv(OUTPUT_FOLDER / "trades.csv", index=False)
