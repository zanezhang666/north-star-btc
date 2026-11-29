"""Strategy grid search on the dev window.
Families:
 A: Donchian breakout + trailing stop / exit-low breakout
 B: Dip-buy mean reversion with trend filter
 C: Momentum (return over lookback) + trailing stop
Scoring: dev PnL, per-4h-block PnL, trades per 240 bars, max DD.
"""
import sys; sys.path.insert(0, '.')
from backtest import *
import itertools, json

KIT = '/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500-kit/btc-race-4h-20261129-1500-kit'
bars = load_bars(KIT + '/dataset/bars/CBBTC.ndjson.gz')
closes = [b['c'] for b in bars]
highs = [b['h'] for b in bars]
lows = [b['l'] for b in bars]
N = len(bars)

def rolling_max(arr, n):
    out = []
    for i in range(N):
        out.append(max(arr[max(0, i - n + 1):i + 1]))
    return out

def rolling_min(arr, n):
    out = []
    for i in range(N):
        out.append(min(arr[max(0, i - n + 1):i + 1]))
    return out

def evaluate(decide, label):
    r = backtest(bars, decide)
    bl = block_pnl(r, bars)
    t240 = r['trades'] * 240 / N
    print(f"{label}: pnl {r['pnl']:+7.2f} trades {r['trades']:3d} (~{t240:4.1f}/240b) maxDD {r['max_dd']*100:5.2f}% blocks {['%+.2f' % x for x in bl]}")
    return r

# ---- Family A: Donchian breakout + trailing stop ----
def make_donchian(n_hi, n_lo, size, stop_bps, max_hold, cooldown):
    hi = rolling_max(highs, n_hi)
    lo = rolling_min(lows, n_lo)
    stop = stop_bps / 10000.0
    state = {'peak': 0.0, 'entry_bar': -10**9, 'last_exit': -10**9}
    def dec(st):
        k = st['idx']
        c = closes[k]
        if st['qty'] > 0:
            state['peak'] = max(state['peak'], c)
            # trailing stop
            if c <= state['peak'] * (1 - stop):
                state['last_exit'] = k
                return ('sell', 1.0)
            # exit on low breakout
            if k > 1 and c < lo[k - 1]:
                state['last_exit'] = k
                return ('sell', 1.0)
            # time stop
            if k - state['entry_bar'] >= max_hold:
                state['last_exit'] = k
                return ('sell', 1.0)
            return None
        if k < n_hi or k - state['last_exit'] < cooldown:
            return None
        if c > hi[k - 1]:  # breakout above prior N-bar high
            state['peak'] = c
            state['entry_bar'] = k
            return ('buy', min(size, st['cash']))
        return None
    return dec

print("=== Family A: Donchian breakout ===")
best = []
for n_hi, n_lo, size, stop_bps, max_hold in itertools.product(
        [20, 30, 60], [10, 20], [150, 250, 500], [30, 60, 100], [30, 60, 120]):
    r = backtest(bars, make_donchian(n_hi, n_lo, size, stop_bps, max_hold, 3))
    bl = block_pnl(r, bars)
    t240 = r['trades'] * 240 / N
    score = (r['pnl'], min(bl), sum(1 for x in bl if x > 0))
    best.append((r['pnl'], min(bl), sum(1 for x in bl if x > 0), t240, r['max_dd'], n_hi, n_lo, size, stop_bps, max_hold, r['trades']))
best.sort(reverse=True)
for b in best[:12]:
    print(f"pnl {b[0]:+7.2f} worstBlk {b[1]:+6.2f} posBlk {b[2]}/6 t240 {b[3]:4.1f} DD {b[4]*100:4.2f}% N={b[5]}/{b[6]} size={b[7]} stop={b[8]} hold={b[9]} trades={b[10]}")
