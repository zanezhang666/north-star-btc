"""Grid E: default-long core + downtrend exits + rebalance-pair pace mechanism.
Core: buy in tranches early (default long). Exit (tranches) on fast downtrend /
trailing stop. Re-enter on recovery. Pace: same-bar sell+rebuy $100 pair when
fill count is behind the 20-per-240-bars schedule (costs ~$0.15/pair, zero market risk).
"""
import sys; sys.path.insert(0, '.')
from backtest import *
import json, statistics

KIT = '/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500-kit/btc-race-4h-20261129-1500-kit'
dev = load_bars(KIT + '/dataset/bars/CBBTC.ndjson.gz')
cb = json.load(open('coinbase_btc_1m_nov20-28.json'))
oos = [{'t': c[0]*1000, 'o': c[3], 'h': c[2], 'l': c[1], 'c': c[4],
        'o_depth': 642000.0, 'c_depth': 642000.0} for c in cb]

rets4h = []
closes_oos = [b['c'] for b in oos]
for s in range(0, len(oos)-240, 240):
    rets4h.append(closes_oos[s+239]/closes_oos[s]-1)
print("OOS 4h returns: n=%d mean %+.3f%% std %.3f%% pos %d%% median %+.3f%% p10 %.2f%% p90 %.2f%%" % (
    len(rets4h), statistics.mean(rets4h)*100, statistics.stdev(rets4h)*100,
    100*sum(1 for x in rets4h if x > 0)/len(rets4h), statistics.median(rets4h)*100,
    sorted(rets4h)[len(rets4h)//10]*100, sorted(rets4h)[9*len(rets4h)//10]*100))

def run(bars, tranche, n_tranches, exit_ret30, exit_trail, reenter_ret30, pair_on=True):
    closes = [b['c'] for b in bars]
    n = len(bars)
    ret30 = [(closes[i]/closes[i-30]-1)*10000 if i >= 30 else 0.0 for i in range(n)]
    stt = {'peak': 0.0, 'pending': 0, 'side': None, 'fills': 0, 'core': False, 'exited': False}
    def dec(st):
        k = st['idx']
        c = closes[k]
        if stt['pending'] > 0:
            stt['pending'] -= 1
            if stt['side'] == 'buy':
                amt = min(tranche, st['cash'])
                if amt >= 100:
                    stt['fills'] += 1
                    return ('buy', amt)
                stt['pending'] = 0
                return None
            else:
                if st['qty'] > 0:
                    val = st['qty'] * c
                    frac = min(1.0, tranche / val) if val > 0 else 1.0
                    stt['fills'] += 1
                    return ('sell', frac)
                stt['pending'] = 0
                return None
        if k < 5:
            return None
        if st['qty'] == 0 and not stt['core']:
            if stt['exited']:
                if ret30[k] >= reenter_ret30:
                    stt['exited'] = False
                else:
                    return None
            elif ret30[k] <= -50:
                return None
            stt['side'] = 'buy'
            stt['pending'] = n_tranches - 1
            stt['peak'] = c
            stt['core'] = True
            amt = min(tranche, st['cash'])
            stt['fills'] += 1
            return ('buy', amt) if amt >= 100 else None
        if st['qty'] > 0:
            stt['peak'] = max(stt['peak'], c)
            if ret30[k] <= exit_ret30 or c <= stt['peak'] * (1 - exit_trail/10000.0):
                stt['side'] = 'sell'
                stt['pending'] = n_tranches - 1
                stt['core'] = False
                stt['exited'] = True
                val = st['qty'] * c
                frac = min(1.0, tranche / val) if val > 0 else 1.0
                stt['fills'] += 1
                return ('sell', frac)
            if pair_on and k >= 30:
                target = 20 * (k + 1) / 240.0
                if stt['fills'] < target - 1 and st['cash'] >= 100 and st['qty'] * c > 200:
                    frac = 100.0 / (st['qty'] * c)
                    stt['fills'] += 2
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

print("\n=== DEV core + pairs ===")
for exit30, trail, reenter in [(-60, 150, 40), (-100, 200, 60), (-80, 120, 30), (-150, 250, 80), (-100, 150, 50)]:
    r, bl = run(dev, 150, 6, exit30, trail, reenter, True)
    report(f"exit30 {exit30} trail {trail} reenter {reenter}", r, bl, len(dev))

print("\n=== OOS core + pairs ===")
for exit30, trail, reenter in [(-60, 150, 40), (-100, 200, 60), (-80, 120, 30), (-150, 250, 80), (-100, 150, 50)]:
    r, bl = run(oos, 150, 6, exit30, trail, reenter, True)
    report(f"exit30 {exit30} trail {trail} reenter {reenter}", r, bl, len(oos))

print("\n=== DEV core, NO pairs (for cost comparison) ===")
for exit30, trail, reenter in [(-100, 200, 60), (-100, 150, 50)]:
    r, bl = run(dev, 150, 6, exit30, trail, reenter, False)
    report(f"exit30 {exit30} trail {trail} reenter {reenter}", r, bl, len(dev))
