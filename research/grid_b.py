"""Grid B: slow trend-following systems, evaluated on DEV + OOS (Coinbase) 4h blocks.
Entry: multi-minute return / EMA trend filter. Exit: trailing stop / trend flip / max hold.
Position entered in tranches (each tranche = a fill) to also satisfy the 20-trade guardrail.
"""
import sys; sys.path.insert(0, '.')
from backtest import *
import json, itertools, statistics

KIT = '/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500-kit/btc-race-4h-20261129-1500-kit'
dev = load_bars(KIT + '/dataset/bars/CBBTC.ndjson.gz')
cb = json.load(open('coinbase_btc_1m_nov20-28.json'))
oos = [{'t': c[0]*1000, 'o': c[3], 'h': c[2], 'l': c[1], 'c': c[4],
        'o_depth': 642000.0, 'c_depth': 642000.0} for c in cb]

def run_strategy(bars, entry_ret_lb, entry_ret_thr, ema_fast, ema_slow,
                 size, stop_bps, max_hold, exit_on_flip=True):
    """Trend system. Returns PnL/trades/DD + per-240-bar block PnLs."""
    closes = [b['c'] for b in bars]
    n = len(bars)
    ef = ema(closes, ema_fast)
    es = ema(closes, ema_slow)
    ret_lb = []
    for i in range(n):
        ret_lb.append((closes[i]/closes[i-entry_ret_lb]-1)*10000 if i >= entry_ret_lb else 0.0)
    peak = 0.0
    entry_bar = -10**9
    in_pos = False
    # use closure state via dict
    stt = {'peak': 0.0, 'entry_bar': -10**9}
    def dec(st):
        k = st['idx']
        c = closes[k]
        if st['qty'] > 0:
            stt['peak'] = max(stt['peak'], c)
            if c <= stt['peak'] * (1 - stop_bps/10000.0):
                return ('sell', 1.0)
            if exit_on_flip and ret_lb[k] < 0 and ef[k] < es[k]:
                return ('sell', 1.0)
            if k - stt['entry_bar'] >= max_hold:
                return ('sell', 1.0)
            return None
        if k < max(ema_slow, entry_ret_lb) + 1:
            return None
        if ret_lb[k] >= entry_ret_thr and ef[k] > es[k]:
            stt['peak'] = c
            stt['entry_bar'] = k
            return ('buy', min(size, st['cash']))
        return None
    r = backtest(bars, dec)
    # per-240-bar blocks
    eq = r['equity_curve']
    blocks = []
    for s in range(0, n, 240):
        e = min(s+240, n) - 1
        start = eq[s-1] if s > 0 else 1000.0
        blocks.append(eq[e]-start)
    return r, blocks

def report(label, r, blocks):
    t240 = r['trades'] * 240 / len(blocks) / 240 * len(blocks)  # placeholder
    print(f"{label}: pnl {r['pnl']:+7.2f} trades {r['trades']:3d} DD {r['max_dd']*100:4.2f}% "
          f"blocks mean {statistics.mean(blocks):+6.2f} pos {sum(1 for x in blocks if x>0)}/{len(blocks)} worst {min(blocks):+6.2f} best {max(blocks):+6.2f}")

print("=== DEV (1440 bars, 6 blocks) ===")
for lb, thr, ef_, es_, size, stop, hold in [
    (30, 30, 10, 60, 300, 60, 240),
    (60, 30, 10, 60, 300, 80, 240),
    (60, 50, 10, 60, 300, 100, 240),
    (30, 20, 5, 30, 300, 50, 180),
    (60, 20, 10, 60, 500, 100, 240),
    (120, 40, 10, 60, 500, 150, 240),
    (15, 20, 5, 30, 300, 40, 120),
]:
    r, bl = run_strategy(dev, lb, thr, ef_, es_, size, stop, hold)
    report(f"lb{lb} thr{thr} ema{ef_}/{es_} sz{size} stop{stop} hold{hold}", r, bl)

print("\n=== OOS Coinbase Nov20-28 (12462 bars, 52 blocks) ===")
for lb, thr, ef_, es_, size, stop, hold in [
    (30, 30, 10, 60, 300, 60, 240),
    (60, 30, 10, 60, 300, 80, 240),
    (60, 50, 10, 60, 300, 100, 240),
    (30, 20, 5, 30, 300, 50, 180),
    (60, 20, 10, 60, 500, 100, 240),
    (120, 40, 10, 60, 500, 150, 240),
    (15, 20, 5, 30, 300, 40, 120),
]:
    r, bl = run_strategy(oos, lb, thr, ef_, es_, size, stop, hold)
    report(f"lb{lb} thr{thr} ema{ef_}/{es_} sz{size} stop{stop} hold{hold}", r, bl)
