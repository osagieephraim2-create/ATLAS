"""ATLAS: 168h breakout, 4R target, 8 markets, paper trading. Writes site/data.json."""
import json, os, datetime as dt, urllib.request

UTC = dt.timezone.utc
COST_PIPS = 2.0
LOOKBACK = 168
RR = 4.0
LIVE_START = '2025-12-24 00:00'
ALL_SYMBOLS = {'EUR/USD': 0.0001, 'GBP/USD': 0.0001, 'USD/JPY': 0.01, 'XAU/USD': 0.1,
               'AUD/USD': 0.0001, 'USD/CHF': 0.0001, 'USD/CAD': 0.0001, 'NZD/USD': 0.0001}
LIVE = 'EUR/USD'
CANDLES = {}

def fetch(symbol):
    url = ('https://api.twelvedata.com/time_series?symbol=' + symbol + '&interval=1h'
           '&outputsize=5000&timezone=UTC&apikey=' + os.environ['TWELVE_KEY'])
    with urllib.request.urlopen(url, timeout=60) as r:
        j = json.load(r)
    if 'values' not in j:
        raise SystemExit('Data service said: ' + str(j.get('message', j))[:300])
    rows = [(dt.datetime.strptime(x['datetime'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=UTC),
             float(x['close'])) for x in j['values']]
    CANDLES[symbol] = {dt.datetime.strptime(x['datetime'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=UTC):
        [float(x['open']), float(x['high']), float(x['low']), float(x['close'])] for x in j['values']}
    now = dt.datetime.now(UTC)
    return sorted(x for x in rows if x[0] + dt.timedelta(hours=1) <= now and x[0].weekday() != 5)

def steps(rows):
    daily = {}
    for t, c in rows:
        daily[t.date()] = c
    days = list(daily); out = {}
    for i in range(21, len(days)):
        moves = [abs(daily[days[k]] - daily[days[k-1]]) for k in range(i-20, i)]
        out[days[i]] = 2 * sum(moves) / 20
    return out

def breakout_signals(rows, lookback=LOOKBACK):
    v = [c for _, c in rows]; found = {}
    for t in range(lookback + 1, len(v)):
        hi = max(v[t-lookback:t]); lo = min(v[t-lookback:t])
        if v[t] > hi and v[t-1] <= hi:
            found[t] = 1
        elif v[t] < lo and v[t-1] >= lo:
            found[t] = -1
    return found

def paper(symbol, rows):
    v = [c for _, c in rows]; step = steps(rows); trades = []; busy = -1
    pip = ALL_SYMBOLS[symbol]
    for t, side in sorted(breakout_signals(rows).items()):
        if t <= busy: continue
        vol = step.get(rows[t][0].date())
        if not vol: continue
        entry = v[t]; risk = vol / 2
        stop = entry - side*risk; target = entry + side*risk*RR
        status = 'OPEN'; exit_price = None; busy = len(v); held = None
        for j in range(t+1, len(v)):
            if side*(v[j]-target) >= 0:
                status, exit_price, busy, held = 'TARGET', target, j, j-t; break
            if side*(v[j]-stop) <= 0:
                status, exit_price, busy, held = 'STOP', stop, j, j-t; break
        r = round((exit_price-entry)*side/risk - COST_PIPS*pip/risk, 3) if exit_price else None
        trades.append(dict(symbol=symbol,
            time=(rows[t][0] + dt.timedelta(hours=1)).strftime('%Y-%m-%d %H:%M'),
            side='BUY' if side > 0 else 'SELL', entry=entry, stop=stop, target=target,
            status=status, held_hours=held, r=r))
    return trades

def scoreboard(trades):
    closed = [t for t in trades if t['status'] in ('TARGET', 'STOP')]
    wins = sum(1 for t in closed if t['status'] == 'TARGET')
    total_r = round(sum(t['r'] for t in closed), 2)
    equity = []; run = 0.0; peak = 0.0; max_dd = 0.0
    for t in closed:
        run += t['r']; equity.append(round(run, 2))
        peak = max(peak, run); max_dd = max(max_dd, peak - run)
    return dict(closed=len(closed), wins=wins, losses=len(closed)-wins,
        open=sum(1 for t in trades if t['status'] == 'OPEN'),
        win_rate=round(100*wins/len(closed), 1) if closed else None,
        total_r=total_r, max_dd_r=round(max_dd, 2), equity=equity,
        expectancy_r=round(total_r/len(closed), 3) if closed else None)

def build(all_data, now):
    all_trades = []
    for symbol, rows in all_data.items():
        all_trades += paper(symbol, rows)
    all_trades.sort(key=lambda t: t['time'])
    live_trades = [t for t in all_trades if t['time'] >= LIVE_START]
    t, price = all_data[LIVE][-1]
    closed = t + dt.timedelta(hours=1)
    asof = closed.strftime('%Y-%m-%d %H:%M')
    stale = now - closed > dt.timedelta(hours=2)
    signals = []
    if not stale:
        for tr in all_trades:
            if tr['time'] == asof and tr['status'] == 'OPEN':
                signals.append(dict(symbol=tr['symbol'], side=tr['side'],
                                    entry=tr['entry'], stop=tr['stop'], target=tr['target']))
    return dict(price=price, asof=asof, stale=stale, live_start=LIVE_START,
                chart=[c for _, c in all_data[LIVE][-72:]],
                candles=[CANDLES[LIVE][t] for t, _ in all_data[LIVE][-72:]],
                signals=signals, paper=all_trades[-20:][::-1],
                score=scoreboard(all_trades), live=scoreboard(live_trades))

if __name__ == '__main__':
    all_data = {symbol: fetch(symbol) for symbol in ALL_SYMBOLS}
    data = build(all_data, dt.datetime.now(UTC))
    os.makedirs('site', exist_ok=True)
    json.dump(data, open('site/data.json', 'w'))
    for name in ('index.html', 'sw.js'):
        if os.path.exists(name):
            with open(name) as a, open('site/' + name, 'w') as b:
                b.write(a.read())
    print(data['asof'], 'signals:', data['signals'])
    print('all:', {k: v for k, v in data['score'].items() if k != 'equity'})
    print('live:', {k: v for k, v in data['live'].items() if k != 'equity'})