# Smart Risk "high-quality order block" strategy on Deriv Step indices (2026-12-03)

Video: *How to Trade Order Blocks Like a PRO (Even With ZERO Experience)*, Smart Risk, https://youtu.be/1AzedMTVSJU (17:09).
Transcript (local Whisper, YouTube subtitles were rate-limited): `video-transcript.txt`.

**Verdict: no edge.** The video's own setup (all quality checks, 2.5R / 3R) is break-even or losing after spread on the
15m + 1m models. The 30m + 5m model looked good on very few trades, but all of that profit came in the first half of the
year and it lost in the second half. Step indices are a fair random walk of equal steps (checked: 1-minute moves have no
memory, lag-1 correlation −0.001), so no chart pattern can predict them.

## Data
- Deriv public feed, 1-minute candles, 2025-12-03 → 2026-12-03, Step 100/200/300/400/500 (`stpRNG`…`stpRNG5`),
  525,588 candles each. 5m/15m/30m are built from the 1m. `fetch_data.py` (feed caps pages at 2,000 and rate-limits).
- Spread charged once per trade: Step 100 = 0.1 (Deriv); 200–500 = 0.2–0.5 ASSUMED (same as the Desk).

## Rules as coded (bearish shown; bullish is the mirror)
1. **Sweep (15m for model A, 30m for model B):** a candle's high goes above the last confirmed swing high and it
   closes back below it.
2. **Break of structure:** within 20 candles, a candle **body closes** below the last confirmed swing low, with no
   new high above the sweep candle first.
3. **Order block:** the last up-close candle (or run of them) before the drop; zone = its high to low. Tradable for 96
   candles; one trade per zone.
4. **Quality checks** (version "quality = True"): (a) a fair value gap in the drop away from the OB; (b) the OB candle
   took the previous candle's high; (c) body-close break (always on); (d) an untaken higher-timeframe swing low sits at
   or beyond the target (room to the target).
5. **Model A1 (15m + 1m, option 1):** after price touches the OB, wait up to 2 h for a 1m close below a bullish 1m gap
   (inversion FVG). Sell at the next 1m open. Stop = highest high since the touch.
   **Model A2 (option 2):** same, but sell limit at the inverted gap's lower edge (cancelled after 60 min).
6. **Model B (30m + 5m):** after price touches the 30m OB, wait up to 2 h for a 5m close below the last 5m swing low
   (structure shift); find the 5m OB (with checks a + b); sell limit at its lower edge; stop = highest high since touch.
7. **Exits:** 2.5R, 3R (video), or "liquidity" = nearest untaken higher-timeframe swing low at least 1R away.
8. Filled and managed on 1m candles; stop counted first if stop and target are in the same candle; closed after 3 days.
9. Grid = 3 models × 3 exits × quality on/off × swing size 2/3/5 = 54 versions.

## Results (all five Step indices, one year, after spread)
Video default (quality on, swing size 3):

| Model | Exit | Trades | Win % | Net R/trade | Net R total | t | 1st half | 2nd half | Markets up |
|---|---|---|---|---|---|---|---|---|---|
| A1 15m+1m market | 2.5R | 1,170 | 30.4 | +0.017 | +19.7 | 0.36 | +21.3 | −1.5 | 3/5 |
| A1 15m+1m market | 3R | 1,093 | 26.0 | −0.009 | −10.4 | −0.18 | +39.9 | −50.3 | 2/5 |
| A2 15m+1m limit | 2.5R | 1,073 | 29.5 | −0.027 | −28.9 | −0.55 | −20.6 | −8.3 | 1/5 |
| A2 15m+1m limit | 3R | 1,060 | 25.5 | −0.043 | −45.5 | −0.80 | −0.8 | −44.7 | 1/5 |
| B 30m+5m limit | 2.5R | 25 | 52.0 | +0.80 | +20.0 | 2.2 | +23.3 | −3.2 | 5/5 |
| B 30m+5m limit | 3R | 15 | 53.3 | +1.11 | +16.7 | 2.1 | +16.9 | −0.2 | 3/4 |

- Break-even win rate: 28.6% at 2.5R, 25% at 3R. Model A sits right on it. That is what a coin gives.
- **Random-entry control** (`control.py`, 100,000 random trades, same stop sizes and targets): +0.001R gross, −0.052R
  net per trade. The engine adds no hidden edge; model A is no better than random entries.
- **Luck check** (`luck_check.py`, all 54 versions on 40 shuffled histories): the real best version (+136R, A1 3R no
  quality, swing 5) was beaten by the best version on 11 of 40 shuffles. Real: 21/54 versions up; shuffles: median 10/54.
- **Model B looked good but does not hold:** swing size 3 beat 38–40 of 40 shuffles, but
  - only 15–47 trades in a year across 5 markets (≈ 2–4 a month in total);
  - 17 of 18 B versions made their money in Dec–Jun and lost in Jul–Dec; every one lost in Oct–Dec 2026;
  - swing size 2 versions lose (−19.8R, −8.3R, −13.5R …);
  - with 54 versions tried, a few at the top 2.5% of shuffles is expected by chance.

## Files
`fetch_data.py` (download), `backtest.py` (engine + grid, ~26 s), `summarize.py` → `output/summary.csv`,
`control.py` (random entries), `luck_check.py` (~5 min on 16 cores) → `output/luck_check.csv`.
`data/` and `output/` are gitignored (102 MB).
