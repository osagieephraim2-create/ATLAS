"""ATLAS v3: EUR/USD, wick rejection surf, five bots, paper only."""
import json, os, math, datetime as dt, urllib.request, urllib.parse
from collections import defaultdict

UTC = dt.timezone.utc
SYMBOL = "EUR/USD"
PIP = 0.0001
COST_PIPS = 1.0
TARGET_GROSS = 15.0
STOP_NET = 12.0
MAX_HOLD = 96
MIN_LEG_PIPS = 12.0
TIME_OFFSET_HOURS = 0
HISTORY_CHUNKS = 1

def fetch(interval="5min", end_date=None):
    params = dict(symbol=SYMBOL, interval=interval, outputsize=5000,
                  timezone="UTC", apikey=os.environ["TWELVE_KEY"])
    if end_date:
        params["end_date"] = end_date.strftime("%Y-%m-%d %H:%M:%S")
    url = "https://api.twelvedata.com/time_series?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as r:
        j = json.load(r)
    if "values" not in j:
        raise SystemExit("Data service said: " + str(j.get("message", j))[:300])
    mins = {"5min": 5, "15min": 15, "1h": 60}[interval]
    rows, now = [], dt.datetime.now(UTC)
    for x in j["values"]:
        t = dt.datetime.strptime(x["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        t = t - dt.timedelta(hours=TIME_OFFSET_HOURS)
        if t + dt.timedelta(minutes=mins) <= now and t.weekday() < 5:
            rows.append(dict(t=t, o=float(x["open"]), h=float(x["high"]),
                             l=float(x["low"]), c=float(x["close"])))
    return sorted(rows, key=lambda x: x["t"])

def fetch_history(interval="5min", chunks=HISTORY_CHUNKS):
    all_rows, end = {}, None
    for _ in range(chunks):
        rows = fetch(interval, end_date=end)
        if not rows:
            break
        for r in rows:
            all_rows[r["t"]] = r
        end = rows[0]["t"] + dt.timedelta(hours=TIME_OFFSET_HOURS)
    return [all_rows[t] for t in sorted(all_rows)]

def swings(c):
    raw = []
    for i in range(2, len(c) - 2):
        if c[i]["h"] > max(c[i-2]["h"], c[i-1]["h"], c[i+1]["h"], c[i+2]["h"]):
            raw.append(dict(i=i, known=i+2, kind="H", price=c[i]["h"]))
        if c[i]["l"] < min(c[i-2]["l"], c[i-1]["l"], c[i+1]["l"], c[i+2]["l"]):
            raw.append(dict(i=i, known=i+2, kind="L", price=c[i]["l"]))
    raw.sort(key=lambda x: (x["i"], x["kind"]))
    clean = []
    for s in raw:
        if clean and clean[-1]["kind"] == s["kind"]:
            if (s["kind"] == "H" and s["price"] > clean[-1]["price"]) or \
               (s["kind"] == "L" and s["price"] < clean[-1]["price"]):
                clean[-1] = s
        else:
            clean.append(s)
    return clean

def atr_pips(c, i, n=14):
    if i < n:
        return 0.0
    vals = [max(c[k]["h"]-c[k]["l"], abs(c[k]["h"]-c[k-1]["c"]),
                abs(c[k]["l"]-c[k-1]["c"])) for k in range(i-n+1, i+1)]
    return (sum(vals) / len(vals)) / PIP

def ema_series(c, n=50):
    k = 2 / (n + 1)
    out, ema = [], None
    for x in c:
        ema = x["c"] if ema is None else x["c"] * k + ema * (1 - k)
        out.append(ema)
    return out

def annotate_h1(c5, setups, c1):
    emas = ema_series(c1, 50)
    idx = 0
    for s in setups:
        t = c5[s["entry_i"]]["t"] if s["entry_i"] < len(c5) else c5[-1]["t"]
        while idx + 1 < len(c1) and c1[idx + 1]["t"] + dt.timedelta(hours=1) <= t:
            idx += 1
        while idx > 0 and c1[idx]["t"] + dt.timedelta(hours=1) > t:
            idx -= 1
        if idx < 55:
            s["h1_dir"] = 0
        else:
            above = c1[idx]["c"] > emas[idx]
            rising = emas[idx] > emas[idx - 5]
            s["h1_dir"] = 1 if (above and rising) else -1 if ((not above) and (not rising)) else 0
        s["aligned"] = (s["h1_dir"] == s["side"])
    return setups

def wick_features(c, pull_i, trigger_i, side):
    p, t = c[pull_i], c[trigger_i]
    if side == 1:
        rejection = (min(p["o"], p["c"]) - p["l"]) / PIP
        opposing = (t["h"] - max(t["o"], t["c"])) / PIP
    else:
        rejection = (p["h"] - max(p["o"], p["c"])) / PIP
        opposing = (min(t["o"], t["c"]) - t["l"]) / PIP
    wicks = []
    for k in range(max(0, trigger_i-4), trigger_i+1):
        x = c[k]
        wicks.append(((x["h"] - max(x["o"], x["c"])) +
                      (min(x["o"], x["c"]) - x["l"])) / PIP)
    rng = max(t["h"] - t["l"], PIP)
    close_pos = (t["c"] - t["l"]) / rng
    if side == -1:
        close_pos = 1 - close_pos
    return round(max(rejection, 0), 1), round(max(opposing, 0), 1), \
           round(sum(wicks)/len(wicks), 1), round(close_pos, 2)

def make_setup(c, side, major, base, pull_price, pull_i, j):
    entry = c[j+1]["o"]
    leg = max(abs(major["price"] - base["price"]) / PIP, 1)
    room = (major["price"] - entry) / PIP if side == 1 else (entry - major["price"]) / PIP
    pull_pct = abs(major["price"] - pull_price) / PIP / leg * 100
    rej, opp, avg_wick, close_pos = wick_features(c, pull_i, j, side)
    return dict(side=side, entry_i=j+1, entry=entry, room=round(room, 1),
                pullback_pct=round(pull_pct, 1), atr=round(atr_pips(c, j), 2),
                hour=c[j]["t"].hour, leg_pips=round(leg, 1),
                rejection_wick=rej, opposing_wick=opp, avg_wick=avg_wick,
                close_pos=close_pos, h1_dir=0, aligned=False, score=50)

def find_setups_wick(c):
    sw, found = swings(c), []
    for idx in range(2, len(sw)):
        s = sw[idx-2:idx+1]
        kinds = "".join(x["kind"] for x in s)
        side = 0
        major = base = guard = None
        if kinds == "HLH":
            prev_h, prev_l, hh = s
            if hh["price"] > prev_h["price"]:
                side, major, base, guard = 1, hh, prev_l, prev_l["price"]
        elif kinds == "LHL":
            prev_l, prev_h, ll = s
            if ll["price"] < prev_l["price"]:
                side, major, base, guard = -1, ll, prev_h, prev_h["price"]
        if side == 0:
            continue
        leg = abs(major["price"] - base["price"]) / PIP
        if leg < MIN_LEG_PIPS:
            continue
        for j in range(major["known"], min(major["known"]+24, len(c)-1)):
            x = c[j]
            rng = max(x["h"] - x["l"], PIP)
            if side == 1:
                if x["l"] <= guard:
                    break
                pulled = (major["price"] - x["l"]) / PIP >= 3
                lower = (min(x["o"], x["c"]) - x["l"]) / PIP
                upper = (x["h"] - max(x["o"], x["c"])) / PIP
                trigger = pulled and lower >= 2 and lower > upper \
                    and x["c"] > x["o"] and (x["c"] - x["l"]) / rng >= 0.7
                pull_price = x["l"]
            else:
                if x["h"] >= guard:
                    break
                pulled = (x["h"] - major["price"]) / PIP >= 3
                upper = (x["h"] - max(x["o"], x["c"])) / PIP
                lower = (min(x["o"], x["c"]) - x["l"]) / PIP
                trigger = pulled and upper >= 2 and upper > lower \
                    and x["c"] < x["o"] and (x["h"] - x["c"]) / rng >= 0.7
                pull_price = x["h"]
            if trigger:
                found.append(make_setup(c, side, major, base, pull_price, j, j))
                break
    seen, clean = set(), []
    for s in sorted(found, key=lambda x: x["entry_i"]):
        if s["entry_i"] not in seen:
            seen.add(s["entry_i"]); clean.append(s)
    return clean

def trade_net(c, s, target_gross, stop_net, max_hold=MAX_HOLD, cost=COST_PIPS):
    target = s["entry"] + s["side"] * target_gross * PIP
    stop = s["entry"] - s["side"] * (stop_net - cost) * PIP
    end = min(s["entry_i"] + max_hold, len(c))
    for j in range(s["entry_i"], end):
        hit_t = c[j]["h"] >= target if s["side"] == 1 else c[j]["l"] <= target
        hit_s = c[j]["l"] <= stop if s["side"] == 1 else c[j]["h"] >= stop
        if hit_s:
            return -stop_net
        if hit_t:
            return target_gross - cost
    if end - s["entry_i"] >= max_hold:
        return round(s["side"] * (c[end-1]["c"] - s["entry"]) / PIP - cost, 1)
    return None

def outcome(c, s):
    net = trade_net(c, s, TARGET_GROSS, STOP_NET)
    return None if net is None else (1 if net > 0 else 0)

def payoff_sweep(c, setups, cost=COST_PIPS):
    rows = []
    for target in (8, 10, 12, 15, 20, 25):
        for stop in (6, 8, 10, 12, 15):
            for hold in (24, 48, 96):
                nets = [trade_net(c, s, target, stop, hold, cost) for s in setups]
                nets = [n for n in nets if n is not None]
                if len(nets) < 8:
                    continue
                wins = sum(1 for n in nets if n > 0)
                rows.append(dict(target=target, stop=stop, hold=hold, runs=len(nets),
                                 win_rate=round(100*wins/len(nets), 1),
                                 net=round(sum(nets), 1),
                                 expectancy=round(sum(nets)/len(nets), 2)))
    return sorted(rows, key=lambda x: x["expectancy"], reverse=True)

def fixed_report(c, setups, label):
    nets = [trade_net(c, s, TARGET_GROSS, STOP_NET, MAX_HOLD) for s in setups]
    nets = [n for n in nets if n is not None]
    if not nets:
        return dict(group=label, runs=0)
    wins = sum(1 for n in nets if n > 0)
    return dict(group=label, runs=len(nets), win_rate=round(100*wins/len(nets), 1),
                net=round(sum(nets), 1), expectancy=round(sum(nets)/len(nets), 2))

def features(s):
    return [1.0, min(max(s["room"], 0), 20)/20, s["pullback_pct"]/100,
            min(s["atr"], 10)/10, 1.0 if 7 <= s["hour"] < 17 else 0.0,
            min(s["leg_pips"], 40)/40, min(s["rejection_wick"], 6)/6,
            min(s["opposing_wick"], 6)/6, min(s["avg_wick"], 8)/8,
            s["close_pos"], 1.0 if s["aligned"] else 0.0]

def sigmoid(z):
    return 1 / (1 + math.exp(-z))

def bot4_train(c, setups):
    labelled = [(s, outcome(c, s)) for s in setups]
    labelled = [(s, y) for s, y in labelled if y is not None]
    if len(labelled) < 40:
        return [0.0]*11, None, len(labelled), "Collecting labelled patterns."
    split = int(len(labelled) * 0.7)
    train, test = labelled[:split], labelled[split:]
    w = [0.0]*11
    for _ in range(300):
        for s, y in train:
            x = features(s)
            p = sigmoid(sum(wi*xi for wi, xi in zip(w, x)))
            for k in range(11):
                w[k] += 0.05 * (y - p) * x[k]
    correct = sum(1 for s, y in test
                  if (sigmoid(sum(wi*xi for wi, xi in zip(w, features(s)))) >= 0.5) == (y == 1))
    acc = round(100 * correct / len(test), 1) if test else None
    base = round(100 * sum(1 for s, y in test if y == 0) / len(test), 1) if test else None
    note = (f"Wick setups trained on {len(train)}, tested on {len(test)} unseen. "
            f"Accuracy {acc}% vs always-predict-loss {base}%. "
            f"Weights {[round(x,2) for x in w]}.")
    return w, acc, len(labelled), note

def bot3_predict(setups, weights):
    for s in setups:
        if all(v == 0 for v in weights):
            s["score"] = 50
        else:
            x = features(s)
            p = sigmoid(sum(wi*xi for wi, xi in zip(weights, x)))
            s["score"] = round(max(5, min(95, p * 100)))
    return setups

def run_trader(c, setups):
    trades, busy_until = [], -1
    daily = defaultdict(lambda: dict(losses=0, pips=0.0))
    diag = dict(busy_blocked=0, daily_blocked=0)
    for s in setups:
        entry_i, entry = s["entry_i"], s["entry"]
        if entry_i <= busy_until or entry_i >= len(c):
            if entry_i <= busy_until:
                diag["busy_blocked"] += 1
            continue
        t = c[entry_i]["t"]
        day = daily[t.date()]
        if day["losses"] >= 3 or day["pips"] >= 36:
            diag["daily_blocked"] += 1
            continue
        net = trade_net(c, s, TARGET_GROSS, STOP_NET)
        end = min(entry_i + MAX_HOLD, len(c))
        exit_i = end - 1
        target = entry + s["side"] * TARGET_GROSS * PIP
        stop = entry - s["side"] * (STOP_NET - COST_PIPS) * PIP
        for j in range(entry_i, end):
            hit_t = c[j]["h"] >= target if s["side"] == 1 else c[j]["l"] <= target
            hit_s = c[j]["l"] <= stop if s["side"] == 1 else c[j]["h"] >= stop
            if hit_s or hit_t:
                exit_i = j; break
        result = "OPEN" if net is None else ("WIN" if net > 0 else "LOSS")
        busy_until = exit_i
        if net is not None:
            day["pips"] += net
            if net < 0:
                day["losses"] += 1
        trades.append(dict(time=t.strftime("%Y-%m-%d %H:%M"),
                           side="BUY" if s["side"] == 1 else "SELL",
                           entry=round(entry, 5), score=s["score"],
                           result=result, net_pips=net))
    return trades, diag

def scoreboard(trades):
    closed = [t for t in trades if t["net_pips"] is not None]
    wins = sum(1 for t in closed if t["net_pips"] > 0)
    net = round(sum(t["net_pips"] for t in closed), 1)
    return dict(runs=len(closed), wins=wins,
                win_rate=round(100*wins/len(closed), 1) if closed else None,
                net_pips=net,
                expectancy=round(net/len(closed), 2) if closed else None)

def bot5_executor(bot_score, fresh_signal):
    passed = (bot_score["runs"] >= 100 and (bot_score["win_rate"] or 0) >= 52
              and (bot_score["expectancy"] or 0) > 0.5)
    if not passed:
        return "LOCKED", "No pass, no auto-trading. Needs 100 runs, 52%+ winrate, expectancy above +0.5."
    if not fresh_signal:
        return "READY", "Passed. Waiting for fresh signal. Demo first."
    return "TICKET READY", f"Demo ticket: {fresh_signal['side']} EUR/USD. Broker not connected."

if __name__ == "__main__":
    candles = fetch_history("5min", HISTORY_CHUNKS)
    candles_h1 = fetch_history("1h", 1)
    wick = annotate_h1(candles, find_setups_wick(candles), candles_h1)
    weights, accuracy, samples, learn_note = bot4_train(candles, wick)
    wick = bot3_predict(wick, weights)
    aligned = [s for s in wick if s["aligned"]]
    counter = [s for s in wick if not s["aligned"]]
    bot1, diag1 = run_trader(candles, counter)
    bot2, diag2 = run_trader(candles, aligned)
    s1, s2 = scoreboard(bot1), scoreboard(bot2)
    half = len(wick) // 2
    reports = [fixed_report(candles, wick, "wick_all"),
               fixed_report(candles, wick[:half], "wick_first_half"),
               fixed_report(candles, wick[half:], "wick_second_half"),
               fixed_report(candles, counter, "wick_counter_h1"),
               fixed_report(candles, aligned, "wick_h1_aligned")]
    last = candles[-1]
    fresh = None
    if counter and counter[-1]["entry_i"] >= len(candles) - 3:
        x = counter[-1]
        fresh = dict(side="BUY" if x["side"] == 1 else "SELL", score=x["score"])
    bot5_state, bot5_note = bot5_executor(s1, fresh)
    bots = [
        dict(name="Bot 1 · Trader", job="Wick rejection counter-H1, target 15 stop 12",
             state="PAPER", note="Main bot. Mean reversion, promoted on correct-time evidence.", **s1),
        dict(name="Bot 2 · Challenger", job="Wick rejection + H1 aligned",
             state="SHADOW", note="Must beat Bot 1 or be deleted.", **s2),
        dict(name="Bot 3 · Prediction", job="Wick pattern recognizer",
             state="TRAINED" if accuracy is not None else "LEARNING",
             runs=samples, win_rate=accuracy, net_pips="–", expectancy="–",
             note="Accuracy on unseen wick setups."),
        dict(name="Bot 4 · Learning", job="Trainer, split-half and cost stress",
             state="TRAINING", runs=samples, win_rate=None, net_pips="–", expectancy="–",
             note=learn_note),
        dict(name="Bot 5 · Auto-Trading", job="Executor only, raw spread account required",
             state=bot5_state, runs=0, win_rate=None, net_pips=0, expectancy="–",
             note=bot5_note),
    ]
    data = dict(price=last["c"],
                asof=(last["t"] + dt.timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M"),
                stale=dt.datetime.now(UTC) - last["t"] > dt.timedelta(minutes=20),
                signal=fresh, bots=bots, trades=bot1[-20:][::-1])
    os.makedirs("site", exist_ok=True)
    json.dump(data, open("site/data.json", "w"))
    for name in ("index.html", "sw.js"):
        if os.path.exists(name):
            with open(name) as a, open("site/" + name, "w") as b:
                b.write(a.read())
    print(data["asof"], "M5 candles:", len(candles), "from", candles[0]["t"],
          "wick setups:", len(wick), "counter:", len(counter),
          "aligned:", len(aligned), "labelled:", samples)
    print("Bot1 wick counter:", s1, "blocked:", diag1)
    print("Bot2 wick aligned:", s2, "blocked:", diag2)
    print("Bot3 accuracy:", accuracy)
    print("Bot4:", learn_note)
    print("Reports:", reports)
    print("Counter sweep best 3:", payoff_sweep(candles, counter)[:3])
    print("Wick sweep cost2 stress best 3:", payoff_sweep(candles, wick, cost=2.0)[:3])
    print("Bot5:", bot5_state)