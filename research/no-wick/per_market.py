"""Prints the no-wick results market by market (video rules and the best combo), 15m and 5m, after spread."""
import improve as I
import __main__

__main__.Market = I.Market  # The cached market files were saved from improve.py run as a script.


def stats(trades, rr):
    """This function gives trades, win %, total R and the two halves for one market's trades."""
    nets = [t["net"] for t in trades]
    s = I.summarize(nets)
    return f"{s['n']:>5} {s['win'] * 100:5.1f}% {s['total']:+7.1f}R"


def main():
    """This function runs both rule versions on every market and prints one line per market."""
    video, combo = I.Rules(), I.Rules(htf=True, breathing=0.25, session=True)
    for timeframe in ("15m", "5m"):
        print(f"\n=== {timeframe}   market | video rules: trades win total | best combo: trades win total ===")
        for group in ("vix", "forex"):
            markets = I.load_group(group, timeframe)
            first, second = I.evaluate(markets, video)["by_market"], I.evaluate(markets, combo)["by_market"]
            for market in markets:
                print(f"{market.name:<9} | {stats(first[market.name], 1)} | {stats(second[market.name], 1)}")


if __name__ == "__main__":
    main()
