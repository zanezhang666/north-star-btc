"""Signal-value analysis: what predicts the NEXT bars' moves (open-to-open, the
tradeable move after the 1-bar latency)? Uses dev bars + Coinbase OOS bars."""
import sys; sys.path.insert(0, '.')
from backtest import *
import json, statistics

KIT = '/home/hatch/workspace/goals/makefun-btc-race-4h-20261129-1500-kit/btc-race-4h-20261129-1500-kit'
bars = load_bars(KIT + '/dataset/bars/CBBTC.ndjson.gz')

# Coinbase OOS: [time, low, high, open, close, volume]
cb = json.load(open('coinbase_btc_1m_nov20-28.json'))
# coinbase returns [time, low, high, open, close, volume]
cb_bars = [{'t': c[0]*1000, 'o': c[3], 'h': c[2], 'l': c[1], 'c': c[4],
            'o_depth': 642000.0, 'c_depth': 642000.0} for c in cb]
print("coinbase bars:", len(cb_bars))

def analyze(name, bars):
    closes = [b['c'] for b in bars]
    opens = [b['o'] for b in bars]
    n = len(bars)
    # tradeable forward returns: from open(k+1) to open(k+1+h) — what a buy decided at k captures if held h bars
    def fwd_ret(k, h):
        if k + 1 + h >= n: return None
        return opens[k+1+h]/opens[k+1] - 1
    # signal: last 1m close-to-close return r(k)
    print(f"\n=== {name} ===")
    for thresh in [5, 10, 15, 20, 30]:
        for h in [1, 3, 5, 10, 20]:
            up, dn = [], []
            for k in range(1, n-1-h):
                r = closes[k]/closes[k-1]-1
                f = fwd_ret(k, h)
                if f is None: continue
                if r > thresh/10000: up.append(f)
                if r < -thresh/10000: dn.append(f)
            if up and dn:
                print(f"r(k)>{thresh:+d}bps -> fwd {h}b: mean {statistics.mean(up)*1e4:+6.1f}bps n={len(up)} | "
                      f"r(k)<{-thresh}bps -> fwd {h}b: mean {statistics.mean(dn)*1e4:+6.1f}bps n={len(dn)}")
    # signal: distance from 30-min SMA
    sma30 = sma(closes, 30)
    print("-- dip vs SMA30 --")
    for d in [10, 20, 30, 50]:
        for h in [5, 10, 20]:
            long_, short_ = [], []
            for k in range(30, n-1-h):
                dist = (closes[k]/sma30[k]-1)*1e4
                f = fwd_ret(k, h)
                if f is None: continue
                if dist < -d: long_.append(f)
                if dist > d: short_.append(f)
            if long_:
                print(f"dist<-{d}bps -> fwd {h}b: mean {statistics.mean(long_)*1e4:+6.1f}bps n={len(long_)} | "
                      f"dist>+{d}bps -> fwd {h}b: mean {statistics.mean(short_)*1e4:+6.1f}bps n={len(short_)}")

analyze("DEV", bars)
analyze("COINBASE OOS Nov20-28", cb_bars)
