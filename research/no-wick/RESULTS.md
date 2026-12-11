# No-wick strategy (omarnowick, YouTube yl-nurM6Qgk) on Deriv Vix — 2026-12-10

Video claim: 85% win at fixed 1:1 (forex 15m, futures 5m). The on-screen live backtest was 10 trades, 8 wins and 2 losses,
with trades skipped or counted as break-even by eye ("stop too big", "not confident", "choppy").

Rules coded as stated: trend by body-close BOS, 3-step flip (CHoCH, then a failed retest, then a BOS the other way), bullish no-bottom-wick
(open==low) in an uptrend -> buy limit at its open (bearish mirror), fill within 10 candles, cancel on new BOS/CHoCH or if TP
hits first, SL = confirmed HL/LH + breathing room, TP 1:1, min stop, exit on a valid setup against us. No NTZ/news on synthetics.
Data: 1 year of Deriv candles, 18 Vix markets (fvg-return/data). Spreads = Desk table. A candle that hits both SL and TP counts as a loss.

| | trades | win | gross | net |
|---|---|---|---|---|
| Random walk (control) | 406 | 49.5% | +0.001R | — |
| 5m all markets | 13,983 | 48.3% | -0.027R | -0.159R (t -18.8), 1/18 markets up |
| 15m all markets | 2,914 | 49.0% | -0.017R | -0.091R (t -4.9), 3/18 markets up |

24 versions (breathing room 0/10/25%, min stop 0.25/1.0 x avg range, with/without the early exit) on 5m and 15m: win 47.0–50.4%,
all lose after spread. No-wick candles are ~2% of candles on Vix (open is the first tick, so this just happens by chance).

Verdict: no edge on Vix. Win rate = coin flip at 1:1; the spread makes it lose. Nothing like 85%.
Files: backtest.py, output.txt, variants.txt.

## "Make it better" round — 2026-12-10 (improve.py, combine.py; out-forex.txt, out-vix.txt, out-combine.txt)
Method from Desktop/Trading/strategy-improvement-prompt.txt: one change at a time, picked on the FIRST half, checked on the SECOND;
win = made money after spread; fills/exits on 1m (forex, HistData Oct 2023–Sep 2026, 8 pairs) / 5m (Vix, 1y, 18 markets).
Ideas tried (12 per market group): target 0.5/0.75/1.5R, 1h trend agrees, first no-wick after BOS, 25% breathing room,
London+NY only, no Omar entry; combo (1h trend + 25% room + session); combo at 0.5R; 1h signals; 1h + wider stop.

Best of each (net after spread):
| version | trades | win | need | total | 1st half | 2nd half |
|---|---|---|---|---|---|---|
| Forex 15m video rules | 5,376 | 46.8% | 50% | -499R | -232R | -267R |
| Forex 15m combo 0.5R | 957 | 62.4% | 66.7% | -25R | -36R | +12R |
| Vix 15m video rules | 2,709 | 49.1% | 50% | -232R | -84R | -148R |
| Vix 15m combo | 1,256 | 51.4% | 50% | -47R | +14R (t 0.6) | -61R (t -2.4) |
| Vix 15m combo 0.5R | 858 | 69.2% | 66.7% | -16R | +10R | -26R |
| Vix 1h video rules | 362 | 50.0% | 50% | -12R | -14R | +3R |
No version made money in both halves. 0.5R targets raise the win rate to 62–69% but it stays below the break-even rate.
Filters only cut trades (less spread paid); they don't add an edge. Before spread every set is ~0 (-0.016 to -0.028R/trade).

Audit (reality-checker): no look-ahead. Caveats: Vix 5m does not credit a target on the fill candle (upper bound still -1,035R);
forex trades are force-closed at the NTZ daily (adds spread, no edge change); setups during an open trade are dropped.
Verdict: NO EDGE on Vix or forex. Nothing to put in Pine / the watcher. Don't trust the 8/10 on-screen backtest in the video.

## Per market (2026-12-11, per_market.py → out-per-market.txt)
Deriv's live feed has no Volatility 35. It lists 13 Vix markets; all 13 were tested, plus R_15, R_30, R_90, 1HZ150V and 1HZ250V, which are no longer listed.
Gold (XAUUSD): 15m video rules −49.5R (476 trades, 46.2%), combo −1.9R; 5m −199R / −51R. Loses.
Positive markets checked by half: none has t>2 in both halves. 1HZ250V 5m +68R (t 2.6) then −31R; R_75 15m combo +10.5R then +0.8R;
1HZ90V 15m +5.6/+4.5R (t ~0.7, ~55 trades per half) = not proof. With 26 markets × 2 versions, a few positive ones by chance is expected.
