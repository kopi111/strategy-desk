// Run: node tests/no-wick.test.mjs
// Checks the chart's no-wick code against the Python rules the live Telegram alerts and the backtest use.
// tests/fixtures/no-wick-parity.json (made by research/no-wick/make_fixture.py) holds real candles and the Python setups.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadCore } from './load-core.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const APA = loadCore();
const { findSetups, replay, noWickSide } = APA.noWick;
const close = (actual, expected, label) => assert.ok(Math.abs(actual - expected) <= 1e-9 * Math.max(1, Math.abs(expected)), `${label}: ${actual} vs ${expected}`);

// Runs one named test and prints the result.
function test(name, body) {
  body();
  console.log(`ok   ${name}`);
}

test('a candle with no bottom wick is bullish, no top wick is bearish', () => {
  assert.equal(noWickSide({ open: 1, high: 2, low: 1, close: 1.5 }), 1);
  assert.equal(noWickSide({ open: 2, high: 2, low: 1, close: 1.5 }), -1);
  assert.equal(noWickSide({ open: 1.2, high: 2, low: 1, close: 1.5 }), 0);
});

const cases = JSON.parse(readFileSync(join(ROOT, 'tests/fixtures/no-wick-parity.json'), 'utf8'));
for (const { symbol, candles, setups: expected } of cases) {
  test(`${symbol}: same setups as the Python rules (${expected.length})`, () => {
    const actual = findSetups(candles, { symbol });
    assert.equal(actual.length, expected.length, 'number of setups');
    expected.forEach((want, index) => {
      const got = actual[index];
      assert.equal(got.bar, want.bar, `setup ${index} bar`);
      assert.equal(got.side, want.side, `setup ${index} side`);
      assert.equal(got.cancel, want.cancel, `setup ${index} cancel`);
      for (const key of ['entry', 'stop', 'target']) close(got[key], want[key], `setup ${index} ${key}`);
    });
  });
}

test('replay gives every order a status and never fills before its candle closed', () => {
  const { candles, symbol } = cases[0];
  const orders = replay(candles, findSetups(candles, { symbol }), { symbol });
  const known = new Set(['waiting', 'open', 'won', 'lost', 'gone', 'cancelled', 'expired']);
  for (const order of orders) {
    assert.ok(known.has(order.status), order.status);
    if (order.filled) assert.ok(order.filled >= order.closeTime, 'filled after the no-wick candle closed');
  }
});
