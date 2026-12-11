// No-wick strategy on the chart page: markers on past setups, lines for the live limit order, and a card.
// Adds its methods to the chart view (js/ui/views/chart.js), which calls loadNoWick() whenever candles load.
(function (APA) {
  'use strict';

  const { $, escapeHtml, format } = APA.ui;
  const COLORS = { buy: '#059669', sell: '#dc2626', setup: '#7c3aed', entry: '#1d4ed8', stop: '#dc2626', target: '#059669' };
  const DASHED = 2;
  const word = (side) => (side > 0 ? 'BUY' : 'SELL');

  const methods = {
    /** Builds the show/hide button and the card once, beside the APA ones. */
    prepareNoWick() {
      const apaButton = $('[data-action="toggle-apa-confirm"]', this.section);
      apaButton.insertAdjacentHTML('afterend', '<button type="button" class="range-link" data-action="toggle-no-wick"></button>');
      $('[data-slot="apa-card"]', this.section).insertAdjacentHTML('afterend', '<div class="trade-card no-wick-card" data-slot="no-wick-card" hidden></div>');
      this.section.addEventListener('click', (event) => {
        if (!event.target.closest('[data-action="toggle-no-wick"]')) return;
        this.app.settings.chart.showNoWick = !this.app.settings.chart.showNoWick;
        APA.settings.save(this.app.settings);
        this.syncNoWickButton();
        this.loadNoWick();
      });
      this.noWickMarkers = [];
      this.syncNoWickButton();
    },

    /** Works out the no-wick orders for this market on live 15m candles. */
    async loadNoWick() {
      const symbol = this.app.symbol;
      if (!this.chart || this.isLoadingNoWick) return;
      if (!this.app.settings.chart.showNoWick) { this.showNoWick(null, symbol); return; }
      if (this.app.market.status.kind !== 'live') { this.showNoWick({ error: 'No-wick signals only run on live Deriv prices.' }, symbol); return; }
      this.isLoadingNoWick = true;
      this.showNoWick({ error: 'Checking this market…' }, symbol);
      try {
        const result = await APA.noWick.forMarket(this.app.market, this.app.instrument(symbol));
        if (symbol === this.app.symbol) this.showNoWick(result, symbol);
      } catch (error) {
        console.warn('[chart] could not work out the no-wick signals', error);
        if (symbol === this.app.symbol) this.showNoWick({ error: 'Could not check no-wick signals: Deriv did not answer.' }, symbol);
      } finally {
        this.isLoadingNoWick = false;
        if (symbol !== this.app.symbol) this.loadNoWick();
      }
    },

    /** Draws the lines and markers and fills the card. A null result hides everything. */
    showNoWick(result, symbol) {
      const card = $('[data-slot="no-wick-card"]', this.section);
      const isShown = Boolean(result) && this.app.settings.chart.showNoWick;
      card.hidden = !isShown;
      if (!isShown || result.error) {
        this.chart.setLineGroup('no-wick', []);
        this.noWickMarkers = [];
        this.applyMarkers();
        if (isShown) card.innerHTML = `<strong>No-wick 15m</strong><span>${escapeHtml(result.error)}</span>`;
        return;
      }
      const instrument = this.app.instrument(symbol);
      const price = (value) => format.price(instrument, value);
      this.chart.setLineGroup('no-wick', this.noWickLines(result.live));
      this.noWickMarkers = this.noWickMarkersFor(result.orders);
      this.applyMarkers();
      card.innerHTML = `${this.noWickCardText(result.live, price)}
        <small class="proof-lost">${escapeHtml(result.proof)} Closed 15m candles only.</small>`;
    },

    /** Lines for the live order: dashed while the limit waits, solid once it has filled. */
    noWickLines(order) {
      if (!order) return [];
      const style = order.status === 'waiting' ? DASHED : undefined;
      return [
        { price: order.entry, title: `No-wick ${word(order.side)}${order.status === 'waiting' ? ' LIMIT' : ''}`, color: COLORS.entry, style },
        { price: order.stop, title: 'No-wick STOP', color: COLORS.stop, style },
        { price: order.target, title: 'No-wick TP', color: COLORS.target, style },
      ];
    },

    /** The card's words: the live order and exactly what to do with it. */
    noWickCardText(order, price) {
      if (!order) return '<strong>No-wick 15m: no order right now</strong><span>Waiting for a no-wick candle with the trend. Past setups are marked on the chart.</span>';
      const tone = order.side > 0 ? 'bull' : 'bear';
      const levels = `Entry ${price(order.entry)} · Stop ${price(order.stop)} · TP ${price(order.target)} (1:1)`;
      if (order.status === 'open') {
        return `<strong class="${tone}">No-wick ${word(order.side)} filled ${escapeHtml(format.time(order.filled))}</strong><span>${levels}</span>`;
      }
      return `<strong class="${tone}">No-wick ${word(order.side)} LIMIT waiting</strong><span>${levels}</span>
        <span>Cancel at ${escapeHtml(format.time(order.expires))} if not filled, or if the trend breaks first.</span>`;
    },

    /** Chart markers for each no-wick setup and how it ended, placed on the chart's own candles. */
    noWickMarkersFor(orders) {
      const chartSeconds = APA.timeframes.byKey(this.app.settings.selected.chartTimeframe).seconds;
      const toBar = (time) => Math.floor(time / chartSeconds) * chartSeconds;
      const markers = [];
      for (const order of orders) {
        const buying = order.side > 0;
        const time = toBar(order.time);
        if (this.chartTimes.has(time)) markers.push({ time, position: buying ? 'belowBar' : 'aboveBar', color: COLORS.setup, shape: buying ? 'arrowUp' : 'arrowDown', text: `NW ${word(order.side)}` });
        const exit = order.exitTime === undefined ? null : toBar(order.exitTime);
        if (exit !== null && this.chartTimes.has(exit)) {
          const won = order.status === 'won';
          markers.push({ time: exit, position: buying ? 'aboveBar' : 'belowBar', color: won ? COLORS.buy : COLORS.sell, shape: 'circle', text: won ? '+1R' : '-1R' });
        }
      }
      return markers;
    },

    /** Words the show/hide button for what a click will do. */
    syncNoWickButton() {
      $('[data-action="toggle-no-wick"]', this.section).textContent = this.app.settings.chart.showNoWick ? 'Hide no-wick' : 'Show no-wick';
    },
  };

  Object.assign(APA.views.chart, methods);
})((globalThis.APA = globalThis.APA || {}));
