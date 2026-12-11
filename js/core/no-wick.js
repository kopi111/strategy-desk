// No-wick strategy (omarnowick video), 15m, fixed 1:1.
// Same rules as research/no-wick/backtest.py + improve.py find_setups (tests/no-wick.test.mjs checks they agree):
// trend by body-close break of structure, 3-step flip; bullish candle with no bottom wick in an uptrend -> buy limit at
// its open (mirror for sells); stop at the confirmed higher low / lower high + 10% room; target 1:1; fill within 10 candles,
// cancelled by a new break / change of character or if the target prints first. Forex: 5-pip minimum stop, 2 pips early
// when the stop is over 10 pips, no-trading zone 20:45-23:15 UTC. Vix: minimum stop = half the 50-candle average range.
// Backtest: no edge (Vix 49% win, forex and gold 47%, all lose after spread). Shown for watching, not as proof.
((APA) => {
  const SECONDS = 900;
  const MAX_WAIT = 10;
  const BREATHING = 0.1;
  const SWING = 2;
  const NTZ_UTC = [20 * 60 + 45, 23 * 60 + 15];
  const PROOF = 'Backtest (video rules, 15m): no edge. Vix 49% win, -0.09R a trade after spread; gold and forex 47%, lose.';

  /** Reads the trend the video's way: body-close break of structure, confirmed higher low / lower high, 3-step flip. */
  class Structure {
    constructor(candles) {
      this.candles = candles;
      this.trend = 0;
      this.extreme = null;
      this.extremeIndex = 0;
      this.protected = null;
      this.flip = null;
      this.events = [];
    }

    /** The deepest pullback between two candles: the higher low (uptrend) or lower high (downtrend). */
    pullbackExtreme(start, end, side) {
      let value = side > 0 ? Infinity : -Infinity;
      for (let i = start; i <= end; i++) value = side > 0 ? Math.min(value, this.candles[i].low) : Math.max(value, this.candles[i].high);
      return value;
    }

    /** Stores the new trend extreme at the break candle's wick. */
    setExtreme(index, side) {
      const candle = this.candles[index];
      this.extreme = side > 0 ? candle.high : candle.low;
      this.extremeIndex = index;
    }

    /** Updates the trend with one closed candle and logs breaks of structure and changes of character. */
    step(index) {
      const candle = this.candles[index];
      const bodyHigh = Math.max(candle.open, candle.close);
      const bodyLow = Math.min(candle.open, candle.close);
      if (this.trend === 0) { this.seed(index); return; }
      const side = this.trend;
      const beyond = side > 0 ? bodyHigh > this.extreme : bodyLow < this.extreme;
      if (this.flip === null && beyond) {
        this.protected = this.pullbackExtreme(this.extremeIndex, index, side);
        this.setExtreme(index, side);
        this.events.push([index, 'bos']);
        return;
      }
      if (this.flip === null) {
        if ((side > 0 && candle.high > this.extreme) || (side < 0 && candle.low < this.extreme)) {
          this.extreme = side > 0 ? candle.high : candle.low;
          this.extremeIndex = index;
        }
        const broke = side > 0 ? bodyLow < this.protected : bodyHigh > this.protected;
        if (broke) {
          this.flip = { level: side > 0 ? candle.low : candle.high, index, pulled: false };
          this.events.push([index, 'choch']);
        }
        return;
      }
      this.advanceFlip(index, side, bodyHigh, bodyLow, candle);
    }

    /** Runs steps 2 and 3 of a reversal: a failed retest, then a break the new way. */
    advanceFlip(index, side, bodyHigh, bodyLow, candle) {
      const flip = this.flip;
      if ((side > 0 && bodyHigh > this.extreme) || (side < 0 && bodyLow < this.extreme)) {
        this.flip = null;
        this.protected = this.pullbackExtreme(this.extremeIndex, index, side);
        this.setExtreme(index, side);
        this.events.push([index, 'bos']);
        return;
      }
      const newExtreme = side > 0 ? candle.low < flip.level : candle.high > flip.level;
      if (!flip.pulled && newExtreme) {
        flip.level = side > 0 ? candle.low : candle.high;
        flip.index = index;
        return;
      }
      if (!flip.pulled && index - flip.index >= SWING) flip.pulled = true;
      const brokeNewWay = side > 0 ? bodyLow < flip.level : bodyHigh > flip.level;
      if (flip.pulled && brokeNewWay) {
        this.trend = -side;
        this.protected = this.pullbackExtreme(flip.index, index, -side);
        this.setExtreme(index, -side);
        this.flip = null;
        this.events.push([index, 'bos']);
      }
    }

    /** Starts the trend from the first 50 candles: whichever extreme the close broke. */
    seed(index) {
      if (index < 50) return;
      let top = -Infinity;
      let bottom = Infinity;
      for (let i = index - 50; i < index; i++) { top = Math.max(top, this.candles[i].high); bottom = Math.min(bottom, this.candles[i].low); }
      const close = this.candles[index].close;
      if (close > top) { this.trend = 1; this.protected = bottom; this.setExtreme(index, 1); }
      else if (close < bottom) { this.trend = -1; this.protected = top; this.setExtreme(index, -1); }
    }
  }

  /** Says if a candle is a bullish no-bottom-wick (1), a bearish no-top-wick (-1), or neither (0). */
  function noWickSide(candle) {
    if (candle.close > candle.open && candle.open === candle.low) return 1;
    if (candle.close < candle.open && candle.open === candle.high) return -1;
    return 0;
  }

  /** The rolling 50-candle average high-low range at every candle. */
  function averageRanges(candles, bars = 50) {
    const out = [];
    let total = 0;
    candles.forEach((candle, index) => {
      total += candle.high - candle.low;
      if (index >= bars) total -= candles[index - bars].high - candles[index - bars].low;
      out.push(total / Math.min(index + 1, bars));
    });
    return out;
  }

  /** Says if a time (epoch seconds) is inside the forex no-trading zone. */
  function inNoTradingZone(time) {
    const minute = Math.floor((time % 86400) / 60);
    return minute >= NTZ_UTC[0] && minute < NTZ_UTC[1];
  }

  /** Market costs and limits: forex/gold use pips, Vix uses half the average range as the minimum stop. */
  function marketRules(instrument) {
    const symbol = instrument.symbol;
    const forex = symbol.startsWith('frx');
    if (!forex) return { forex, pip: 0 };
    return { forex, pip: symbol.includes('XAU') ? 0.1 : symbol.includes('JPY') ? 0.01 : 0.0001 };
  }

  /** Lists every valid no-wick limit order on closed 15m candles, with the bar where it was cancelled (if any). */
  function findSetups(candles, instrument) {
    const { forex, pip } = marketRules(instrument);
    const ranges = averageRanges(candles);
    const structure = new Structure(candles);
    const setups = [];
    candles.forEach((candle, index) => {
      const eventsBefore = structure.events.length;
      structure.step(index);
      const last = setups[setups.length - 1];
      if (structure.events.length > eventsBefore && last && last.cancel === null && index > last.bar) last.cancel = index;
      const side = noWickSide(candle);
      if (!side || side !== structure.trend || structure.flip !== null) return;
      if (forex && (inNoTradingZone(candle.time) || inNoTradingZone(candle.time + SECONDS - 60))) return;
      const setup = build(candle, side, structure.protected, forex ? 5 * pip : 0.5 * ranges[index], forex, pip, index);
      if (!setup) return;
      if (last && last.cancel === null) last.cancel = index;
      setups.push(setup);
    });
    return setups;
  }

  /** Sets entry, stop and target for one setup, with the minimum stop and the 2-pips-early entry. */
  function build(candle, side, protectedLevel, minimumRisk, forex, pip, index) {
    let entry = candle.open;
    const distance = (entry - protectedLevel) * side;
    if (distance <= 0 || distance < minimumRisk) return null;
    const stop = entry - side * distance * (1 + BREATHING);
    if (forex && distance > 10 * pip) entry += side * 2 * pip;
    const risk = (entry - stop) * side;
    return { bar: index, time: candle.time, side, entry, stop, target: entry + side * risk, risk, cancel: null, closeTime: candle.time + SECONDS };
  }

  /** Follows each order on the 15m candles: waiting, gone, cancelled, expired, or filled then won / lost / open. */
  function replay(candles, setups, instrument) {
    const { forex } = marketRules(instrument);
    return setups.map((setup) => ({ ...setup, ...follow(candles, setup, forex) }));
  }

  /** Works out what happened to one order; a candle touching both stop and target counts as a loss. */
  function follow(candles, setup, forex) {
    const side = setup.side;
    const lastBar = setup.bar + MAX_WAIT;
    let filled = null;
    for (let i = setup.bar + 1; i < candles.length; i++) {
      const { high, low, time } = candles[i];
      if (filled === null) {
        if (i > lastBar) return { status: 'expired' };
        if (setup.cancel !== null && i > setup.cancel) return { status: 'cancelled' };
        if (forex && inNoTradingZone(time)) return { status: 'cancelled' };
        if (side > 0 ? low <= setup.entry : high >= setup.entry) {
          filled = time;
          if (side > 0 ? low <= setup.stop : high >= setup.stop) return { status: 'lost', filled, exitTime: time };
          continue;
        }
        if (side > 0 ? high >= setup.target : low <= setup.target) return { status: 'gone' };
        continue;
      }
      if (side > 0 ? low <= setup.stop : high >= setup.stop) return { status: 'lost', filled, exitTime: time };
      if (side > 0 ? high >= setup.target : low <= setup.target) return { status: 'won', filled, exitTime: time };
    }
    return { status: filled === null ? 'waiting' : 'open', filled, expires: setup.closeTime + MAX_WAIT * SECONDS };
  }

  /** Fetches closed 15m candles for one market and works out the orders; the newest live one is the card's state. */
  async function forMarket(market, instrument, nowSeconds = Math.floor(Date.now() / 1000)) {
    const candles = APA.candles.closedOnly(await market.chartCandles(instrument.symbol, SECONDS, 1500), SECONDS, nowSeconds);
    if (!candles.length) return { orders: [], live: null, error: 'Deriv sent no candles.' };
    const orders = replay(candles, findSetups(candles, instrument), instrument);
    const live = [...orders].reverse().find((order) => order.status === 'waiting' || order.status === 'open') || null;
    return { orders, live, proof: PROOF };
  }

  APA.noWick = { SECONDS, MAX_WAIT, PROOF, Structure, noWickSide, findSetups, replay, forMarket, inNoTradingZone };
})((globalThis.APA = globalThis.APA || {}));
