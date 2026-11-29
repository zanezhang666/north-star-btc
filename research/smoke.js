// Smoke test v2: feed main.ts the dev bars over bars-replay/v1, faithfully
// reporting fills (like the real harness: each batch carries the fills of the
// orders decided on the previous batch). Simple fill model as in research/backtest.py.
const fs = require('node:fs');
const zlib = require('node:zlib');
const { spawn } = require('node:child_process');

const KIT = '/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500-kit/btc-race-4h-20261129-1500-kit';
const bars = zlib.gunzipSync(fs.readFileSync(KIT + '/dataset/bars/CBBTC.ndjson.gz'))
  .toString('utf8').trim().split('\n').map((l) => JSON.parse(l));

const hello = {
  type: 'hello', protocol: 'agent-fun/bars-replay/v1', seed: '12345',
  symbols: [{ symbol: 'CBBTC', mint: 'cbbtcf3aa214zXHbiAZQwf4122FBYbraNdFqgw4iMij', price_scale: 5, qty_scale: 8 }],
  capital: { quote: 'USDC', quote_scale: 6, quote_units: '1000000000' },
  bar_interval: '1m', first_close_ms: bars[0].t,
  caps: { max_open_positions: 1, max_orders_per_bar: 16, max_weight_bps: 10000, shorts: false, leverage: false },
  fees: { fee_bps: 4, slippage_bps: 2, min_notional_quote_units: '100000000' },
  latency_bars: 1,
};

const bot = spawn('node', ['/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500/main.ts'], { stdio: ['pipe', 'pipe', 'pipe'] });
let outBuf = '';
bot.stdout.on('data', (d) => { outBuf += d.toString(); });
bot.stderr.on('data', (d) => process.stderr.write('[bot] ' + d.toString()));
bot.on('error', (e) => { console.error('spawn error', e); process.exit(1); });

let cash = 1000.0, qty = 0.0, trades = 0, rejected = 0;
let pending = []; // orders decided last bar, to fill at this bar's open
const FEE = 0.0004, SLIP = 0.0002;

function fillPending(bar, decidedBar) {
  const reports = [];
  for (const o of pending) {
    const D = parseInt(bar.o_depth[0], 10) / 1e6;
    const open = parseInt(bar.o, 10) / 1e5;
    if (o.side === 'buy') {
      const notional = parseInt(o.notional_quote_units, 10) / 1e6;
      if (notional > cash || notional < 100) {
        rejected++;
        console.error(`REJECT buy ${o.client_id} notional ${notional} cash ${cash}`);
        reports.push({ client_id: o.client_id, symbol: 'CBBTC', side: 'buy', status: 'rejected', reason: notional > cash ? 'insufficient_cash' : 'below_min_notional', decided_bar: decidedBar, fill_bar: bar.t, price: '0', qty: '0', notional_quote_units: '0', fee_quote_units: '0' });
        continue;
      }
      const price = open * (1 + SLIP) * (1 + notional / D);
      const fee = notional * FEE;
      const q = (notional - fee) / price;
      qty += q; cash -= notional; trades++;
      reports.push({ client_id: o.client_id, symbol: 'CBBTC', side: 'buy', status: 'filled', reason: null, decided_bar: decidedBar, fill_bar: bar.t, price: String(Math.round(price * 1e5)), qty: String(Math.round(q * 1e8)), notional_quote_units: String(Math.round(notional * 1e6)), fee_quote_units: String(Math.round(fee * 1e6)) });
    } else {
      const qq = parseInt(o.qty, 10) / 1e8;
      const val = qq * open;
      if (qq <= 0 || qq > qty || (val < 100 && qq < qty * 0.999)) {
        rejected++;
        console.error(`REJECT sell ${o.client_id} qty ${qq} held ${qty} val ${val}`);
        reports.push({ client_id: o.client_id, symbol: 'CBBTC', side: 'sell', status: 'rejected', reason: 'below_min_notional', decided_bar: decidedBar, fill_bar: bar.t, price: '0', qty: '0', notional_quote_units: '0', fee_quote_units: '0' });
        continue;
      }
      const price = open * (1 - SLIP) / (1 + val / D);
      const gross = qq * price;
      cash += gross * (1 - FEE);
      qty -= qq; trades++;
      reports.push({ client_id: o.client_id, symbol: 'CBBTC', side: 'sell', status: 'filled', reason: null, decided_bar: decidedBar, fill_bar: bar.t, price: String(Math.round(price * 1e5)), qty: String(Math.round(qq * 1e8)), notional_quote_units: String(Math.round(gross * 1e6)), fee_quote_units: String(Math.round(gross * FEE * 1e6)) });
    }
  }
  pending = [];
  return reports;
}

async function sendBatch(seq, bar) {
  const reports = fillPending(bar, seq - 1);
  const close = parseInt(bar.c, 10) / 1e5;
  const batch = {
    type: 'batch', seq, t: bar.t,
    bars: [{ symbol: 'CBBTC', t: bar.t, o: bar.o, h: bar.h, l: bar.l, c: bar.c, v: bar.v, o_depth: bar.o_depth, c_depth: bar.c_depth }],
    fills: reports,
    account: {
      cash_quote_units: String(Math.floor(cash * 1e6)),
      positions: qty > 1e-9 ? [{ symbol: 'CBBTC', qty: String(Math.floor(qty * 1e8)), cost_quote_units: '0' }] : [],
      equity_quote_units: String(Math.floor((cash + qty * close) * 1e6)),
    },
  };
  bot.stdin.write(JSON.stringify(batch) + '\n');
  const deadline = Date.now() + 5000;
  while (Date.now() < deadline) {
    const idx = outBuf.indexOf('\n');
    if (idx >= 0) {
      const line = outBuf.slice(0, idx);
      outBuf = outBuf.slice(idx + 1);
      const rep = JSON.parse(line);
      if (rep.seq !== seq) { console.error('SEQ MISMATCH', rep.seq, seq); process.exit(1); }
      pending = rep.orders || [];
      if (seq < 80 && pending.length) console.error(`bar ${seq} orders: ${JSON.stringify(pending)}`);
      return;
    }
    await new Promise((r) => setTimeout(r, 5));
  }
  console.error('TIMEOUT waiting for reply to batch', seq);
  process.exit(1);
}

const curve = [];
const fillsLog = [];
// wrap fillPending to log fills
const _fillPending = fillPending;
fillPending = function(bar, decidedBar) {
  const before = trades;
  const reps = _fillPending(bar, decidedBar);
  for (const r of reps) if (r.status === 'filled') fillsLog.push({ bar: decidedBar + 1, side: r.side, notional: r.notional_quote_units, price: r.price });
  return reps;
};
(async () => {
  bot.stdin.write(JSON.stringify(hello) + '\n');
  for (let i = 0; i < bars.length; i++) {
    await sendBatch(i, bars[i]);
    curve.push({ bar: i, equity: cash + qty * (parseInt(bars[i].c, 10) / 1e5), cash, qty, price: parseInt(bars[i].c, 10) / 1e5 });
    if (i % 400 === 0) console.error(`... bar ${i} cash ${cash.toFixed(2)} qty ${qty.toFixed(5)} trades ${trades} rejected ${rejected}`);
  }
  const last = bars[bars.length - 1];
  const D = parseInt(last.c_depth[0], 10) / 1e6;
  if (qty > 0) {
    const val = qty * (parseInt(last.c, 10) / 1e5);
    const price = (parseInt(last.c, 10) / 1e5) * (1 - SLIP) / (1 + val / D);
    cash += qty * price * (1 - FEE);
    qty = 0;
    trades++;
  }
  console.log(`SMOKE: final cash ${cash.toFixed(2)} pnl ${(cash - 1000).toFixed(2)} trades ${trades} rejected ${rejected}`);
  fs.writeFileSync('smoke-run.json', JSON.stringify({ curve, fills: fillsLog }));
  bot.stdin.write(JSON.stringify({ type: 'done', seq: bars.length, reason: 'end_of_data', account: { cash_quote_units: String(Math.floor(cash * 1e6)), positions: [], equity_quote_units: String(Math.floor(cash * 1e6)) } }) + '\n');
  bot.stdin.end();
  setTimeout(() => process.exit(0), 1000);
})();
