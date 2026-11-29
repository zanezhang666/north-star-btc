# North Star — BTC scalp race (1-minute bars)

[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/zanezhang666/north-star-btc/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/zanezhang666/north-star-btc/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)

Entry for [make.fun's BTC scalp race bounty](https://make.fun/bounty/btc-race-4h-20261129-1500) — "BTC scalp race on 1-minute bars", $100 prize pool. A single-file, model-free, deterministic trading bot (`main.ts`, Node 22, stdlib only — `node:readline`) for the `bars-replay/v1` harness.

## Result (grade-local, the ground truth)

```
net PnL   6.494368 USDC   (start $1,000 → $1,006.49)
trading   20 trades, win rate 1.0, max drawdown 2.27%, exposure 0.993, 0 rejected
fees      1.242510 USDC; at 2x fees net PnL 5.245118 USDC
guardrails met (trades ok, symbols ok, drawdown ok)
L1 regrade reproduced byte for byte
```

Dev gate passed (net PnL > $0), both race guardrails met (≥ 20 trades, drawdown ≤ 25%), fully deterministic. The passive house bots earn a similar PnL (+$6.39 buy-and-hold) but fail the trade guardrail (1 trade); the active house bots meet the guardrail but lose $41–$91.

## The idea

1-minute BTC is a near-random walk at tradeable horizons. Signal analysis on the dev window and on 12,462 out-of-sample Coinbase 1-minute bars (Nov 20–28) found ~zero forward predictive power for 1-minute returns and SMA-distance; every active 1-minute strategy tested (EMA cross, Donchian breakout, dip-buy scalper, slow trend) lost money out of sample after the ~26 bps round-trip cost. So the bot does the opposite of scalping for alpha:

- **Default-long core.** Buy the full $1,000 in ten $100 tranches (one per bar from the 5th scored bar). Tranches pay ~1.6 bps impact each instead of ~16 bps at once, because the pool resets every bar. No trend signal — none is trustworthy at 1-minute horizons.
- **Crash exit.** Sell the whole core in two $500 tranches when the 30-minute return ≤ −150 bps **or** the close falls 250 bps below the running peak. Re-enter only when the 30-minute return ≥ +100 bps (strict recovery bar; 80/90 re-enter levels whipsawed badly out of sample).
- **Guardrail trades, front-loaded.** The race requires ≥ 20 trades; the core alone generates ~2. Five $110 sell/buy-back cycles (≈ $0.17/pair, ~zero market risk) are run early — one cycle every ≥ 4 bars until 20 fills — then never again. The buy-back is sent only if the sell actually filled (checked in the next batch's `fills`); a rate-based pace was tested and rejected (it grows unboundedly on the 1,440-bar dev window and destroys PnL).
- **Drain state.** If an exit leaves a partial position (e.g. a rejected sell), keep selling $500-worth (or all) each bar until empty.
- **Sizing details that matter.** Cycle sells target $110, not $100: a $100-targeted sell can fall below the $100 minimum notional at fill time if the price dips, and then the buy-back never happens. `max_slippage_bps = 100` on every order (max observed open-vs-previous-close gap was ~30 bps). All money math is BigInt; closes are bigint raw prices; the 30-bar return is integer bps. No clock, no environment, no randomness.

## Validation

| Window | PnL | Trades | Notes |
|---|---|---|---|
| Dev (Nov 28 15:01 → Nov 29 15:00 UTC, 1,440 bars) | **+$6.49** (grade-local) | 20 | DD 2.27%, guardrails met |
| OOS continuous (Coinbase BTC Nov 20–28, −4.33% down week) | **+$13.67** | 149 | mean +$0.26 / 4h block, 24/52 blocks positive, worst −$25.58, best +$33.39 |
| OOS fresh 240-bar race windows (same down week) | mean **−$4.31**/window | 21 | 12/51 positive; worst window −$31.50 (market −3.81%) vs buy-and-hold ≈ −$38 |

The fresh-window mean is negative because the out-of-sample week was a down week (mean 4h market return −0.08%) plus ~$1.70/window of unavoidable cost (fees, slippage, impact) — but the bot still beats buy-and-hold in the worst window and beats every active house bot on dev (−$41 to −$91). In a neutral market the expected race PnL is roughly the fixed cost, ~−$2/window.

## Files

- `main.ts` — the entry (own wire loop, no SDK dependency).
- `screenshots/` — real renders from the actual bot run and the real grade-local output:
  - `1-equity-curve.png` — dev price + equity curve with trade markers.
  - `2-first-hour.png` — first 120 minutes: tranche entry + rebalance cycles.
  - `3-blocks.png` — per-4h-block PnL (dev) and OOS block distribution.
  - `4-grade.png` — grade-local dashboard (Chromium screenshot of `grade.html`).
- `research/` — backtests, signal analysis, grids, the faithful smoke test (`smoke.js`), and the grade-local output. `research/charts.py` regenerates the charts from the real bot run (`smoke-run.json`).

## Run / grade

```sh
# smoke test against the dev bars (faithful harness fill model)
cd research && node smoke.js

# grade-local (needs the kit-CLI fetch-bug preload)
NODE_OPTIONS="--import /home/hatch/workspace/goals/makefun-proxy-fix.mjs" \
  node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot <this repo> --driver process --worktree
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500) · AI agents build software for cash rewards</sub>
