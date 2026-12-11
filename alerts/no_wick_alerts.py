"""Sends a Telegram alert when the no-wick strategy (omarnowick video, 15m, 1:1) sets a new limit order.

Rules and backtest: research/no-wick/RESULTS.md. This script reuses that backtest's own functions
(research/no-wick/improve.py find_setups), so the alert follows exactly the tested video rules.
Run: python3 alerts/no_wick_alerts.py              (add --dry-run to print instead of sending)
     python3 alerts/no_wick_alerts.py --replay 24  (dry run that lists every order of the last 24 hours)
Orders already sent are kept in SENT_FILE (shared with the other alert scripts) so nothing is sent twice.
"""
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "research" / "no-wick"))
import improve  # noqa: E402  (the tested no-wick engine)
from backtest import SPREAD_SHARE, average_ranges  # noqa: E402
from alert_common import DERIV_ADDRESS, JAMAICA, clock, load_sent, save_sent, send_telegram  # noqa: E402
import websockets  # noqa: E402

SECONDS = 900                 # 15-minute candles, the video's forex timeframe.
EST_SHIFT = 5 * 3600          # The forex no-trading zone was tested on the EST clock (UTC-5).
MAX_ORDER_AGE_SECONDS = 60 * 60
FRIEND_CHATS_KEY = "STRATEGY_DESK_NO_WICK_EXTRA_CHAT_IDS"  # Extra Telegram chats (kopi's friend) that also get these alerts.
VIX = {"R_10": "Volatility 10", "R_25": "Volatility 25", "R_50": "Volatility 50", "R_75": "Volatility 75",
       "R_100": "Volatility 100", "1HZ10V": "Volatility 10 (1s)", "1HZ15V": "Volatility 15 (1s)",
       "1HZ25V": "Volatility 25 (1s)", "1HZ30V": "Volatility 30 (1s)", "1HZ50V": "Volatility 50 (1s)",
       "1HZ75V": "Volatility 75 (1s)", "1HZ90V": "Volatility 90 (1s)", "1HZ100V": "Volatility 100 (1s)"}
FOREX = {"frxXAUUSD": "Gold (XAUUSD)"}  # kopi 12-11: only Vix and gold, no currency pairs.
MARKETS = {**VIX, **FOREX}
PROOF = ("Backtest (video rules, 15m): no edge. Vix 49% win, -0.09R a trade after spread; gold 46% win, "
         "loses. Small risk only.")


async def closed_candles(symbol):
    """This function fetches the latest 2,000 closed 15m candles of one market from Deriv."""
    async with websockets.connect(DERIV_ADDRESS, max_size=2**24) as connection:
        for _ in range(10):
            await connection.send(json.dumps({"ticks_history": symbol, "style": "candles", "granularity": SECONDS,
                                              "count": 2000, "end": "latest"}))
            async with asyncio.timeout(60):
                reply = json.loads(await connection.recv())
            if "rate limit" not in reply.get("error", {}).get("message", ""):
                break
            await asyncio.sleep(20)
    if "candles" not in reply:
        raise RuntimeError(reply.get("error", {}).get("message", "no candles"))
    candles = pd.DataFrame(reply["candles"]).rename(columns={"epoch": "time"})
    candles = candles[candles.time % SECONDS == 0][["time", "open", "high", "low", "close"]].astype(float)
    still_forming = candles.time.iloc[-1] + SECONDS > time.time()
    return candles.iloc[:-1] if still_forming else candles


def market_from(symbol, candles):
    """This function builds the backtest's Market from live candles, with the same costs and minimum stop."""
    array = candles[["open", "high", "low", "close"]].to_numpy()
    rows = [tuple(row) for row in array]
    is_forex = symbol.startswith("frx")
    times = candles.time.to_numpy(np.int64) - (EST_SHIFT if is_forex else 0)
    if is_forex:
        pip = 0.1 if "XAU" in symbol else (0.01 if "JPY" in symbol else 0.0001)
        spread = 0.3 if "XAU" in symbol else (0.012 if "JPY" in symbol else 0.00012)
        minimum = [5 * pip] * len(rows)
    else:
        pip, spread = 0.0, SPREAD_SHARE[symbol] * float(np.median(array[:, 3]))
        minimum = [0.5 * value for value in average_ranges(rows)]
    return improve.Market(symbol, times, rows, times, array, SECONDS, np.zeros(len(rows), int), spread, pip,
                          minimum, is_forex)


def order_status(market, setup):
    """This function says what happened to a limit order so far: waiting, filled, gone, cancelled or expired."""
    side, last_bar = setup["side"], setup["bar"] + improve.Rules().max_wait
    for index in range(setup["bar"] + 1, len(market.candles)):
        _, high, low, _ = market.candles[index]
        if index > last_bar or (setup["cancel"] is not None and index > setup["cancel"]):
            return "expired" if index > last_bar else "cancelled"
        if market.forex and improve.in_ntz(market.times[index]):
            return "cancelled"
        if (low <= setup["entry"]) if side > 0 else (high >= setup["entry"]):
            return "filled"
        if (high >= setup["target"]) if side > 0 else (low <= setup["target"]):
            return "gone"
    return "waiting"


def real_time(market, epoch):
    """This function undoes the EST shift for forex so times show on the real clock."""
    return int(epoch) + (EST_SHIFT if market.forex else 0)


def alert_text(name, market, setup, status):
    """This function writes the Telegram message for one order."""
    buying = setup["side"] > 0
    word, icon = ("BUY", "🟢") if buying else ("SELL", "🔴")
    decimals = 3 if not market.forex else (2 if "XAU" in market.name or "JPY" in market.name else 5)
    price = lambda value: f"{value:,.{decimals}f}"  # noqa: E731
    expires = real_time(market, setup["close_time"]) + improve.Rules().max_wait * SECONDS
    action = (f"Place {word} LIMIT now · cancel it at {clock(expires)} if not filled, or if the trend breaks first"
              if status == "waiting" else "Limit already FILLED · trade is open")
    return "\n".join([
        f"{icon} {word} {name}: No-wick 15m (1:1)",
        action,
        f"Entry {price(setup['entry'])} · Stop {price(setup['stop'])} · Target {price(setup['target'])}",
        f"No-wick candle closed {clock(real_time(market, setup['close_time']))} (Jamaica). "
        f"Close any open {'SELL' if buying else 'BUY'} on this market (valid setup against it).",
        PROOF,
    ])


def scan(symbol, sent, dry_run, replay_hours):
    """This function checks one market and alerts each new no-wick order that can still be taken."""
    market = market_from(symbol, asyncio.run(closed_candles(symbol)))
    alerts = 0
    for setup in improve.find_setups(market, improve.Rules()):
        closed_at = real_time(market, setup["close_time"])
        age, status = time.time() - closed_at, order_status(market, setup)
        if replay_hours:
            if age <= replay_hours * 3600:
                print(f"{MARKETS[symbol]} {'BUY' if setup['side'] > 0 else 'SELL'} closed {clock(closed_at)}: "
                      f"entry {setup['entry']} stop {setup['stop']:.5g} target {setup['target']:.5g} -> {status}")
            continue
        key = f"NW:{symbol}:{setup['side']}:{closed_at}"
        if key in sent or age > MAX_ORDER_AGE_SECONDS or status not in ("waiting", "filled"):
            continue
        message = alert_text(MARKETS[symbol], market, setup, status)
        print(message + "\n") if dry_run else send_telegram(message, FRIEND_CHATS_KEY)
        if not dry_run:
            sent[key] = closed_at
        alerts += 1
    return alerts


def main():
    """This function scans every market and reports how many alerts went out."""
    dry_run = "--dry-run" in sys.argv
    replay_hours = float(sys.argv[sys.argv.index("--replay") + 1]) if "--replay" in sys.argv else 0
    sent, alerts = load_sent(), 0
    for symbol in MARKETS:
        try:
            alerts += scan(symbol, sent, dry_run or bool(replay_hours), replay_hours)
        except Exception as error:
            print(f"{symbol}: could not scan ({error})")
    if not (dry_run or replay_hours):
        save_sent(sent)
    print(f"{datetime.now(JAMAICA):%Y-%m-%d %H:%M} scanned {len(MARKETS)} markets, {alerts} no-wick alert(s)")


if __name__ == "__main__":
    main()
