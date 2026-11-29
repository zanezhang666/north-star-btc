"""Grid F: COMPLETE system.
Core: default-long, tranche entry $150x6, exit on sharp drop (ret30 <= -X) or
trailing stop Y bps from peak, re-enter on ret30 >= +Z.
Pace: front-loaded rebalance pairs (sell $100 + rebuy $100, same bar) while
fills < 20 and bar <= 100, one every 12 bars; fallback pace lots when flat.
"""
import sys; sys.path.insert(0, '.')
from backtest import *
import json, statistics

KIT = '/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500-kit/btc-race-4h-20261129-1500-kit'
dev = load_bars(KIT + '/dataset/bars/CBBTC.ndjson.gz')
cb = json.load(open('coinbase_btc_1m_nov20-28.json'))
oos = [{'t': c[0]*1000, 'o': c[3], 'h': c[2], 'l': c[1], 'c': c[4],
        'o_depth': 642000.0, 'c_depth': 642000.0} for c in cb]

def run(bars, exit_ret30, trail, reenter, tranche=150, ntr=6):
    closes = [b['c'] for b in bars]
    n = len(bars)
    ret30 = [(closes[i]/closes[i-30]-1)*10000 if i >= 30 else 0.0 for i in range(n)]
    ret5 = [(closes[i]/closes[i-5]-1)*10000 if i >= 5 else 0.0 for i in range(n)]
    S = {'peak': 0.0, 'pending': 0, 'side': None, 'fills': 0, 'core': False,
         'exited': False, 'entered': False, 'last_pair': -10**9, 'pace_lot_bar': -10**9}
    def dec(st):
        k = st['idx']
        c = closes[k]
        if S['pending'] > 0:
            S['pending'] -= 1
            if S['side'] == 'buy':
                amt = min(tranche, st['cash'])
                if amt >= 100:
                    S['fills'] += 1
                    return ('buy', amt)
                S['pending'] = 0
                return None
            else:
                if st['qty'] > 0:
                    val = st['qty'] * c
                    frac = min(1.0, tranche / val) if val > 0 else 1.0
                    S['fills'] += 1
                    return ('sell', frac)
                S['pending'] = 0
                return None
        if k < 5:
            return None
        # pace-lot sale: sell a flat pace lot 5 bars after buying it
        if S['pace_lot_bar'] >= 0 and k - S['pace_lot_bar'] >= 5 and st['qty'] > 0 and not S['core']:
            S['pace_lot_bar'] = -10**9
            val = st['qty'] * c
            frac = min(1.0, 100.0 / val) if val > 0 else 1.0
            S['fills'] += 1
            return ('sell', frac)
        # core entry
        if st['qty'] == 0 and not S['core'] and S['pace_lot_bar'] < 0:
            if S['exited']:
                if ret30[k] >= reenter:
                    S['exited'] = False
                else:
                    # flat + behind pace: buy a $100 pace lot
                    if S['fills'] < 20 * (k + 1) / 240.0 and st['cash'] >= 100 and k >= 30:
                        S['pace_lot_bar'] = k
                        S['fills'] += 1
                        return ('buy', 100.0)
                    return None
            elif ret5[k] <= -50 and not S['entered']:
                return None  # sharp drop in first bars: wait
            S['side'] = 'buy'
            S['pending'] = ntr - 1
            S['peak'] = c
            S['core'] = True
            S['entered'] = True
            amt = min(tranche, st['cash'])
            S['fills'] += 1
            return ('buy', amt) if amt >= 100 else None
        if st['qty'] > 0 and S['core']:
            S['peak'] = max(S['peak'], c)
            if ret30[k] <= exit_ret30 or c <= S['peak'] * (1 - trail/10000.0):
                S['side'] = 'sell'
                S['pending'] = ntr - 1
                S['core'] = False
                S['exited'] = True
                val = st['qty'] * c
                frac = min(1.0, tranche / val) if val > 0 else 1.0
                S['fills'] += 1
                return ('sell', frac)
            # front-loaded rebalance pairs
            if S['fills'] < 20 and k <= 100 and k - S['last_pair'] >= 12 and st['cash'] >= 100 and st['qty'] * c > 200:
                S['last_pair'] = k
                frac = 100.0 / (st['qty'] * c)
                S['fills'] += 2
                return [('sell', frac), ('buy', 100.0)]
            # fallback pairs later in the run if still behind
            if S['fills'] < 20 * (k + 1) / 240.0 and k > 200 and st['cash'] >= 100 and st['qty'] * c > 200:
                frac = 100.0 / (st['qty'] * c)
                S['fills'] += 2
                return [('sell', frac), ('buy', 100.0)]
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

print("=== DEV complete ===")
for exit30, trail, reenter in [(-150, 250, 50), (-150, 250, 80), (-120, 200, 50), (-200, 300, 80), (-100, 200, 60)]:
    r, bl = run(dev, exit30, trail, reenter)
    report(f"exit{exit30} trail{trail} reenter{reenter}", r, bl, len(dev))

print("\n=== OOS complete ===")
for exit30, trail, reenter in [(-150, 250, 50), (-150, 250, 80), (-120, 200, 50), (-200, 300, 80), (-100, 200, 60)]:
    r, bl = run(oos, exit30, trail, reenter)
    report(f"exit{exit30} trail{trail} reenter{reenter}", r, bl, len(oos))
