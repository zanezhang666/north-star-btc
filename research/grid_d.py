"""Grid D: core trend system with TRANCHE entry/exit (each $100-150 slice = a fill).
Default-long posture: enter on uptrend, exit on downtrend/trailing stop, re-enter on recovery.
Entry/exit sliced into tranches over consecutive bars (saves impact, generates fills).
"""
import sys; sys.path.insert(0, '.')
from backtest import *
import json, statistics

KIT = '/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500-kit/btc-race-4h-20261129-1500-kit'
dev = load_bars(KIT + '/dataset/bars/CBBTC.ndjson.gz')
cb = json.load(open('coinbase_btc_1m_nov20-28.json'))
oos = [{'t': c[0]*1000, 'o': c[3], 'h': c[2], 'l': c[1], 'c': c[4],
        'o_depth': 642000.0, 'c_depth': 642000.0} for c in cb]

def run_core(bars, enter_thr, exit_thr, tranche, n_tranches, trail_bps, use_ema=True):
    closes = [b['c'] for b in bars]
    n = len(bars)
    ef = ema(closes, 10)
    es = ema(closes, 60)
    ret60 = [(closes[i]/closes[i-60]-1)*10000 if i >= 60 else 0.0 for i in range(n)]
    stt = {'mode': 'flat', 'peak': 0.0, 'pending': 0, 'side': None}
    # pending tranches: list of remaining slices to send, one per bar
    def dec(st):
        k = st['idx']
        c = closes[k]
        # continue a tranche sequence first
        if stt['pending'] > 0:
            stt['pending'] -= 1
            if stt['side'] == 'buy':
                amt = min(tranche, st['cash'])
                if amt >= 100:
                    return ('buy', amt)
                stt['pending'] = 0
                return None
            else:
                if st['qty'] > 0:
                    # sell one tranche worth of qty (by value)
                    val = st['qty'] * c
                    frac = min(1.0, tranche / val) if val > 0 else 1.0
                    return ('sell', frac)
                stt['pending'] = 0
                return None
        if k < 61:
            return None
        trend_up = ret60[k] >= enter_thr and (not use_ema or ef[k] > es[k])
        trend_dn = ret60[k] <= exit_thr or (use_ema and ef[k] < es[k])
        if st['qty'] == 0 and trend_up:
            stt['side'] = 'buy'
            stt['pending'] = n_tranches - 1
            stt['peak'] = c
            amt = min(tranche, st['cash'])
            return ('buy', amt) if amt >= 100 else None
        if st['qty'] > 0:
            stt['peak'] = max(stt['peak'], c)
            if trend_dn or c <= stt['peak'] * (1 - trail_bps/10000.0):
                stt['side'] = 'sell'
                stt['pending'] = n_tranches - 1
                val = st['qty'] * c
                frac = min(1.0, tranche / val) if val > 0 else 1.0
                return ('sell', frac)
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
          f"blk mean {statistics.mean(blocks):+6.2f} pos {sum(1 for x in blocks if x>0)}/{len(blocks)} worst {min(blocks):+6.2f} best {max(blocks):+6.2f}")

print("=== DEV core-only ===")
for enter_thr, exit_thr, tranche, ntr, trail in [
    (30, -30, 150, 6, 100),
    (20, -20, 150, 6, 80),
    (40, -40, 150, 6, 120),
    (30, -30, 100, 9, 100),
    (0, -50, 150, 6, 150),
    (50, -30, 200, 5, 100),
]:
    r, bl = run_core(dev, enter_thr, exit_thr, tranche, ntr, trail)
    report(f"enter{enter_thr} exit{exit_thr} tr{tranche}x{ntr} trail{trail}", r, bl, len(dev))

print("\n=== OOS core-only ===")
for enter_thr, exit_thr, tranche, ntr, trail in [
    (30, -30, 150, 6, 100),
    (20, -20, 150, 6, 80),
    (40, -40, 150, 6, 120),
    (30, -30, 100, 9, 100),
    (0, -50, 150, 6, 150),
    (50, -30, 200, 5, 100),
]:
    r, bl = run_core(oos, enter_thr, exit_thr, tranche, ntr, trail)
    report(f"enter{enter_thr} exit{exit_thr} tr{tranche}x{ntr} trail{trail}", r, bl, len(oos))
