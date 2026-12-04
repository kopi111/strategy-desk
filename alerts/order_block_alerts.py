"""Sends a Telegram alert when the Smart Risk order-block strategy (30m + 5m, 2.5R) gives a trade on a Step index.

Rules and backtest: research/step-order-blocks/RESULTS.md (model B, all quality checks, swing size 3, target 2.5R).
This script reuses that backtest's own functions, so the alert follows exactly the tested rules.
Run: python3 alerts/order_block_alerts.py              (add --dry-run to print instead of sending)
     python3 alerts/order_block_alerts.py --replay 72  (dry run that lists every order of the last 72 hours)
Orders already sent are kept in SENT_FILE (shared with trade-alerts.mjs) so the same order is never sent twice.
"""
import asyncio
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import websockets

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "research" / "step-order-blocks"))
import backtest  # noqa: E402  (the tested strategy engine)

DERIV_ADDRESS = "wss://api.derivws.com/trading/v1/options/ws/public?app_id=1089"
MARKETS = {"stpRNG": "Step 100", "stpRNG2": "Step 200", "stpRNG3": "Step 300", "stpRNG4": "Step 400",
           "stpRNG5": "Step 500"}
SETTINGS = backtest.Settings(model="B", exit="2.5R", quality=True, swing_size=3)
REWARD = 2.5
PAGE_SIZE = 2000
MAX_ORDER_AGE_SECONDS = 2 * 60 * 60
KEEP_SENT_SECONDS = 7 * 24 * 60 * 60
SENT_FILE = Path(os.environ.get("SENT_FILE", HERE / ".sent-trades.json"))
CREDENTIALS_FILE = Path.home() / ".credentials" / "all-projects.env"
TOKEN_KEY = "STRATEGY_DESK_TELEGRAM_BOT_TOKEN"
CHAT_ID_KEY = "STRATEGY_DESK_TELEGRAM_CHAT_ID"
JAMAICA = ZoneInfo("America/Jamaica")


async def closed_candles(connection, symbol, seconds):
    """This function fetches the latest 2,000 candles of one size and drops the one still forming."""
    for _ in range(10):
        await connection.send(json.dumps({"ticks_history": symbol, "style": "candles", "granularity": seconds,
                                          "count": PAGE_SIZE, "end": "latest"}))
        async with asyncio.timeout(60):
            reply = json.loads(await connection.recv())
        if "rate limit" not in reply.get("error", {}).get("message", ""):
            break
        await asyncio.sleep(20)  # Deriv's rate limit clears after a short wait.
    if "candles" not in reply:
        raise RuntimeError(reply.get("error", {}).get("message", "no candles"))
    candles = pd.DataFrame(reply["candles"]).rename(columns={"epoch": "time"})
    candles = candles[candles.time % seconds == 0][["time", "open", "high", "low", "close"]]
    still_forming = candles.time.iloc[-1] + seconds > time.time()
    return candles.iloc[:-1] if still_forming else candles


async def market_candles(symbol):
    """This function fetches the 30m, 5m and 1m candles one market needs."""
    async with websockets.connect(DERIV_ADDRESS, max_size=2**24) as connection:
        return [(await closed_candles(connection, symbol, seconds)).reset_index(drop=True) for seconds in (1800, 300, 60)]


def find_orders(thirty, five, minutes):
    """This function runs the tested rules and returns every limit order they placed, in real prices."""
    size = SETTINGS.swing_size
    market5 = backtest.five_minute_market_from(five, size)
    market1 = backtest.Market(minutes)
    htf_arrays = {d: {k: v[k].to_numpy() for k in ("time", "high", "low")} for d, v in ((-1, thirty),
                                                                                      (1, backtest.flip(thirty)))}
    htf_swing_low = {d: backtest.swing_points(a["high"], a["low"], size)[1] for d, a in htf_arrays.items()}
    orders = []
    for zone in backtest.all_zones(thirty, size, SETTINGS.quality, 1800):
        order = backtest.entry_model_b(market5, zone, size)
        if order is None:
            continue
        _, entry, stop, placed = order
        d = zone.direction
        target = entry - REWARD * (stop - entry)
        if stop <= entry or not backtest.room_to_target(SETTINGS, htf_arrays[d], htf_swing_low[d], entry, stop,
                                                        target, placed, 1800):
            continue
        status = order_status(market1, d, entry, stop, target, placed)
        sign = 1 if d == -1 else -1  # Bullish orders were worked out on flipped prices.
        orders.append({"direction": "SELL" if d == -1 else "BUY", "entry": sign * entry, "stop": sign * stop,
                       "target": sign * target, "placed": placed, **status})
    return orders


def order_status(market1, direction, entry, stop, target, placed):
    """This function says what happened to a limit order so far: waiting, running, won, lost, expired or cancelled."""
    o, h, l, c = market1.arrays[direction]
    start = market1.index_at(placed)
    expires = placed + backtest.LIMIT_LIFE_MINUTES * 60
    last = len(h)
    fill = next((i for i in range(start, min(start + backtest.LIMIT_LIFE_MINUTES, last)) if h[i] >= entry), None)
    if fill is None:
        if l[start:last].min(initial=float("inf")) <= target:
            return {"status": "cancelled", "expires": expires}  # Target reached before the limit filled.
        return {"status": "waiting" if time.time() < expires else "expired", "expires": expires}
    if l[start:fill].min(initial=float("inf")) <= target:
        return {"status": "cancelled", "expires": expires}
    hits_stop = (h[fill:last] >= stop).nonzero()[0]
    hits_target = (l[fill:last] <= target).nonzero()[0]
    first_stop = hits_stop[0] if len(hits_stop) else None
    first_target = hits_target[0] if len(hits_target) else None
    if first_stop is not None and (first_target is None or first_stop <= first_target):
        result = "lost"
    elif first_target is not None:
        result = "won"
    else:
        result = "running"
    return {"status": result, "filled": int(market1.time[fill]), "expires": expires}


def clock(epoch):
    """This function shows a time in Jamaica time, like 'Dec 4, 2:35 PM'."""
    return datetime.fromtimestamp(epoch, JAMAICA).strftime("%b %-d, %-I:%M %p")


def alert_text(name, order, price_now):
    """This function writes the Telegram message for one order."""
    icon = "🟢" if order["direction"] == "BUY" else "🔴"
    if order["status"] == "waiting":
        action = f"Place {order['direction']} LIMIT now · cancel it at {clock(order['expires'])} if not filled"
    else:
        action = f"Limit already FILLED at {clock(order['filled'])} · trade still open"
    return "\n".join([
        f"{icon} {order['direction']} {name}: Order Block 30m + 5m (2.5R)",
        action,
        f"Entry {order['entry']:.1f} · Stop {order['stop']:.1f} · Target {order['target']:.1f}",
        f"Price now {price_now:.1f} · order set {clock(order['placed'])} (Jamaica)",
        "Backtest: 25 trades in a year on Step 100–500, 52% won, +20R, but it lost in Jul–Dec. Step indices are random. "
        "Small risk only.",
    ])


def send_telegram(message):
    """This function sends one message to kopi's bot; the token never appears in errors."""
    token, chat_id = telegram_credentials()
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=30).read()
    except Exception as error:
        raise RuntimeError(f"Telegram refused the message ({type(error).__name__})") from None


def telegram_credentials():
    """This function reads the bot token and chat id from the environment, or else the credentials file."""
    values = dict(os.environ)
    if TOKEN_KEY not in values and CREDENTIALS_FILE.exists():
        lines = (line.split("=", 1) for line in CREDENTIALS_FILE.read_text().splitlines() if "=" in line)
        values.update({key.strip(): value.strip().strip('"') for key, value in lines})
    return values[TOKEN_KEY], values[CHAT_ID_KEY]


def load_sent():
    """This function reads the list of alerts already sent."""
    return json.loads(SENT_FILE.read_text()) if SENT_FILE.exists() else {}


def save_sent(sent):
    """This function saves the sent list, dropping entries older than a week."""
    cutoff = time.time() - KEEP_SENT_SECONDS
    SENT_FILE.write_text(json.dumps({k: v for k, v in sent.items() if v > cutoff}, indent=2))


def scan(symbol, sent, dry_run, replay_hours):
    """This function checks one market and alerts each new order that can still be taken."""
    thirty, five, minutes = asyncio.run(market_candles(symbol))
    alerts = 0
    for order in find_orders(thirty, five, minutes):
        age = time.time() - order["placed"]
        if replay_hours:
            if age <= replay_hours * 3600:
                print(f"{MARKETS[symbol]} {order['direction']} set {clock(order['placed'])}: entry {order['entry']:.1f} "
                      f"stop {order['stop']:.1f} target {order['target']:.1f} -> {order['status']}")
            continue
        key = f"OB:{symbol}:{order['direction']}:{order['placed']}"
        if key in sent or age > MAX_ORDER_AGE_SECONDS or order["status"] not in ("waiting", "running"):
            continue
        message = alert_text(MARKETS[symbol], order, minutes.close.iloc[-1])
        print(message + "\n") if dry_run else send_telegram(message)
        if not dry_run:
            sent[key] = order["placed"]
        alerts += 1
    return alerts


def main():
    """This function scans every Step index and reports how many alerts went out."""
    dry_run = "--dry-run" in sys.argv
    replay_hours = float(sys.argv[sys.argv.index("--replay") + 1]) if "--replay" in sys.argv else 0
    sent = load_sent()
    alerts = 0
    for symbol in MARKETS:
        try:
            alerts += scan(symbol, sent, dry_run or bool(replay_hours), replay_hours)
        except Exception as error:
            print(f"{symbol}: could not scan ({error})")
    if not (dry_run or replay_hours):
        save_sent(sent)
    print(f"{datetime.now(JAMAICA):%Y-%m-%d %H:%M} scanned {len(MARKETS)} Step markets, {alerts} order-block alert(s)")


if __name__ == "__main__":
    main()
