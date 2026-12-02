(function (APA) {
  'use strict';

  // Contract sizes and spreads are typical Deriv MT5 / retail values. They differ between brokers and account
  // types, so every field is editable in Settings → Instruments. demoPrice only seeds the demo random walk.
  // pnlConversion: 'usd-quoted' means one price unit per contract is worth 1 USD;
  // 'usd-base' (USDJPY, USDCAD, USDCHF) means profit lands in the quote currency and is divided by price.
  const DEFAULT_INSTRUMENTS = [
    // Spreads for V30 (1s), V90 (1s), the 1s markets below V75, all Jump indices and Step 300/400/500 are not published
    // figures. They use the nearest listed market's spread as a share of price, so check them on your own account in
    // Settings → Instruments. V15, V30, V90, V150 (1s) and V250 (1s) were removed on 2026-11-30: Deriv's public feed
    // answers "Invalid symbol" for them, so their charts could never load. Boom & Crash (other than 1000), Range Break,
    // Bull/Bear and the baskets other than USD were added on 2026-12-01; their spreads are assumed too.
    volatility('R_10', 'Volatility 10 Index', 3, 6000, 0.6),
    volatility('R_25', 'Volatility 25 Index', 3, 2500, 1.2),
    volatility('R_50', 'Volatility 50 Index', 4, 200, 0.05),
    volatility('R_75', 'Volatility 75 Index', 4, 40000, 25),
    volatility('R_100', 'Volatility 100 Index', 2, 1200, 0.4),
    volatility('1HZ10V', 'Volatility 10 (1s) Index', 2, 9500, 1.2),
    volatility('1HZ15V', 'Volatility 15 (1s) Index', 3, 13700, 1.7),
    volatility('1HZ25V', 'Volatility 25 (1s) Index', 2, 911000, 374),
    volatility('1HZ30V', 'Volatility 30 (1s) Index', 3, 6170, 2.5),
    volatility('1HZ50V', 'Volatility 50 (1s) Index', 2, 202000, 102),
    volatility('1HZ75V', 'Volatility 75 (1s) Index', 2, 3000, 2),
    volatility('1HZ90V', 'Volatility 90 (1s) Index', 3, 30700, 9.3),
    volatility('1HZ100V', 'Volatility 100 (1s) Index', 2, 900, 0.4),
    jump('JD10', 'Jump 10 Index', 88800, 11.2),
    jump('JD25', 'Jump 25 Index', 121000, 49.7),
    jump('JD50', 'Jump 50 Index', 81700, 41),
    jump('JD75', 'Jump 75 Index', 3700, 2.5),
    jump('JD100', 'Jump 100 Index', 35, 0.016),
    step('stpRNG', 'Step Index 100', 7400, 0.1),
    step('stpRNG2', 'Step Index 200', 11600, 0.2),
    step('stpRNG3', 'Step Index 300', 13300, 0.3),
    step('stpRNG4', 'Step Index 400', 9200, 0.4),
    step('stpRNG5', 'Step Index 500', 3800, 0.5),
    boomCrash('BOOM50', 'Boom 50 Index', 3, 101700),
    boomCrash('BOOM99', 'Boom 99 Index', 3, 106500),
    boomCrash('BOOM100', 'Boom 100 Index', 3, 97200),
    boomCrash('BOOM150N', 'Boom 150 Index', 5, 9710),
    boomCrash('BOOM200', 'Boom 200 Index', 3, 101300),
    boomCrash('BOOM300N', 'Boom 300 Index', 3, 485),
    boomCrash('BOOM500', 'Boom 500 Index', 3, 5850),
    boomCrash('BOOM600', 'Boom 600 Index', 3, 5650),
    boomCrash('BOOM900', 'Boom 900 Index', 3, 9300),
    boomCrash('BOOM1000', 'Boom 1000 Index', 3, 15760),
    boomCrash('CRASH50', 'Crash 50 Index', 3, 99900),
    boomCrash('CRASH99', 'Crash 99 Index', 3, 95600),
    boomCrash('CRASH100', 'Crash 100 Index', 3, 93600),
    boomCrash('CRASH150N', 'Crash 150 Index', 5, 9420),
    boomCrash('CRASH200', 'Crash 200 Index', 3, 102400),
    boomCrash('CRASH300N', 'Crash 300 Index', 3, 2590),
    boomCrash('CRASH500', 'Crash 500 Index', 3, 2710),
    boomCrash('CRASH600', 'Crash 600 Index', 3, 21800),
    boomCrash('CRASH900', 'Crash 900 Index', 3, 17200),
    boomCrash('CRASH1000', 'Crash 1000 Index', 3, 5560),
    synthetic('RB100', 'Range Break 100 Index', 'Range Break indices', 1, 48600, 4.9),
    synthetic('RB200', 'Range Break 200 Index', 'Range Break indices', 1, 71900, 7.2),
    synthetic('RDBULL', 'Bull Market Index', 'Bull & Bear', 4, 980, 0.2),
    synthetic('RDBEAR', 'Bear Market Index', 'Bull & Bear', 4, 1010, 0.2),
    {
      symbol: 'frxXAUUSD', name: 'Gold / US Dollar', shortName: 'XAUUSD', group: 'Gold',
      decimals: 2, pipSize: 0.1, contractSize: 100, minLot: 0.01, lotStep: 0.01,
      spread: 0.3, pnlConversion: 'usd-quoted', demoPrice: 2400,
    },
    usdPair('frxEURUSD', 'EURUSD', 'Euro / US Dollar', 'usd-quoted', 1.08),
    usdPair('frxGBPUSD', 'GBPUSD', 'Pound / US Dollar', 'usd-quoted', 1.27),
    usdPair('frxAUDUSD', 'AUDUSD', 'Aussie / US Dollar', 'usd-quoted', 0.66),
    usdPair('frxNZDUSD', 'NZDUSD', 'Kiwi / US Dollar', 'usd-quoted', 0.6),
    usdPair('frxUSDJPY', 'USDJPY', 'US Dollar / Yen', 'usd-base', 150),
    usdPair('frxUSDCAD', 'USDCAD', 'US Dollar / Loonie', 'usd-base', 1.36),
    usdPair('frxUSDCHF', 'USDCHF', 'US Dollar / Franc', 'usd-base', 0.88),
    basket('WLDUSD', 'USD Basket', 1270, 0.02),
    basket('WLDEUR', 'EUR Basket', 1040, 0.02),
    basket('WLDGBP', 'GBP Basket', 1010, 0.02),
    basket('WLDAUD', 'AUD Basket', 910, 0.02),
    basket('WLDXAU', 'Gold Basket', 850000, 17),
  ];

  // This function builds one Deriv synthetic market. synthetic: true marks it as random-number driven.
  function synthetic(symbol, name, group, decimals, demoPrice, spread, contractSize = 1) {
    return {
      symbol, name, shortName: name.replace(' Index', ''), group, synthetic: true,
      decimals, pipSize: Math.pow(10, -decimals), contractSize, minLot: 0.001, lotStep: 0.001,
      spread, pnlConversion: 'usd-quoted', demoPrice,
    };
  }

  // This function builds one Volatility index.
  function volatility(symbol, name, decimals, demoPrice, spread) {
    return synthetic(symbol, name, 'Volatility indices', decimals, demoPrice, spread);
  }

  // This function builds one Jump index. Deriv quotes them to 2 decimals.
  function jump(symbol, name, demoPrice, spread) {
    return synthetic(symbol, name, 'Jump indices', 2, demoPrice, spread);
  }

  // This function builds one Step index. Deriv quotes them to 1 decimal, with a contract size of 10.
  function step(symbol, name, demoPrice, spread) {
    return synthetic(symbol, name, 'Step indices', 1, demoPrice, spread, 10);
  }

  // This function builds one Boom or Crash index. Spread is assumed at 0.01% of price, like Boom 1000's listed figure.
  function boomCrash(symbol, name, decimals, demoPrice) {
    const spread = Number((demoPrice * 0.0001).toFixed(decimals));
    return synthetic(symbol, name, 'Boom & Crash', decimals, demoPrice, spread);
  }

  // This function builds one Deriv basket index (a currency or gold against a basket). Quoted to 3 decimals.
  function basket(symbol, shortName, demoPrice, spread) {
    return {
      symbol, name: `${shortName} Index`, shortName, group: 'Basket indices',
      decimals: 3, pipSize: 0.001, contractSize: 1, minLot: 0.01, lotStep: 0.01,
      spread, pnlConversion: 'usd-quoted', demoPrice,
    };
  }

  function usdPair(symbol, shortName, name, pnlConversion, demoPrice) {
    const isYen = shortName.endsWith('JPY');
    return {
      symbol, name, shortName, group: 'USD pairs',
      decimals: isYen ? 3 : 5, pipSize: isYen ? 0.01 : 0.0001, contractSize: 100000,
      minLot: 0.01, lotStep: 0.01, spread: isYen ? 0.012 : 0.00012, pnlConversion, demoPrice,
    };
  }

  function bySymbol(list, symbol) {
    const found = list.find((instrument) => instrument.symbol === symbol);
    if (!found) throw new Error(`Unknown instrument "${symbol}"`);
    return found;
  }

  /** Account-currency (USD) value of a one-price-unit move on one contract. */
  function usdPerPriceUnit(instrument, price) {
    return instrument.pnlConversion === 'usd-base' ? 1 / price : 1;
  }

  function formatPrice(instrument, price) {
    return Number(price).toFixed(instrument.decimals);
  }

  APA.instruments = { defaults: DEFAULT_INSTRUMENTS, bySymbol, usdPerPriceUnit, formatPrice };
})((globalThis.APA = globalThis.APA || {}));
