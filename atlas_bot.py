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

def paper(rows, strategy='head_shoulders', exit_name='current', pip=0.0001, cost=COST_PIPS):
    v = [c for _, c in rows]; step = steps(rows); trades = []; busy = -1
    for t, sig in sorted(STRATEGIES[strategy](rows).items()):
        if t <= busy: continue
        vol = step.get(rows[t][0].date())
        if not vol: continue
        side = sig['side']; entry = v[t]
        stop, target = exits(exit_name, sig, entry, vol)
        risk = abs(entry - stop)
        if risk == 0 or side*(target-entry) <= 0