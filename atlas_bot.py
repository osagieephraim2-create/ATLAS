"""ATLAS: 168h breakout, 4R target, 8 markets, paper trading.
Live paper trades are saved in ledger.json and never recalculated. Writes site/data.json."""
import json, os, time, datetime as dt, urllib.request

UTC = dt.timezone.utc
FMT = '%Y-%m-%d %H:%M'
COST_PIPS = 2.0
LOOKBACK = 168
RR = 4.0
MAX_OPEN = 3                      # most paper trades open at once, across all markets
LIVE_START = '2026-12-25 00:00'   # the forward test starts here
ALL_SYMBOLS = {'EUR/USD': 0.0001, 'GBP/USD': 0.0001, 'USD/JPY': 0.01, 'XAU/USD': 0.1,
               'AUD/USD': 0.0001, 'USD/CHF': 0.0001, 'USD/CAD': 0.0001, 'NZD/USD': 0.0001}
LIVE = 'EUR/USD'
LEDGER = 'ledger.json'
HOUR = dt.timedelta(hours=1)

def parse(s, f=FMT):
    return dt.datetime.strptime(s, f).replace(tzinfo=UTC)

def fetch(symbol):
    """Finished hourly candles, oldest first: (start, open, high, low, close)."""
    url = ('https://api.twelvedata.com/time_series?symbol=' + symbol + '&interval=1h'
           '&outputsize=5000&timezone=UTC&apikey=' + os.environ['TWELVE_KEY'])
    with urllib.request.urlopen(url, timeout=60) as r:
        j = json.load(r)
    if 'values' not in j:
        raise RuntimeError(str(j.get('message', j))[:200])
    now = dt.datetime.now(UTC)
    rows = [(parse(x['datetime'], '%Y-%m-%d %H:%M:%S'), float(x['open']), float(x['high']),
             float(x['low']), float(x['close'])) for x in j['values']]
    return sorted(x for x in rows if x[0] + HOUR <= now and x[0].weekday() != 5)

def fetch_all():
    data = {}
    for n, symbol in enumerate(ALL_SYMBOLS):
        if n: time.sleep(8)
        for attempt in (1, 2):
            try:
                data[symbol] = fetch(symbol); break
            except Exception as e:
                print('Problem with', symbol, '-', type(e).__name__, str(e)[:200])
                if attempt == 1: time.sleep(65)
    return data

def steps(rows):
    daily = {}
    for row in rows:
        daily[row[0].date()] = row[4]
    days = list(daily); out = {}
    for i in range(21, len(days)):
        moves = [abs(daily[days[k]] - daily[days[k-1]]) for k in range(i-20, i)]
        out[days[i]] = 2 * sum(moves) / 20
    return out

def candidates(symbol, rows):
    """Every breakout in the data, as an unsaved trade."""
    v = [r[4] for r in rows]; step = steps(rows); out = []
    for t in range(LOOKBACK + 1, len(v)):
        hi = max(v[t-LOOKBACK:t]); lo = min(v[t-LOOKBACK:t])
        side = 1 if v[t] > hi and v[t-1] <= hi else -1 if v[t] < lo and v[t-1] >= lo else 0
        vol = step.get(rows[t][0].date())
        if not side or not vol: continue
        entry = v[t]; risk = vol / 2
        out.append(dict(symbol=symbol, time=(rows[t][0] + HOUR).strftime(FMT),
            side='BUY' if side > 0 else 'SELL', entry=entry, stop=entry - side*risk,
            target=entry + side*risk*RR, status='OPEN', exit_time=None, r=None))
    return out

def settle(tr, rows):
    """Close an open trade using each later candle's high and low. Stop is checked first."""
    if tr['status'] != 'OPEN': return
    side = 1 if tr['side'] == 'BUY' else -1
    start = parse(tr['time']); risk = abs(tr['entry'] - tr['stop'])
    for t, o, h, l, c in rows:
        if t < start: continue
        worst, best = (l, h) if side > 0 else (h, l)
        if side*(worst - tr['stop']) <= 0:
            price = o if side*(o - tr['stop']) < 0 else tr['stop']   # gaps fill at the open
            status = 'STOP'
        elif side*(best - tr['target']) >= 0:
            price, status = tr['target'], 'TARGET'
        else:
            continue
        tr['status'] = status
        tr['exit_time'] = (t + HOUR).strftime(FMT)
        tr['r'] = round(side*(price - tr['entry'])/risk - COST_PIPS*ALL_SYMBOLS[tr['symbol']]/risk, 3)
        return

def add_trades(book, new, data):
    """Accept signals in time order: one per market, MAX_OPEN in total."""
    added = []
    for tr in sorted(new, key=lambda x: (x['time'], x['symbol'])):
        active = [x for x in book if x['time'] <= tr['time']
                  and (x['exit_time'] is None or x['exit_time'] > tr['time'])]
        if len(active) >= MAX_OPEN or any(x['symbol'] == tr['symbol'] for x in active):
            continue
        settle(tr, data[tr['symbol']]); book.append(tr); added.append(tr)
    return added

def scoreboard(trades):
    closed = sorted((t for t in trades if t['status'] != 'OPEN'), key=lambda t: t['exit_time'])
    wins = sum(1 for t in closed if t['status'] == 'TARGET')
    total_r = round(sum(t['r'] for t in closed), 2)
    equity = []; run = 0.0; peak = 0.0; max_dd = 0.0
    for t in closed:
        run += t['r']; equity.append(round(run, 2))
        peak = max(peak, run); max_dd = max(max_dd, peak - run)
    return dict(closed=len(closed), wins=wins, losses=len(closed)-wins,
        open=len(trades)-len(closed),
        win_rate=round(100*wins/len(closed), 1) if closed else None,
        total_r=total_r, max_dd_r=round(max_dd, 2), equity=equity,
        expectancy_r=round(total_r/len(closed), 3) if closed else None)

def build(data, state, now):
    """Updates state (the ledger) in place and returns what the page shows."""
    book = state.setdefault('trades', []); checked = state.setdefault('checked', {})
    for tr in book:
        if tr['symbol'] in data: settle(tr, data[tr['symbol']])
    past, new = [], []
    for symbol, rows in data.items():
        for tr in candidates(symbol, rows):
            if tr['time'] < LIVE_START:
                past.append(tr)
            elif tr['time'] > checked.get(symbol, ''):
                new.append(tr)
        if rows: checked[symbol] = (rows[-1][0] + HOUR).strftime(FMT)
    added = add_trades(book, new, data)
    for tr in added:
        tr['late'] = now - parse(tr['time']) > dt.timedelta(minutes=90)
    history = []
    add_trades(history, past, data)
    ref = data.get(LIVE) or next(iter(data.values()))
    recent = lambda t: t['status'] == 'OPEN' and now - parse(t['time']) <= dt.timedelta(minutes=90)
    show = sorted(book, key=lambda t: t['time'])[-20:][::-1]
    return dict(price=ref[-1][4], asof=(ref[-1][0] + HOUR).strftime(FMT), live_start=LIVE_START,
        chart=[r[4] for r in ref[-72:]], candles=[list(r[1:]) for r in ref[-72:]],
        signals=[t for t in book if recent(t)], alerts=[t for t in added if recent(t)],
        missing=[s for s in ALL_SYMBOLS if s not in data],
        paper=show, score=scoreboard(history), live=scoreboard(book))

if __name__ == '__main__':
    data = fetch_all()
    if not data:
        raise SystemExit('No prices downloaded for any market. Check the key and the messages above.')
    try:
        with open(LEDGER) as f: state = json.load(f)
    except FileNotFoundError:
        state = {}
    out = build(data, state, dt.datetime.now(UTC))
    with open(LEDGER, 'w') as f: json.dump(state, f, indent=1, sort_keys=True)
    os.makedirs('site', exist_ok=True)
    with open('site/data.json', 'w') as f: json.dump(out, f)
    for name in ('index.html', 'sw.js'):
        if os.path.exists(name):
            with open(name) as a, open('site/' + name, 'w') as b:
                b.write(a.read())
    print(out['asof'], 'new alerts:', len(out['alerts']), 'missing:', out['missing'])