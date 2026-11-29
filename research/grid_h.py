"""Grid H: FINAL v2 — full $1000 core (10 x $100 tranches) + 2-bar rebalance cycles.
Cycle: bar k sell $110-worth (1 fill), bar k+1 buy $110 (1 fill). Needs no cash
buffer (sell funds the buy). Front-loaded to 20 fills by ~bar 60, then stop.
Core exit: ret30 <= -X or trailing stop Y. Re-enter: ret30 >= +Z.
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
         'exited': False, 'cycle': 0, 'last_cycle': -10**9}  # cycle: 0 none, 1 sold-waiting-buyback
    def dec(st):
        k = st['idx']
        c = closes[k]
        # tranche continuation (core entry/exit)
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
        # cycle buy-back (the sell filled last bar; cash is now ~$110)
        if S['cycle'] == 1:
            S['cycle'] = 0
            if st['cash'] >= 100 and st['qty'] * c > 0:
                S['fills'] += 1
                return ('buy', min(110.0, st['cash']))
            return None
        # core entry
        if st['qty'] == 0 and not S['core']:
            if S['exited'] and ret30[k] < reenter:
                return None
            S['exited'] = False
            S['side'] = 'buy'
            S['pending'] = 9
            S['peak'] = c
            S['core'] = True
            amt = min(100.0, st['cash'])
            S['fills'] += 1
            return ('buy', amt) if amt >= 100 else None
        if st['qty'] > 0 and S['core']:
            S['peak'] = max(S['peak'], c)
            if ret30[k] <= exit_ret30 or c <= S['peak'] * (1 - trail/10000.0):
                S['cycle'] = 0  # cancel any pending buy-back
                S['side'] = 'sell'
                S['pending'] = 9
                S['core'] = False
                S['exited'] = True
                val = st['qty'] * c
                amt = min(110.0, val)
                frac = 1.0 if amt >= val * 0.999 else amt / val
                S['fills'] += 1
                return ('sell', frac)
            # front-loaded 2-bar cycles until 20 fills
            if S['fills'] < 20 and k - S['last_cycle'] >= 4 and st['qty'] * c > 220:
                S['last_cycle'] = k
                S['cycle'] = 1
                frac = 110.0 / (st['qty'] * c)
                S['fills'] += 1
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

print("=== DEV final v2 ===")
for exit30, trail, reenter in [(-150, 250, 80), (-150, 250, 50), (-200, 300, 80), (-120, 200, 50), (-150, 300, 80)]:
    r, bl = run(dev, exit30, trail, reenter)
    report(f"exit{exit30} trail{trail} reenter{reenter}", r, bl, len(dev))

print("\n=== OOS final v2 ===")
for exit30, trail, reenter in [(-150, 250, 80), (-150, 250, 50), (-200, 300, 80), (-120, 200, 50), (-150, 300, 80)]:
    r, bl = run(oos, exit30, trail, reenter)
    report(f"exit{exit30} trail{trail} reenter{reenter}", r, bl, len(oos))
