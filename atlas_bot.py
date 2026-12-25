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

def signals(rows):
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

def paper(rows, target_share=TARGET):
    """Paper trades from past signals, one at a time, judged on hourly closes only."""
    v = [c for _, c in rows]; step = steps(rows); trades = []; busy = -1
    for t, side in sorted(signals(rows).items()):
        if t <= busy: continue
        d = step.get(rows[t][0].date())
        if not d: continue
        entry = v[t]; stop = entry - side*d; target = entry + side*d*target_share
        status = 'OPEN'; exit_price = None; busy = len(v); held = None
        for j in range(t+1, len(v)):
            if side*(v[j]-target) >= 0:
                status, exit_price, busy, held = 'TARGET', target, j, j-t; break
            if side*(v[j]-stop) <= 0:
                status, exit_price, busy, held = 'STOP', stop, j, j-t; break
        trades.append(dict(
            time=(rows[t][0] + dt.timedelta(hours=1)).strftime('%Y-%m-%d %H:%M'),
            side='BUY' if side > 0 else 'SELL', entry=entry, stop=stop, target=target,
            status=status, held_hours=held,
            pips=round((exit_price-entry)*side*10000, 1) if exit_price else None,
            r=round(target_share if status == 'TARGET' else -1.0, 2) if exit_price else None))
    return trades

def scoreboard(trades, target_share=TARGET):
    closed = [t for t in trades if t['status'] in ('TARGET', 'STOP')]
    wins = sum(1 for t in closed if t['status'] == 'TARGET')
    losses = len(closed) - wins
    total_r = round(sum(t['r'] for t in closed), 2)
    return dict(
        trades=len(trades),
        closed=len(closed),
        open=len(trades) - len(closed),
        wins=wins,
        losses=losses,
        win_rate=round(100 * wins / len(closed), 1) if closed else None,
        breakeven_rate=round(100 / (1 + target_share), 1),
        total_pips=round(sum(t['pips'] for t in closed), 1),
        total_r=total_r,
        expectancy_r=round(total_r / len(closed), 3) if closed else None,
    )

def sweep(rows):
    print('TARGET SWEEP  (same signals, same stops)')
    print('target  trades  W/L     win%   breakeven%  totalR  expectancyR  pips    avgHoldH  maxHoldH')
    for ts in (0.3, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0):
        tr = paper(rows, ts)
        sc = scoreboard(tr, ts)
        held = [t['held_hours'] for t in tr if t['held_hours']]
        avg_h = round(sum(held)/len(held)) if held else 0
        max_h = max(held) if held else 0
        print(f"{ts:<7} {sc['closed']:<7} {sc['wins']}/{sc['losses']:<5} "
              f"{sc['win_rate']:<6} {sc['breakeven_rate']:<11} "
              f"{sc['total_r']:<7} {sc['expectancy_r']:<12} {sc['total_pips']:<7} {avg_h:<9} {max_h}")
    print()
    print('SPLIT-HALF TEST  (first half of trades vs second half)')
    print('target  half1: trades W/L totalR   half2: trades W/L totalR')
    for ts in (0.3, 1.0, 2.0, 3.0, 4.0):
        closed = [t for t in paper(rows, ts) if t['status'] in ('TARGET', 'STOP')]
        mid = len(closed)//2
        halves = []
        for part in (closed[:mid], closed[mid:]):
            w = sum(1 for t in part if t['status'] == 'TARGET')
            halves.append(f"{len(part)} trades {w}/{len(part)-w} {round(sum(t['r'] for t in part),2)}R")
        print(f"{ts:<7} {halves[0]:<28} {halves[1]}")

def build(rows, now):
    t, price = rows[-1]
    closed = t + dt.timedelta(hours=1)
    side = signals(rows).get(len(rows)-1, 0)
    stop = steps(rows).get(t.date())
    stale = now - closed > dt.timedelta(hours=2)
    trades = paper(rows)
    out = dict(price=price, asof=closed.strftime('%Y-%m-%d %H:%M'), chart=[c for _, c in rows[-72:]],
               signal='WAIT', stale=stale, paper=trades[-20:][::-1], score=scoreboard(trades))
    if side and stop and not stale:
        out.update(signal='BUY' if side > 0 else 'SELL', entry=price,
                   stop=price - side*stop, target=price + side*stop*TARGET)
    return out

if __name__ == '__main__':
    rows = fetch()
    sweep(rows)
    data = build(rows, dt.datetime.now(UTC))
    os.makedirs('site', exist_ok=True)
    json.dump(data, open('site/data.json', 'w'))
    with open('index.html') as a, open('site/index.html', 'w') as b:
        b.write(a.read())
    print(data['asof'], data['price'], data['signal'], data['score'])