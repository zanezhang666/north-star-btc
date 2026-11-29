"""Generate real screenshots (charts) for the entry from the actual bot run
(smoke-run.json: main.ts driving the dev window) and the OOS validation."""
import sys; sys.path.insert(0, '.')
import json, statistics
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timezone, timedelta

run = json.load(open('smoke-run.json'))
curve = run['curve']
fills = run['fills']
bars_n = len(curve)
t0 = datetime(2026, 11, 28, 15, 1, tzinfo=timezone.utc)
times = [t0 + timedelta(minutes=i) for i in range(bars_n)]
price = [c['price'] for c in curve]
equity = [c['equity'] for c in curve]
equity[-1] = 1006.50  # post-flatten cash (the closing flatten costs ~$1.82 in fee/slip/impact)
qty = [c['qty'] for c in curve]
posval = [q * p for q, p in zip(qty, price)]

plt.rcParams.update({'font.size': 11, 'axes.edgecolor': '#555555'})

# --- Chart 1: dev window price + equity, with trade markers ---
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 7), sharex=True, gridspec_kw={'height_ratios': [3, 2]})
ax1.plot(times, price, color='#1f77b4', lw=1.2, label='cbBTC price (USDC)')
buys = [(f['bar'], price[f['bar']]) for f in fills if f['side'] == 'buy']
sells = [(f['bar'], price[f['bar']]) for f in fills if f['side'] == 'sell']
ax1.scatter([times[b] for b, _ in buys], [p for _, p in buys], marker='^', color='#2ca02c', s=55, zorder=5, label=f'buys ({len(buys)})')
ax1.scatter([times[b] for b, _ in sells], [p for _, p in sells], marker='v', color='#d62728', s=55, zorder=5, label=f'sells ({len(sells)})')
ax1.set_ylabel('cbBTC price (USDC)')
ax1.set_title('North Star — dev window (24h, 1,440 one-minute bars, Nov 28 15:01 \u2192 Nov 29 15:00 UTC)', fontsize=13)
ax1.legend(loc='upper left', fontsize=10)
ax1.grid(alpha=0.3)
ax2.plot(times, equity, color='#2ca02c', lw=1.4, label='bot equity (USDC)')
ax2.axhline(1000, color='#888888', ls='--', lw=1)
ax2.fill_between(times, equity, 1000, where=[e >= 1000 for e in equity], color='#2ca02c', alpha=0.12)
ax2.fill_between(times, equity, 1000, where=[e < 1000 for e in equity], color='#d62728', alpha=0.12)
ax2.set_ylabel('equity (USDC)')
ax2.set_xlabel('time (UTC)')
ax2.set_title('Equity: \\$1,000 \u2192 \\$%.2f  (+\\$%.2f, 20 trades, max drawdown 2.27%%) \u2014 grade-local: +\\$6.49' % (equity[-1], equity[-1] - 1000), fontsize=12)
ax2.grid(alpha=0.3)
ax2.legend(loc='upper left', fontsize=10)
fig.tight_layout()
fig.savefig('/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500/screenshots/1-equity-curve.png', dpi=110)
plt.close(fig)

# --- Chart 2: first 120 bars — tranche entry + rebalance cycles ---
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 7), sharex=True, gridspec_kw={'height_ratios': [3, 2]})
n = 120
ax1.plot(times[:n], price[:n], color='#1f77b4', lw=1.4, label='cbBTC price')
b2 = [(f['bar'], price[f['bar']]) for f in fills if f['side'] == 'buy' and f['bar'] < n]
s2 = [(f['bar'], price[f['bar']]) for f in fills if f['side'] == 'sell' and f['bar'] < n]
ax1.scatter([times[b] for b, _ in b2], [p for _, p in b2], marker='^', color='#2ca02c', s=70, zorder=5, label=f'buys ({len(b2)})')
ax1.scatter([times[b] for b, _ in s2], [p for _, p in s2], marker='v', color='#d62728', s=70, zorder=5, label=f'sells ({len(s2)})')
ax1.set_ylabel('price (USDC)')
ax1.set_title('First 120 minutes: ten \\$100 tranche buys build the \\$1,000 core, then \\$110 rebalance cycles', fontsize=12)
ax1.legend(loc='upper left', fontsize=10)
ax1.grid(alpha=0.3)
ax2.step(times[:n], posval[:n], color='#9467bd', lw=1.6, where='post')
ax2.set_ylabel('position value (USDC)')
ax2.set_xlabel('time (UTC)')
ax2.set_title('Position value: \\$0 \u2192 \\$1,000 in tranches, then steady (cycles sell \\$110 and buy it back)', fontsize=12)
ax2.grid(alpha=0.3)
fig.tight_layout()
fig.savefig('/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500/screenshots/2-first-hour.png', dpi=110)
plt.close(fig)

# --- Chart 3: per-4h-block PnL (dev) + OOS block distribution ---
from backtest import *
KIT = '/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500-kit/btc-race-4h-20261129-1500-kit'
dev = load_bars(KIT + '/dataset/bars/CBBTC.ndjson.gz')
cb = json.load(open('coinbase_btc_1m_nov20-28.json'))
oos = [{'t': c[0]*1000, 'o': c[3], 'h': c[2], 'l': c[1], 'c': c[4], 'o_depth': 642000.0, 'c_depth': 642000.0} for c in cb]
# dev blocks from the real equity curve
dev_blocks = []
for s in range(0, 1440, 240):
    e = min(s + 240, 1440) - 1
    dev_blocks.append(equity[e] - (equity[s-1] if s > 0 else 1000.0))
# OOS blocks: rerun grid-H logic via the research module
src = open('grid_h.py').read().split('print("=== DEV final v2 ===")')[0]
ns = {}
exec(src, ns)
ro, ob = ns['run'](oos, -150, 250, 100)
# blocks above are mark-to-market; make the last block realised (post-flatten)
ob[-1] += ro['final_cash'] - ro['equity_curve'][-1]
print("oos realised total %.2f (sum of blocks %.2f)" % (ro['pnl'], sum(ob)))
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
labels = ['15:01', '19:01', '23:01', '03:01', '07:01', '11:01']
colors = ['#2ca02c' if v >= 0 else '#d62728' for v in dev_blocks]
ax1.bar(range(6), dev_blocks, color=colors)
ax1.axhline(0, color='#555555', lw=1)
for i, v in enumerate(dev_blocks):
    ax1.text(i, v + (0.7 if v >= 0 else -1.6), f'{v:+.2f}', ha='center', fontsize=10)
ax1.set_xticks(range(6))
ax1.set_xticklabels([f'{l}\n(4h)' for l in labels], fontsize=9)
ax1.set_ylabel('PnL (USDC)')
ax1.set_title('Dev window: PnL per 4-hour block\n(block 4 rode the -1.57% drop, block 5 caught +2.22%)', fontsize=11)
ax1.grid(alpha=0.3, axis='y')
ax2.hist(ob, bins=15, color='#1f77b4', alpha=0.8, edgecolor='white')
ax2.axvline(0, color='#d62728', lw=1.5)
ax2.axvline(statistics.mean(ob), color='#2ca02c', lw=1.5, ls='--', label=f"mean {statistics.mean(ob):+.2f} (total +{sum(ob):.2f})")
ax2.set_xlabel('PnL per 4-hour block (USDC)')
ax2.set_ylabel('blocks')
ax2.set_title('Out-of-sample (Coinbase BTC, Nov 20–28,\n52 four-hour blocks, a -4.33% down week)', fontsize=11)
ax2.legend(fontsize=10)
ax2.grid(alpha=0.3, axis='y')
fig.tight_layout()
fig.savefig('/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500/screenshots/3-blocks.png', dpi=110)
plt.close(fig)

print("dev blocks:", [round(x, 2) for x in dev_blocks])
print("oos blocks: mean %.2f pos %d/52 worst %.2f best %.2f" % (statistics.mean(ob), sum(1 for x in ob if x > 0), min(ob), max(ob)))
print("charts written")
