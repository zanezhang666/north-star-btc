"""Research backtester for the BTC scalp race (bars-replay/v1 fill model).

Mimics the harness: orders decided on bar k's close fill at bar k+1's open,
buy pays open*(1+2bps slip)*(1+a/D_open), sell gets open/(1+a/D_open)*(1-2bps),
4bps fee on every fill. Single symbol CBBTC, long only, $1000 start.
Depth D = o_depth of the fill bar (USDC raw units, price_scale 5, quote_scale 6).
"""
import gzip, json, math

def load_bars(path):
    bars = []
    with gzip.open(path, 'rt') as f:
        for line in f:
            b = json.loads(line)
            bars.append({
                't': b['t'],
                'o': int(b['o']) / 1e5,
                'h': int(b['h']) / 1e5,
                'l': int(b['l']) / 1e5,
                'c': int(b['c']) / 1e5,
                'o_depth': int(b['o_depth'][0]) / 1e6,  # USDC
                'c_depth': int(b['c_depth'][0]) / 1e6,
            })
    return bars

FEE = 0.0004
SLIP = 0.0002
MIN_NOTIONAL = 100.0

def backtest(bars, decide, start_cash=1000.0):
    """decide(state) -> ('buy', notional) | ('sell', qty_frac) | None.
    state: dict with closes list, idx, cash, qty, cost, equity history."""
    cash = start_cash
    qty = 0.0
    cost = 0.0  # cost basis of position in USDC
    closes = [b['c'] for b in bars]
    equity_curve = []
    trades = 0
    pending = []  # list of (side, amount) decided at bar k, fill at bar k+1 open
    peak = start_cash
    max_dd = 0.0
    fills_log = []
    for k in range(len(bars)):
        # fill pending orders at this bar's open, in order
        for (side, amount) in pending:
            bar = bars[k]
            D = bar['o_depth']
            if side == 'buy':
                notional = min(amount, cash)
                if notional >= MIN_NOTIONAL:
                    impact = notional / D
                    fill_price = bar['o'] * (1 + SLIP) * (1 + impact)
                    fee = notional * FEE
                    q = (notional - fee) / fill_price
                    qty += q
                    cost += notional
                    cash -= notional
                    trades += 1
                    fills_log.append((k, 'buy', notional, fill_price))
            else:  # sell qty fraction
                q = qty * amount
                if q > 0:
                    val = q * bar['o']
                    if val >= MIN_NOTIONAL or amount >= 0.999:
                        impact = val / D
                        fill_price = bar['o'] * (1 - SLIP) / (1 + impact)
                        gross = q * fill_price
                        fee = gross * FEE
                        cash += gross - fee
                        cost -= cost * (q / qty) if qty else 0
                        qty -= q
                        trades += 1
                        fills_log.append((k, 'sell', gross, fill_price))
        pending = []
        # equity at close
        eq = cash + qty * bars[k]['c']
        equity_curve.append(eq)
        peak = max(peak, eq)
        max_dd = max(max_dd, (peak - eq) / peak if peak else 0)
        # decide on this bar's close (fills next bar)
        if k < len(bars) - 1:
            st = {'idx': k, 'closes': closes, 'cash': cash, 'qty': qty,
                  'cost': cost, 'bars': bars, 'equity': eq}
            d = decide(st)
            if d is None:
                pending = []
            elif isinstance(d, list):
                pending = d
            else:
                pending = [d]
    # flatten at last close
    if qty > 0:
        bar = bars[-1]
        D = bar['c_depth']
        val = qty * bar['c']
        impact = val / D
        fill_price = bar['c'] * (1 - SLIP) / (1 + impact)
        gross = qty * fill_price
        fee = gross * FEE
        cash += gross - fee
        qty = 0.0
        trades += 1
        fills_log.append((len(bars) - 1, 'flatten', gross, fill_price))
    return {
        'pnl': cash - start_cash,
        'final_cash': cash,
        'trades': trades,
        'max_dd': max_dd,
        'equity_curve': equity_curve,
        'fills': fills_log,
    }

def block_pnl(res, bars, nblocks=6):
    eq = res['equity_curve']
    out = []
    n = len(bars)
    for k in range(nblocks):
        a = k * n // nblocks
        b = (k + 1) * n // nblocks - 1
        start = eq[a - 1] if a > 0 else 1000.0
        out.append(eq[b] - start)
    return out

def ema(series, n):
    k = 2.0 / (n + 1)
    out = []
    e = None
    for v in series:
        e = v if e is None else v * k + e * (1 - k)
        out.append(e)
    return out

def sma(series, n):
    out = []
    s = 0.0
    for i, v in enumerate(series):
        s += v
        if i >= n:
            s -= series[i - n]
        out.append(s / min(i + 1, n))
    return out
