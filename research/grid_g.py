"""Grid G: FINAL strategy.
Core $800 (8 x $100 buy tranches), cash $200. Exit in $110-worth sell tranches.
Exit: ret30 <= -X or trailing stop Y from peak. Re-enter: ret30 >= +Z.
Pairs: sell $110-worth + buy $100, front-loaded to 20 fills by bar ~120, then
only if behind pace; pace lots ($100 buy, sell 3 bars later) when flat+behind.
"""
import sys; sys.path.insert(0, '.')
from backtest import *
import json, statistics

KIT = '/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500-kit/btc-race-4h-20261129-1500-kit'
dev = load_bars(KIT + '/dataset/bars/CBBTC.ndjson.gz')
cb = json.load(open('coinbase_btc_1m_nov20-28.json'))
oos = [{'t': c[0]*1000, 'o': c[3], 'h': c[2], 'l': c[1], 'c': c[4],
        'o_depth': 642000.0, 'c_depth': 642000.0} for c in cb]

def run(bars, exit_ret30, trail, reenter):
    closes = [b['c'] for b in bars]
    n = len(bars)
    ret30 = [(closes[i]/closes[i-30]-1)*10000 if i >= 30 else 0.0 for i in range(n)]
    S = {'peak': 0.0, 'pending': 0, 'side': None, 'fills': 0, 'core': False,
         'exited': False, 'last_pair': -10**9, 'pace_lot_bar': -10**9}
    def dec(st):
        k = st['idx']
        c = closes[k]
        if S['pending'] > 0:
            S['pending'] -= 1
            if S['side'] == 'buy':
                amt = min(100.0, st['cash'])
                if amt >= 100:
                    S['fills'] += 1
                    return ('buy', amt)
                S['pending'] = 0
                return None
            else:
                if st['qty'] > 0:
                    val = st['qty'] * c
                    amt = min(110.0, val)
                    frac = 1.0 if amt >= val * 0.999 else amt / val
                    S['fills'] += 1
                    return ('sell', frac)
                S['pending'] = 0
                return None
        if k < 5:
            return None
        # pace-lot sale 3 bars after buying it (only when not holding core)
        if S['pace_lot_bar'] >= 0 and k - S['pace_lot_bar'] >= 3 and st['qty'] > 0 and not S['core']:
            S['pace_lot_bar'] = -10**9
            val = st['qty'] * c
            frac = 1.0 if val <= 110 else 110.0 / val
            S['fills'] += 1
            return ('sell', frac)
        # core entry (pace lot merges into core if a signal fires while holding one)
        if not S['core'] and S['pace_lot_bar'] < 0:
            if st['qty'] == 0:
                if S['exited'] and ret30[k] < reenter:
                    if S['fills'] < 20 and st['cash'] >= 100 and k >= 30:
                        S['pace_lot_bar'] = k
                        S['fills'] += 1
                        return ('buy', 100.0)
                    return None
                S['exited'] = False
                S['side'] = 'buy'
                S['pending'] = 7
                S['peak'] = c
                S['core'] = True
                amt = min(100.0, st['cash'])
                S['fills'] += 1
                return ('buy', amt) if amt >= 100 else None
            else:
                # holding a pace lot and core signal fires: adopt it as core
                if (not S['exited']) or ret30[k] >= reenter:
                    S['exited'] = False
                    S['side'] = 'buy'
                    # remaining tranches to reach ~$800
                    need = max(0, int((800 - st['qty'] * c) // 100))
                    S['pending'] = need
                    S['peak'] = c
                    S['core'] = True
                    if need > 0:
                        amt = min(100.0, st['cash'])
                        S['fills'] += 1
                        return ('buy', amt) if amt >= 100 else None
                    return None
                return None
        if st['qty'] > 0 and S['core']:
            S['peak'] = max(S['peak'], c)
            if ret30[k] <= exit_ret30 or c <= S['peak'] * (1 - trail/10000.0):
                S['side'] = 'sell'
                S['pending'] = 7
                S['core'] = False
                S['exited'] = True
                val = st['qty'] * c
                amt = min(110.0, val)
                frac = 1.0 if amt >= val * 0.999 else amt / val
                S['fills'] += 1
                return ('sell', frac)
            frontload = S['fills'] < 20 and k <= 120 and k - S['last_pair'] >= 6
            catchup = S['fills'] < 20 and k > 120 and k - S['last_pair'] >= 3
            if (frontload or catchup) and st['cash'] >= 100 and st['qty'] * c > 220:
                S['last_pair'] = k
                frac = 110.0 / (st['qty'] * c)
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

print("=== DEV final ===")
for exit30, trail, reenter in [(-150, 250, 50), (-150, 250, 80), (-200, 300, 80), (-120, 200, 50), (-150, 300, 50)]:
    r, bl = run(dev, exit30, trail, reenter)
    report(f"exit{exit30} trail{trail} reenter{reenter}", r, bl, len(dev))

print("\n=== OOS final ===")
for exit30, trail, reenter in [(-150, 250, 50), (-150, 250, 80), (-200, 300, 80), (-120, 200, 50), (-150, 300, 50)]:
    r, bl = run(oos, exit30, trail, reenter)
    report(f"exit{exit30} trail{trail} reenter{reenter}", r, bl, len(oos))
