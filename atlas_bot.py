"""ATLAS: fetch hourly EUR/USD, look for head and shoulders, write data.json. No installs needed."""
import json, os, datetime as dt, urllib.request

UTC = dt.timezone.utc
TARGET = 0.3          # target as a share of the stop

def fetch():
    url = ('https://api.twelvedata.com/time_series?symbol=EUR/USD&interval=1h'
           '&outputsize=5000&timezone=UTC&apikey=' + os.environ['TWELVE_KEY'])
    with urllib.request.urlopen(url, timeout=60) as r:
        j = json.load(r)
    if 'values' not in j:
        raise SystemExit('Data service said: ' + str(j.get('message', j))[:300])
    rows = [(dt.datetime.strptime(x['datetime'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=UTC),
             float(x['close'])) for x in j['values']]
    now = dt.datetime.now(UTC)
    # oldest first, finished hours only, no Saturdays
    return sorted(x for x in rows if x[0] + dt.timedelta(hours=1) <= now and x[0].weekday() != 5)

def steps(rows):
    """Stop distance for each day: 2 x average daily move over the 20 days before it."""
    daily = {}
    for t, c in rows:
        daily[t.date()] = c
    days = list(daily); out = {}
    for i in range(21, len(days)):
        moves = [abs(daily[days[k]] - daily[days[k-1]]) for k in range(i-20, i)]
        out[days[i]] = 2 * sum(moves) / 20
    return out

def signals(rows):
    """Return {index: +1 or -1} using the same rules as the backtest."""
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
                    found[t] = side
    return found

def build(rows, now):
    t, price = rows[-1]
    closed = t + dt.timedelta(hours=1)
    side = signals(rows).get(len(rows)-1, 0)
    stop = steps(rows).get(t.date())
    stale = now - closed > dt.timedelta(hours=2)
    out = dict(price=price, asof=closed.strftime('%Y-%m-%d %H:%M'), chart=[c for _, c in rows[-72:]],
               signal='WAIT', stale=stale)
    if side and stop and not stale:
        out.update(signal='BUY' if side > 0 else 'SELL', entry=price,
                   stop=price - side*stop, target=price + side*stop*TARGET)
    return out

if __name__ == '__main__':
    data = build(fetch(), dt.datetime.now(UTC))
    os.makedirs('site', exist_ok=True)
    json.dump(data, open('site/data.json', 'w'))
    with open('index.html') as a, open('site/index.html', 'w') as b:
        b.write(a.read())
    print(data['asof'], data['price'], data['signal'])
