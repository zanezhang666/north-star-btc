"""Grid C: trend-filtered dip-buy scalper with take-profit / stop / time exits.
Entry: price dips D bps below trailing 30-min high (or below SMA), only when the
60-min trend is not down. Exit: +T bps take-profit, -S bps stop, or H-bar time stop.
Evaluated on DEV + OOS (Coinbase) per-240-bar blocks.
"""
import sys; sys.path.insert(0, '.')
from backtest import *
import json, itertools, statistics

KIT = '/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500-kit/btc-race-4h-20261129-1500-kit'
dev = load_bars(KIT + '/dataset/bars/CBBTC.ndjson.gz')
cb = json.load(open('coinbase_btc_1m_nov20-28.json'))
oos = [{'t': c[0]*1000, 'o': c[3], 'h': c[2], 'l': c[1], 'c': c[4],
        'o_depth': 642000.0, 'c_depth': 642000.0} for c in cb]

def run(bars, dip_bps, trend_lb, trend_thr, size, tp_bps, stop_bps, max_hold, cooldown):
    closes = [b['c'] for b in bars]
    highs = [b['h'] for b in bars]
    n = len(bars)
    sma60 = sma(closes, 60)
    ret60 = [(closes[i]/closes[i-60]-1)*10000 if i >= 60 else 0.0 for i in range(n)]
    hi30 = []
    for i in range(n):
        hi30.append(max(highs[max(0, i-29):i+1]))
    stt = {'entry': 0.0, 'entry_bar': -10**9, 'last_exit': -10**9}
    def dec(st):
        k = st['idx']
        c = closes[k]
        if st['qty'] > 0:
            e = stt['entry']
            if c >= e * (1 + tp_bps/10000.0):
                stt['last_exit'] = k
                return ('sell', 1.0)
            if c <= e * (1 - stop_bps/10000.0):
                stt['last_exit'] = k
                return ('sell', 1.0)
            if k - stt['entry_bar'] >= max_hold:
                stt['last_exit'] = k
                return ('sell', 1.0)
            return None
        if k < 61 or k - stt['last_exit'] < cooldown:
            return None
        if ret60[k] < trend_thr:
            return None
        dip = (hi30[k-1]/c - 1)*10000 if k >= 1 else 0.0
        if dip >= dip_bps:
            stt['entry'] = c
            stt['entry_bar'] = k
            return ('buy', min(size, st['cash']))
        return None
    r = backtest(bars, dec)
    eq = r['equity_curve']
    blocks = []
    for s in range(0, n, 240):
        e = min(s+240, n) - 1
        start = eq[s-1] if s > 0 else 1000.0
        blocks.append(eq[e]-start)
    return r, blocks

def report(label, r, blocks, n):
    t240 = r['trades'] / (n/240)
    print(f"{label}: pnl {r['pnl']:+7.2f} trades {r['trades']:3d} ({t240:4.1f}/240b) DD {r['max_dd']*100:4.2f}% "
          f"blk mean {statistics.mean(blocks):+6.2f} pos {sum(1 for x in blocks if x>0)}/{len(blocks)} worst {min(blocks):+6.2f}")

grid = list(itertools.product(
    [25, 40, 60],      # dip_bps
    [-20, 0],          # trend_thr (60m return bps)
    [150, 250],        # size
    [25, 40],          # tp_bps
    [30, 50],          # stop_bps
    [30, 60],          # max_hold
))
print("=== DEV ===")
dev_rows = []
for dip, thr, size, tp, stop, hold in grid:
    r, bl = run(dev, dip, 60, thr, size, tp, stop, hold, 3)
    dev_rows.append((r['pnl'], r['trades'], dip, thr, size, tp, stop, hold, r['max_dd'], bl))
    report(f"dip{dip} thr{thr} sz{size} tp{tp} st{stop} h{hold}", r, bl, len(dev))
dev_rows.sort(reverse=True)
print("\nTop dev rows, now OOS:")
for pnl, tr, dip, thr, size, tp, stop, hold, dd, bl in dev_rows[:10]:
    r, blo = run(oos, dip, 60, thr, size, tp, stop, hold, 3)
    report(f"OOS dip{dip} thr{thr} sz{size} tp{tp} st{stop} h{hold} (dev pnl {pnl:+.2f})", r, blo, len(oos))
