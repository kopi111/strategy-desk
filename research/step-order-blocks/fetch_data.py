"""Downloads one year of 1-minute candles for the five Step indices from Deriv.

The 5m, 15m and 30m candles used by the backtest are built from these, so every timeframe shares one source.
Run: python3 fetch_data.py [symbol ...]
"""
import asyncio
import json
import sys
import time
from pathlib import Path

import pandas as pd
import websockets

HERE = Path(__file__).parent
OUTPUT_FOLDER = HERE / "data"
DERIV_ADDRESS = "wss://api.derivws.com/trading/v1/options/ws/public?app_id=1089"
MARKETS = ("stpRNG", "stpRNG2", "stpRNG3", "stpRNG4", "stpRNG5")
PAGE_SIZE = 2000  # The new Deriv feed returns at most 2,000 candles a page.
ONE_YEAR_SECONDS = 365 * 24 * 3600


RATE_LIMIT_WAIT_SECONDS = 30
RATE_LIMIT_TRIES = 20


async def ask(connection, request):
    """This function sends one request and returns Deriv's reply, waiting out rate limits and failing on other errors."""
    for _ in range(RATE_LIMIT_TRIES):
        await connection.send(json.dumps(request))
        async with asyncio.timeout(60):
            reply = json.loads(await connection.recv())
        message = reply.get("error", {}).get("message", "")
        if "rate limit" not in message:
            break
        await asyncio.sleep(RATE_LIMIT_WAIT_SECONDS)
    if "error" in reply:
        raise RuntimeError(reply["error"].get("message"))
    return reply


async def one_year_of_minutes(symbol):
    """This function pages backwards from now until a year is covered or Deriv has no older candles."""
    oldest_wanted = time.time() - ONE_YEAR_SECONDS
    rows, end, previous_earliest = {}, "latest", float("inf")
    async with websockets.connect(DERIV_ADDRESS, max_size=2**24) as connection:
        while True:
            reply = await ask(connection, {"ticks_history": symbol, "style": "candles", "granularity": 60,
                                           "count": PAGE_SIZE, "end": end})
            candles = reply.get("candles", [])
            for candle in candles:
                rows[candle["epoch"]] = candle
            earliest = candles[0]["epoch"] if candles else None
            # Deriv stops at its oldest candle, then starts again from today, so stop at an empty or repeated page.
            if not earliest or earliest <= oldest_wanted or earliest >= previous_earliest:
                break
            previous_earliest, end = earliest, earliest - 1
    return pd.DataFrame(rows.values()).rename(columns={"epoch": "time"})[["time", "open", "high", "low", "close"]]


def save(symbol):
    """This function downloads one market, drops the unfinished last candle and writes it to data/."""
    candles = asyncio.run(one_year_of_minutes(symbol)).sort_values("time").iloc[:-1]
    # Keep only candles that start exactly on a minute (Deriv adds an odd :59 row at page edges).
    candles = candles[candles.time % 60 == 0]
    candles.to_csv(OUTPUT_FOLDER / f"{symbol}_1m.csv", index=False)
    first, last = (pd.to_datetime(candles.time.iloc[i], unit="s") for i in (0, -1))
    print(f"{symbol}: {len(candles):,} one-minute candles, {first} to {last} UTC")


if __name__ == "__main__":
    for market in sys.argv[1:] or MARKETS:
        # A market already saved with more than 300 days is skipped, so a rerun only fetches what is missing.
        saved = OUTPUT_FOLDER / f"{market}_1m.csv"
        if saved.exists() and len(pd.read_csv(saved)) > 300 * 1440:
            print(f"{market}: already saved")
            continue
        save(market)
