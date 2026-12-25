"""ATLAS strategy lab: hourly forex, test strategies, write data.json. No installs needed."""
import json, os, datetime as dt, urllib.request

UTC = dt.timezone.utc
TARGET = 0.3
COST_PIPS = 1.0
SYMBOLS = {'EUR/USD': 0.0001, 'GBP/USD': 0.0001, 'USD/JPY': 0.01, 'XAU/USD': 0.1}
UNTOUCHED = {'AUD/USD': 0.0001, 'USD/CHF': 0.0001, 'USD/CAD': 0.0001, 'NZD/USD': 0.0001}
LIVE = 'EUR/USD'

def fetch(symbol=LIVE):
    url = ('https://api.twelvedata.com/time_series?symbol=' + symbol + '&interval=1h'
           '&outputsize=5000&timezone=UTC&apikey=' + os.environ['TWELVE_KEY'])
    with urllib.request.urlopen(url, timeout=60) as r:
        j = json.load(r)
    if 'values' not in j:
        raise SystemExit('Data service said: ' + str(j.get('message', j))[:300])
    rows = [(dt.datetime.strptime(x['datetime'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=UTC),
             float(x['close'])) for x in j['values']]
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

def hs_signals(rows):
    v = [c for _, c in rows]; step = steps(rows); K = 3
    H, L, found = [], [], {}
    for t in range(2*K, len(v)):
        i = t - K; w = v[i-K:t+1]
        if v[i] == max(w): H.append((i, v[i]))
        if v[i] == min(w): L.append((i, v[i]))
        del H[:-3]; del L[:-3]
        tol = step.get(rows[t][0].date(), 0) / 8
        for pts, side, other in ((H, -1, L), (L, 1, H)):
            if len(pts) < 3: continue
            (a, pa), (b, pb), (e, pe) = pts
            mid = [p for j, p in other if a < j < e]
            if len(mid) >= 2 and side*(pa-pb) > 0 and side*(pe-pb) > 0 and abs(pa-pe) <= tol*2 and e > t-30:
                neck = sum(mid) / len(mid)
                if side*(v[t]-neck) > 0 and side*(v[t-1]-neck) <= 0:
                    found[t] = dict(side=side, head=pb, shoulder=pe, neck=neck)
    return found

STRATEGIES = {'head_shoulders': hs_signals}

def exits(name, sig, entry, vol):
    side = sig['side']
    if name == 'current':
        return entry - side*vol, entry + side*vol*TARGET
    if name.startswith('textbook_'):
        share = float(name.split('_')[1])
        height = abs(sig['head'] - sig['neck'])
        return sig['shoulder'], entry + side*height*share
    raise ValueError(name)

def paper(rows, strategy='head_shoulders', exit_name='current', pip=0.0001, cost=COST_PIPS, min_ratio=0.0):
    v = [c for _, c in rows]; step = steps(rows); trades = []; busy = -1
    for t, sig in sorted(STRATEGIES[strategy](rows).items()):
        if t <= busy: continue
        vol = step.get(rows[t][0].date())
        if not vol: continue
        side = sig['side']; entry = v[t]
        stop, target = exits(exit_name, sig, entry, vol)
        risk = abs(entry - stop)
        height = abs(sig['head'] - sig['neck'])
        bad = risk == 0 or side*(target-entry) <= 0 or side*(entry-stop) <= 0
        if bad or risk < min_ratio * height: continue
        status = 'OPEN'; exit_price = None; busy = len(v); held = None
        for j in range(t+1, len(v)):
            if side*(v[j]-target) >= 0:
                status, exit_price, busy, held = 'TARGET', target, j, j-t; break
            if side*(v[j]-stop) <= 0:
                status, exit_price, busy, held = 'STOP', stop, j, j-t; break
        gross_r = (exit_price-entry)*side/risk if exit_price else None
        cost_r = cost*pip/risk
        trades.append(dict(
            time=(rows[t][0] + dt.timedelta(hours=1)).strftime('%Y-%m-%d %H:%M'),
            side='BUY' if side > 0 else 'SELL', entry=entry, stop=stop, target=target,
            status=status, held_hours=held,
            pips=round((exit_price-entry)*side/pip - cost, 1) if exit_price else None,
            r=round(gross_r - cost_r, 3) if exit_price else None))
    return trades

def scoreboard(trades):
    closed = [t for t in trades if t['status'] in ('TARGET', 'STOP')]
    wins = sum(1 for t in closed if t['status'] == 'TARGET')
    total_r = round(sum(t['r'] for t in closed), 2)
    return dict(trades=len(trades), closed=len(closed), open=len(trades)-len(closed),
        wins=wins, losses=len(closed)-wins,
        win_rate=round(100*wins/len(closed), 1) if closed else None,
        breakeven_rate=round(100/(1+TARGET), 1),
        total_pips=round(sum(t['pips'] for t in closed), 1), total_r=total_r,
        expectancy_r=round(total_r/len(closed), 3) if closed else None)

def report(label, trades):
    sc = scoreboard(trades)
    closed = sorted((t for t in trades if t['status'] in ('TARGET', 'STOP')), key=lambda t: t['time'])
    mid = len(closed)//2
    h = [round(sum(t['r'] for t in part), 2) for part in (closed[:mid], closed[mid:])]
    held = [t['held_hours'] for t in closed if t['held_hours']]
    avg_h = round(sum(held)/len(held)) if held else 0
    print(f"{label}: {sc['closed']} trades {sc['wins']}/{sc['losses']} "
          f"win {sc['win_rate']}%  total {sc['total_r']}R  exp {sc['expectancy_r']}R  "
          f"halves {h[0]}R / {h[1]}R  avgHold {avg_h}h")

def lab(all_rows, untouched):
    print('SALVAGE TEST: textbook 1.0x, cost 2pip, min stop distance filter')
    print('filter = stop must be at least this share of pattern height')
    for ratio in (0.0, 0.2, 0.3, 0.5):
        orig, unt = [], []
        for symbol, rows in all_rows.items():
            orig += paper(rows, 'head_shoulders', 'textbook_1.0', SYMBOLS[symbol], 2.0, ratio)
        for symbol, rows in untouched.items():
            unt += paper(rows, 'head_shoulders', 'textbook_1.0', UNTOUCHED[symbol], 2.0, ratio)
        report(f"filter {ratio} ORIGINAL", orig)
        report(f"filter {ratio} UNTOUCHED", unt)
        report(f"filter {ratio} ALL 8", orig + unt)
        print()

def build(rows, now):
    t, price = rows[-1]
    closed = t + dt.timedelta(hours=1)
    sig = hs_signals(rows).get(len(rows)-1)
    vol = steps(rows).get(t.date())
    stale = now - closed > dt.timedelta(hours=2)
    trades = paper(rows)
    out = dict(price=price, asof=closed.strftime('%Y-%m-%d %H:%M'), chart=[c for _, c in rows[-72:]],
               signal='WAIT', stale=stale, paper=trades[-20:][::-1], score=scoreboard(trades))
    if sig and vol and not stale:
        stop, target = exits('current', sig, price, vol)
        out.update(signal='BUY' if sig['side'] > 0 else 'SELL', entry=price, stop=stop, target=target)
    return out

if __name__ == '__main__':
    all_rows = {symbol: fetch(symbol) for symbol in SYMBOLS}
    untouched = {symbol: fetch(symbol) for symbol in UNTOUCHED}
    lab(all_rows, untouched)
    data = build(all_rows[LIVE], dt.datetime.now(UTC))
    os.makedirs('site', exist_ok=True)
    json.dump(data, open('site/data.json', 'w'))
    with open('index.html') as a, open('site/index.html', 'w') as b:
        b.write(a.read())
    print(data['asof'], data['price'], data['signal'], data['score'])