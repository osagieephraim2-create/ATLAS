"""ATLAS v2: EUR/USD only, HH/HL surfing, five bots, paper only."""
import json, os, math, datetime as dt, urllib.request
from collections import defaultdict

UTC = dt.timezone.utc
SYMBOL = "EUR/USD"
PIP = 0.0001
COST_PIPS = 2.0
TARGET_GROSS = 6.0
STOP_NET = 6.0
MAX_HOLD = 12
MIN_LEG_PIPS = 12.0
BOT1_MIN_SCORE = 40
TIME_OFFSET_HOURS = 2

def fetch(interval="5min"):
    url = ("https://api.twelvedata.com/time_series?symbol=" + SYMBOL +
           "&interval=" + interval + "&outputsize=5000&timezone=UTC&apikey=" +
           os.environ["TWELVE_KEY"])
    with urllib.request.urlopen(url, timeout=60) as r:
        j = json.load(r)
    if "values" not in j:
        raise SystemExit("Data service said: " + str(j.get("message", j))[:300])
    mins = 15 if interval == "15min" else 5
    rows, now = [], dt.datetime.now(UTC)
    for x in j["values"]:
        t = dt.datetime.strptime(x["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        t = t - dt.timedelta(hours=TIME_OFFSET_HOURS)
        if t + dt.timedelta(minutes=mins) <= now and t.weekday() < 5:
            rows.append(dict(t=t, o=float(x["open"]), h=float(x["high"]),
                             l=float(x["low"]), c=float(x["close"])))
    return sorted(rows, key=lambda x: x["t"])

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

def find_setups(c, min_leg=MIN_LEG_PIPS):
    sw, found = swings(c), []
    diag = dict(swings=len(sw), patterns=0, small_leg_rejected=0, triggers=0)
    for idx in range(3, len(sw)):
        s = sw[idx-3:idx+1]
        kinds = "".join(x["kind"] for x in s)
        side = 0
        major = base = pull = None
        if kinds == "HLHL":
            prev_h, prev_l, hh, hl = s
            if hh["price"] > prev_h["price"] and hl["price"] > prev_l["price"]:
                side, major, base, pull = 1, hh, prev_l, hl
        elif kinds == "LHLH":
            prev_l, prev_h, ll, lh = s
            if ll["price"] < prev_l["price"] and lh["price"] < prev_h["price"]:
                side, major, base, pull = -1, ll, prev_h, lh
        if side == 0:
            continue
        leg = abs(major["price"] - base["price"]) / PIP
        if leg < min_leg:
            diag["small_leg_rejected"] += 1
            continue
        diag["patterns"] += 1
        for j in range(pull["known"], min(pull["known"]+8, len(c)-1)):
            if side == 1:
                bounce = c[j]["c"] > c[j-1]["h"] and c[j]["c"] > c[j]["o"]
                invalid = c[j]["l"] < pull["price"] - 2*PIP
            else:
                bounce = c[j]["c"] < c[j-1]["l"] and c[j]["c"] < c[j]["o"]
                invalid = c[j]["h"] > pull["price"] + 2*PIP
            if invalid:
                break
            if not bounce:
                continue
            diag["triggers"] += 1
            entry = c[j+1]["o"]
            room = (major["price"] - entry) / PIP if side == 1 else (entry - major["price"]) / PIP
            pull_pct = abs(major["price"] - pull["price"]) / PIP / max(leg, 1) * 100
            rej, opp, avg_wick, close_pos = wick_features(c, pull["i"], j, side)
            found.append(dict(side=side, entry_i=j+1, entry=entry, room=round(room, 1),
                              pullback_pct=round(pull_pct, 1), atr=round(atr_pips(c, j), 2),
                              hour=c[j]["t"].hour, leg_pips=round(leg, 1),
                              rejection_wick=rej, opposing_wick=opp,
                              avg_wick=avg_wick, close_pos=close_pos, score=50))
            break
    seen, clean = set(), []
    for s in sorted(found, key=lambda x: x["entry_i"]):
        if s["entry_i"] not in seen:
            seen.add(s["entry_i"]); clean.append(s)
    return clean, diag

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

def flipped(setups):
    return [dict(s, side=-s["side"]) for s in setups]

def payoff_sweep(c, setups, cost=COST_PIPS):
    rows = []
    for target in (4, 6, 8, 10, 12, 15, 20):
        for stop in (4, 6, 8, 10, 12):
            for hold in (12, 24, 48):
                nets = [trade_net(c, s, target, stop, hold, cost) for s in setups]
                nets = [n for n in nets if n is not None]
                if not nets:
                    continue
                wins = sum(1 for n in nets if n > 0)
                rows.append(dict(target=target, stop=stop, hold=hold, runs=len(nets),
                                 win_rate=round(100*wins/len(nets), 1),
                                 net=round(sum(nets), 1),
                                 expectancy=round(sum(nets)/len(nets), 2)))
    return sorted(rows, key=lambda x: x["expectancy"], reverse=True)

def cost_sensitivity(c, setups):
    out = []
    for cost in (0.5, 1.0, 1.5, 2.0):
        best = payoff_sweep(c, setups, cost=cost)[0]
        out.append(dict(cost=cost, **best))
    return out

def subgroup_report(c, setups):
    groups = [
        ("all", setups),
        ("session_7_17", [s for s in setups if 7 <= s["hour"] < 17]),
        ("night", [s for s in setups if not (7 <= s["hour"] < 17)]),
        ("opposing_wick_lt1", [s for s in setups if s["opposing_wick"] < 1]),
        ("rejection_wick_ge2", [s for s in setups if s["rejection_wick"] >= 2]),
        ("leg_ge20", [s for s in setups if s["leg_pips"] >= 20]),
        ("score_ge45", [s for s in setups if s["score"] >= 45]),
    ]
    out = []
    for name, group in groups:
        for label, pool in (("ride", group), ("fade", flipped(group))):
            nets = [trade_net(c, s, 10, 6, 24) for s in pool]
            nets = [n for n in nets if n is not None]
            if len(nets) >= 8:
                wins = sum(1 for n in nets if n > 0)
                out.append(dict(group=name, mode=label, runs=len(nets),
                                win_rate=round(100*wins/len(nets), 1),
                                expectancy=round(sum(nets)/len(nets), 2),
                                net=round(sum(nets), 1)))
    return sorted(out, key=lambda x: x["expectancy"], reverse=True)

def features(s):
    return [1.0, min(max(s["room"], 0), 20)/20, s["pullback_pct"]/100,
            min(s["atr"], 10)/10, 1.0 if 7 <= s["hour"] < 17 else 0.0,
            min(s["leg_pips"], 40)/40, min(s["rejection_wick"], 6)/6,
            min(s["opposing_wick"], 6)/6, min(s["avg_wick"], 8)/8,
            s["close_pos"]]

def sigmoid(z):
    return 1 / (1 + math.exp(-z))

def bot4_train(c, setups):
    labelled = [(s, outcome(c, s)) for s in setups]
    labelled = [(s, y) for s, y in labelled if y is not None]
    if len(labelled) < 40:
        return [0.0]*10, None, len(labelled), "Collecting labelled patterns. Training starts at 40 samples."
    split = int(len(labelled) * 0.7)
    train, test = labelled[:split], labelled[split:]
    w = [0.0]*10
    for _ in range(300):
        for s, y in train:
            x = features(s)
            p = sigmoid(sum(wi*xi for wi, xi in zip(w, x)))
            for k in range(10):
                w[k] += 0.05 * (y - p) * x[k]
    correct = sum(1 for s, y in test
                  if (sigmoid(sum(wi*xi for wi, xi in zip(w, features(s)))) >= 0.5) == (y == 1))
    acc = round(100 * correct / len(test), 1) if test else None
    base = round(100 * sum(1 for s, y in test if y == 0) / len(test), 1) if test else None
    note = (f"Trained on {len(train)} patterns, tested on {len(test)} unseen. "
            f"Accuracy {acc}% vs always-predict-loss {base}%. "
            f"Weights {[round(x,2) for x in w]}. Rule changes need your approval.")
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

def run_trader(c, setups, min_score=0):
    trades, busy_until = [], -1
    daily = defaultdict(lambda: dict(losses=0, pips=0.0))
    diag = dict(busy_blocked=0, daily_blocked=0, score_blocked=0)
    for s in setups:
        if s["score"] < min_score:
            diag["score_blocked"] += 1
            continue
        entry_i, entry = s["entry_i"], s["entry"]
        if entry_i <= busy_until or entry_i >= len(c):
            if entry_i <= busy_until:
                diag["busy_blocked"] += 1
            continue
        t = c[entry_i]["t"]
        day = daily[t.date()]
        if day["losses"] >= 3 or day["pips"] >= 12:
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

def bot1_trader(c, setups):
    return run_trader(c, setups, min_score=BOT1_MIN_SCORE)

def bot2_challenger(c, setups):
    return run_trader(c, flipped(setups), min_score=0)

def scoreboard(trades):
    closed = [t for t in trades if t["net_pips"] is not None]
    wins = sum(1 for t in closed if t["net_pips"] > 0)
    net = round(sum(t["net_pips"] for t in closed), 1)
    return dict(runs=len(closed), wins=wins,
                win_rate=round(100*wins/len(closed), 1) if closed else None,
                net_pips=net,
                expectancy=round(net/len(closed), 2) if closed else None)

def bot5_executor(bot1_score, fresh_signal):
    passed = (bot1_score["runs"] >= 100 and (bot1_score["win_rate"] or 0) >= 65
              and (bot1_score["expectancy"] or 0) > 0.5)
    if not passed:
        return "LOCKED", "No pass, no auto-trading. Needs 100 runs, 65%+ winrate, expectancy above +0.5."
    if not fresh_signal:
        return "READY", "Bot 1 passed. Waiting for a fresh signal. Demo account first."
    return "TICKET READY", f"Demo order ticket: {fresh_signal['side']} EUR/USD. Broker not connected yet."

if __name__ == "__main__":
    candles = fetch("5min")
    setups, diag = find_setups(candles)
    weights, accuracy, samples, learn_note = bot4_train(candles, setups)
    setups = bot3_predict(setups, weights)
    bot1, diag1 = bot1_trader(candles, setups)
    bot2, diag2 = bot2_challenger(candles, setups)
    s1, s2 = scoreboard(bot1), scoreboard(bot2)
    sweep = payoff_sweep(candles, setups)
    fade_sweep = payoff_sweep(candles, flipped(setups))
    subgroups = subgroup_report(candles, setups)
    costs = cost_sensitivity(candles, setups)
    candles15 = fetch("15min")
    setups15, diag15 = find_setups(candles15, min_leg=20.0)
    sweep15 = payoff_sweep(candles15, setups15)
    fade15 = payoff_sweep(candles15, flipped(setups15))
    costs15 = cost_sensitivity(candles15, setups15)
    last = candles[-1]
    fresh = None
    if setups and setups[-1]["entry_i"] >= len(candles) - 3 and setups[-1]["score"] >= BOT1_MIN_SCORE:
        x = setups[-1]
        fresh = dict(side="BUY" if x["side"] == 1 else "SELL", score=x["score"])
    bot5_state, bot5_note = bot5_executor(s1, fresh)
    bots = [
        dict(name="Bot 1 · Trader", job="EUR/USD M5 surf ride, leg 12+, score 40+",
             state="PAPER", note="Main bot. Judged first.", **s1),
        dict(name="Bot 2 · Challenger", job="FADE the M5 surf, opposite direction",
             state="SHADOW", note="Tests if edge is opposite.", **s2),
        dict(name="Bot 3 · Prediction", job="Pattern recognizer with wick stability features",
             state="TRAINED" if accuracy is not None else "LEARNING",
             runs=samples, win_rate=accuracy, net_pips="–", expectancy="–",
             note="Win rate shown is prediction accuracy on unseen patterns."),
        dict(name="Bot 4 · Learning", job="Trainer, payoff, cost and M15 comparison",
             state="TRAINING", runs=samples, win_rate=None, net_pips="–", expectancy="–",
             note=learn_note),
        dict(name="Bot 5 · Auto-Trading", job="Executor only, no strategy of its own",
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
    print(data["asof"], "M5 candles:", len(candles), "diag:", diag,
          "setups:", len(setups), "labelled:", samples)
    print("Bot1 ride:", s1, "blocked:", diag1)
    print("Bot2 fade:", s2, "blocked:", diag2)
    print("Bot3 accuracy:", accuracy)
    print("M5 ride sweep best 3:", sweep[:3])
    print("M5 fade sweep best 3:", fade_sweep[:3])
    print("M5 cost sensitivity:", costs)
    print("Subgroups best 5:", subgroups[:5])
    print("M15 candles:", len(candles15), "diag:", diag15, "setups:", len(setups15))
    print("M15 ride sweep best 5:", sweep15[:5])
    print("M15 fade sweep best 3:", fade15[:3])
    print("M15 cost sensitivity:", costs15)
    print("Bot5:", bot5_state)