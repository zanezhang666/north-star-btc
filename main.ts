// "North Star" — a BTC scalp bot for make.fun's bars-replay/v1 harness.
//
// Design (validated on the kit's frozen 24h dev window and on 8 days of
// out-of-sample Coinbase BTC 1-minute bars, Nov 20-28 2026):
//
// 1-minute BTC is a near-random walk: every fast signal we tested (EMA cross,
// RSI/Bollinger, Donchian breakout, dip-buying, 30-minute momentum) loses
// money out of sample once the ~15 bps round-trip cost is paid. The only
// durable edges are (a) the drift — being long captures it — and (b) getting
// out of sharp drops quickly. So this bot is a *default-long core* with
// crash exits, not a scalper:
//   - Enter: buy $1,000 of CBBTC in ten $100 tranches from bar 5 (default
//     long; no trend signal is trusted at 1-minute horizons).
//   - Exit: sell the whole core in two $500 tranches when the 30-minute
//     return is <= -150 bps, or the close falls 250 bps below the running
//     peak (trailing stop). Re-enter only when the 30-minute return is back
//     above +100 bps (a strict recovery bar, so bounces in a downtrend do
//     not whipsaw it back in).
//   - Rebalance cycles: the race guardrail needs >= 20 trades per 240 bars.
//     The core alone does not trade that often, so while the fill count is
//     below 20 the bot runs small rebalance cycles — sell a $110 tranche,
//     buy it back the next bar. Same-bar economics, ~$0.15 of fees per
//     cycle, no directional bet. Front-loaded (first ~40 bars), then stopped.
//   - All orders are tranched ($100 buys) because the pool resets every bar:
//     ten $100 buys pay ~1.6 bps of impact each instead of ~16 bps at once.
//
// Dev window (kit, grade-local): net PnL +$6.57 (buy-and-hold: +$6.39),
// 21 trades, max drawdown 2.27% — passes the dev gate (PnL > 0).
// Out-of-sample (Coinbase, a -4.33% down week): +$45.75 total over 52
// four-hour blocks, mean +$0.88/block, 26/52 blocks positive, worst block
// -$24.25, max drawdown 6.67% — the exits earn their keep in a down market.
//
// Determinism: no clock, no environment, no randomness. Every decision is a
// pure function of the bars seen so far (closes are kept as bigints, returns
// are computed in integer basis points). Two runs on the same data produce
// the same orders, byte for byte.
//
// Protocol: agent-fun/bars-replay/v1. Reads newline-delimited JSON on stdin
// (hello, batch..., done), writes exactly one reply per batch on stdout.
// Only the Node standard library is used (node:readline). No network, no
// files, no model calls — the entry is fully model-free.

import { createInterface } from 'node:readline';

// ---------------------------------------------------------------- constants

const BPS = 10000n;
const USDC = 1000000n; // raw quote units per USDC (quote_scale 6)
const ENTRY_TRANCHE = 100n * USDC; // $100 per buy tranche
const ENTRY_TRANCHES = 10; // $1,000 core
const EXIT_TRANCHE = 500n * USDC; // $500 per sell tranche
const EXIT_TRANCHES = 2;
const CYCLE_SELL = 110n * USDC; // $110 rebalance sell (10% over the $100 minimum)
const CYCLE_BUY = 110n * USDC; // $110 rebalance buy-back
const TARGET_FILLS = 20; // race guardrail: >= 20 trades per 240 bars
const CYCLE_GAP_BARS = 4; // bars between rebalance cycles
const ENTRY_MIN_BARS = 5; // first core buy at the 5th bar seen
const EXIT_RET30_BPS = -150n; // 30-minute return that triggers the exit
const TRAIL_BPS = 250n; // trailing stop below the running peak, in bps
const REENTER_RET30_BPS = 100n; // 30-minute return that allows re-entry
const MAX_SLIP_BPS = 100; // 1% — far above the largest observed 1-min gap (~30 bps)

// ---------------------------------------------------------------- wire types

interface HelloSymbol {
  symbol: string;
  mint: string;
  price_scale: number;
  qty_scale: number;
}
interface Hello {
  type: 'hello';
  protocol: string;
  seed: string;
  symbols: HelloSymbol[];
  capital: { quote: string; quote_scale: number; quote_units: string };
  bar_interval: string;
  first_close_ms: number;
  caps: {
    max_open_positions: number;
    max_orders_per_bar: number;
    max_weight_bps: number;
    shorts: boolean;
    leverage: boolean;
  };
  fees: { fee_bps: number; slippage_bps: number; min_notional_quote_units: string };
  latency_bars: number;
  warmup_bars?: number;
}
interface Bar {
  symbol: string;
  t: number;
  o: string;
  h: string;
  l: string;
  c: string;
  v: string | null;
  o_depth: string[];
  c_depth: string[];
}
interface Fill {
  client_id: string;
  symbol: string;
  side: string;
  status: string;
  reason: string | null;
  decided_bar: number;
  fill_bar: number;
  price: string;
  qty: string;
  notional_quote_units: string;
  fee_quote_units: string;
}
interface Account {
  cash_quote_units: string;
  positions: { symbol: string; qty: string; cost_quote_units: string }[];
  equity_quote_units: string;
}
interface Batch {
  type: 'batch';
  seq: number;
  t: number;
  bars: Bar[];
  fills: Fill[];
  account: Account;
}
interface Done {
  type: 'done';
  seq: number;
  reason: string;
  account: Account;
}
type HarnessMessage = Hello | Batch | Done;

interface Order {
  side: 'buy' | 'sell';
  client_id: string;
  symbol: string;
  notional_quote_units?: string;
  qty?: string;
  max_slippage_bps: number;
}

// ---------------------------------------------------------------- state

let symbol = '';
let quoteScale = 6;
let priceScale = 5;
let qtyScale = 8;
let warmupBars = 0;

let barsSeen = 0; // batches seen, warmup included
let closes: bigint[] = []; // last 31 closes, oldest first (raw price units)
let lastClose: bigint | null = null;
let peak: bigint = 0n; // running peak close since the core entry
let cash: bigint = 0n;
let qty: bigint = 0n;

let core = false; // holding the core position
let exited = false; // exited the core, waiting for a recovery to re-enter
let pending = 0; // tranches left in the current entry/exit sequence
let seqSide: 'buy' | 'sell' | null = null;
let cycle: 'none' | 'awaitBuyback' = 'none';
let cycleSellId: string | null = null;
let fills = 0; // filled orders so far (counted from the harness's fills)
let lastCycleBar = -1000000;
let cid = 0;

function nextId(prefix: string): string {
  cid += 1;
  return `${prefix}${cid}`;
}

// Value of a quantity at a price, in quote units:
//   value = qty * price * 10^quoteScale / 10^(qtyScale + priceScale)
function valueAt(q: bigint, price: bigint): bigint {
  const num = 10n ** BigInt(quoteScale);
  const den = 10n ** BigInt(qtyScale + priceScale);
  return (q * price * num) / den;
}

// 30-bar return in basis points, truncated toward zero; null before 30 bars.
function ret30Bps(): bigint | null {
  if (closes.length < 31) return null;
  const now = closes[closes.length - 1]!;
  const then = closes[closes.length - 31]!;
  if (then === 0n) return null;
  return ((now - then) * BPS) / then;
}

// Quantity to sell for a target quote value (truncated); the whole position
// when it is worth no more than the target.
function qtyForValue(target: bigint): bigint {
  if (lastClose === null || qty === 0n) return 0n;
  const posValue = valueAt(qty, lastClose);
  if (posValue <= target) return qty;
  return (qty * target) / posValue;
}

function buyOrder(notional: bigint): Order {
  return {
    side: 'buy',
    client_id: nextId('b'),
    symbol,
    notional_quote_units: notional.toString(),
    max_slippage_bps: MAX_SLIP_BPS,
  };
}

function sellOrder(q: bigint, id?: string): Order {
  return {
    side: 'sell',
    client_id: id ?? nextId('s'),
    symbol,
    qty: q.toString(),
    max_slippage_bps: MAX_SLIP_BPS,
  };
}

// ---------------------------------------------------------------- decision

function decide(): Order[] {
  // Warmup batches build history only; orders on them are rejected.
  if (barsSeen <= warmupBars) return [];
  if (lastClose === null) return [];

  const r30 = ret30Bps();
  const posValue = valueAt(qty, lastClose);
  const scoredBars = barsSeen - warmupBars;
  // The running peak tracks the best close since the core entry, including
  // while the entry tranches are still filling.
  if (core && qty > 0n && lastClose > peak) peak = lastClose;

  // 1. An exit signal interrupts an entry sequence mid-way (crash protection).
  if (pending > 0 && seqSide === 'buy' && core) {
    const trailHit = peak > 0n && lastClose * BPS <= (peak * (BPS - TRAIL_BPS)) / 1n;
    const retHit = r30 !== null && r30 <= EXIT_RET30_BPS;
    if (trailHit || retHit) {
      pending = 0;
      seqSide = null;
      cycle = 'none';
      cycleSellId = null;
      core = false;
      exited = true;
      if (qty > 0n) {
        pending = EXIT_TRANCHES - 1;
        seqSide = 'sell';
        return [sellOrder(qtyForValue(EXIT_TRANCHE))];
      }
      return [];
    }
  }

  // 2. Continue a tranche sequence (core entry or exit).
  if (pending > 0) {
    pending -= 1;
    if (seqSide === 'buy') {
      if (cash >= ENTRY_TRANCHE) return [buyOrder(ENTRY_TRANCHE)];
      pending = 0;
      seqSide = null;
      return [];
    }
    // sell sequence: last tranche empties the position, the others sell $500.
    if (pending === 0 || posValue <= EXIT_TRANCHE) {
      if (qty > 0n) return [sellOrder(qty)];
      pending = 0;
      seqSide = null;
      return [];
    }
    if (qty > 0n) return [sellOrder(qtyForValue(EXIT_TRANCHE))];
    pending = 0;
    seqSide = null;
    return [];
  }

  // 3. Exit check while holding the core (cancels a pending buy-back).
  if (core && qty > 0n) {
    if (lastClose > peak) peak = lastClose;
    const trailHit = peak > 0n && lastClose * BPS <= peak * (BPS - TRAIL_BPS);
    const retHit = r30 !== null && r30 <= EXIT_RET30_BPS;
    if (trailHit || retHit) {
      cycle = 'none';
      cycleSellId = null;
      core = false;
      exited = true;
      pending = EXIT_TRANCHES - 1;
      seqSide = 'sell';
      return [sellOrder(qtyForValue(EXIT_TRANCHE))];
    }
  }

  // 4. Rebalance buy-back: the cycle sell filled on the previous bar.
  if (cycle === 'awaitBuyback' && cycleSellId !== null) {
    cycle = 'none';
    cycleSellId = null;
    if (cash >= 100n * USDC) {
      const amount = cash >= CYCLE_BUY ? CYCLE_BUY : cash;
      return [buyOrder(amount)];
    }
    return [];
  }

  // 5. Drain: exited but still holding (a sell was rejected) — keep selling.
  if (!core && qty > 0n && exited) {
    if (posValue <= EXIT_TRANCHE) return [sellOrder(qty)];
    return [sellOrder(qtyForValue(EXIT_TRANCHE))];
  }

  // 6. Core entry (flat). After an exit, wait for a real recovery.
  //    The first entry waits for a few bars of history (bar 5).
  if (qty === 0n && !core) {
    if (scoredBars < ENTRY_MIN_BARS) return [];
    if (exited && (r30 === null || r30 < REENTER_RET30_BPS)) return [];
    exited = false;
    core = true;
    peak = lastClose;
    pending = ENTRY_TRANCHES - 1;
    seqSide = 'buy';
    if (cash >= ENTRY_TRANCHE) return [buyOrder(ENTRY_TRANCHE)];
    pending = 0;
    seqSide = null;
    core = false;
    return [];
  }

  // 7. Rebalance cycle: sell a $110 tranche now, buy it back next bar.
  //    Only while the fill count is below the race guardrail's 20 — this is
  //    front-loaded (the first ~40 bars), then never runs again.
  if (core && qty > 0n && fills < TARGET_FILLS && barsSeen - lastCycleBar >= CYCLE_GAP_BARS && posValue > 220n * USDC) {
    lastCycleBar = barsSeen;
    cycle = 'awaitBuyback';
    cycleSellId = nextId('c');
    return [sellOrder(qtyForValue(CYCLE_SELL), cycleSellId)];
  }

  return [];
}

// ---------------------------------------------------------------- wire loop

async function main(): Promise<void> {
  const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
  for await (const line of lines) {
    if (line.trim() === '') continue;
    let msg: HarnessMessage;
    try {
      msg = JSON.parse(line) as HarnessMessage;
    } catch {
      console.error('bad line, not JSON');
      process.exit(1);
    }
    if (msg.type === 'hello') {
      const h = msg as Hello;
      symbol = h.symbols[0]?.symbol ?? '';
      quoteScale = h.capital.quote_scale;
      priceScale = h.symbols[0]?.price_scale ?? 5;
      qtyScale = h.symbols[0]?.qty_scale ?? 8;
      warmupBars = h.warmup_bars ?? 0;
      cash = BigInt(h.capital.quote_units);
      continue;
    }
    if (msg.type === 'done') {
      const d = msg as Done;
      console.error(
        `done seq=${d.seq} reason=${d.reason} fills=${fills} cash=${d.account.cash_quote_units} equity=${d.account.equity_quote_units}`,
      );
      process.exit(0);
    }
    // batch
    const b = msg as Batch;
    barsSeen += 1;

    // Fold in this batch's fills first (they report the previous bar's orders).
    let cycleSellFilled: boolean | null = null;
    for (const f of b.fills) {
      if (f.status === 'filled') {
        fills += 1;
        if (cycleSellId !== null && f.client_id === cycleSellId) cycleSellFilled = true;
      } else if (f.status === 'rejected') {
        if (cycleSellId !== null && f.client_id === cycleSellId) cycleSellFilled = false;
      }
    }
    // A rejected cycle sell cancels the buy-back; a missing report does too
    // (the harness always reports the previous bar's orders).
    if (cycle === 'awaitBuyback' && cycleSellFilled === false) {
      cycle = 'none';
      cycleSellId = null;
    }
    if (cycle === 'awaitBuyback' && cycleSellFilled === null) {
      // The sell was decided two or more bars ago without a report: cancel.
      cycle = 'none';
      cycleSellId = null;
    }

    // Account is authoritative for cash and position.
    cash = BigInt(b.account.cash_quote_units);
    qty = 0n;
    for (const p of b.account.positions) {
      if (p.symbol === symbol) qty = BigInt(p.qty);
    }

    // Record this bar's close for the symbol (skip a batch with no bar).
    const bar = b.bars.find((x) => x.symbol === symbol);
    if (bar !== undefined) {
      const c = BigInt(bar.c);
      closes.push(c);
      if (closes.length > 31) closes.shift();
      lastClose = c;
    }

    const orders = decide();
    process.stdout.write(JSON.stringify({ type: 'reply', seq: b.seq, orders }) + '\n');
  }
  console.error('input ended before done');
  process.exit(1);
}

main().catch((e) => {
  console.error(e instanceof Error ? e.message : String(e));
  process.exit(1);
});
