"""ATLAS v2: EUR/USD only, M5 HH/HL surfing, five bots, paper only."""
import json, os, datetime as dt, urllib.request
from collections import defaultdict

UTC = dt.timezone.utc
SYMBOL = "EUR/USD"
PIP = 0.0001
COST_PIPS = 2.0
TARGET_GROSS = 6.0      # +6 gross, +4 net after cost
STOP_NET = 6.0
MIN_ROOM_PIPS = 8.0
SESSION_START, SESSION_END = 7, 17   # UTC hours, London + overlap

def fetch():
    url = ("https://api.twelvedata.com/time_series?symbol=" + SYMBOL +
           "&interval=5min&outputsize=5000&timezone=UTC&apikey=" + os.environ["TWELVE_KEY"])
    with urllib.request.urlopen(url, timeout=60) as r:
        j = json.load(r)
    if "values" not in j:
        raise SystemExit("Data service said: " + str(j.get("message", j))[:300])
    rows = []
    now = dt.datetime.now(UTC)
    for x in j["values"]:
        t = dt.datetime.strptime(x["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        if t + dt.timedelta(minutes=5) <= now and t.weekday() < 5:
            rows.append(dict(t=t, o=float(x["open"]), h=float(x["high"]),
                             l=float(x["low"]), c=float(x["close"])))
    return sorted(rows, key=lambda x: x["t"])

def swings(c):
    """5-candle fractals. A swing at i is only known at i+2, no lookahead."""
    out = []
    for i in range(2, len(c) - 2):
        if c[i]["h"] > max(c[i-2]["h"], c[i-1]["h"], c[i+1]["h"], c[i+2]["h"]):
            out.append(dict(i=i, known=i+2, kind="H", price=c[i]["h"]))
        if c[i]["l"] < min(c[i-2]["l"], c[i-1]["l"], c[i+1]["l"], c[i+2]["l"]):
            out.append(dict(i=i, known=i+2, kind="L", price=c[i]["l"]))
    return sorted(out, key=lambda x: x["known"])

def atr_pips(c, i, n=14):
    if i < n:
        return 0.0
    vals = []
    for k in range(i-n+1, i+1):
        vals.append(max(c[k]["h"]-c[k]["l"],
                        abs(c[k]["h"]-c[k-1]["c"]),
                        abs(c[k]["l"]-c[k-1]["c"])))
    return (sum(vals) / len(vals)) / PIP

def predict(room, pullback_pct, atr, hour):
    """Bot 3 v0: transparent rule score, replaced later by trained model."""
    score = 50
    score += 10 if room >= 12 else 5 if room >= 8 else -15
    score += 10 if 25 <= pullback_pct <= 60 else -10 if pullback_pct > 75 else 0
    score += 8 if 3 <= atr <= 7 else -12 if atr < 2.5 else -5
    score += 5 if hour in (8, 9, 13, 14) else 0
    return max(5, min(92, score))

def setups(c):
    """Find pullback-break surf setups in confirmed HH/HL or LL/LH structure."""
    sw = swings(c)
    found = []
    for idx in range(5, len(sw)):
        a, b, minor, pull = sw[idx-3], sw[idx-2], sw[idx-1], sw[idx]
        if a["kind"] == "H" and b["kind"] == "L" and minor["kind"] == "H" and pull["kind"] == "L":
            earlier = [x for x in sw[:idx-3]]
            highs = [x for x in earlier if x["kind"] == "H"]
            lows = [x for x in earlier if x["kind"] == "L"]
            if not highs or not lows:
                continue
            if not (a["price"] > highs[-1]["price"] and b["price"] > lows[-1]["price"]):
                continue
            if pull["price"] <= b["price"]:
                continue
            trigger_i = pull["known"]
            for j in range(trigger_i, min(trigger_i+12, len(c)-1)):
                if c[j]["c"] > minor["price"]:
                    entry = c[j+1]["o"]
                    room = (a["price"] - entry) / PIP
                    leg = max((a["price"] - b["price"]) / PIP, 1)
                    pull_pct = (a["price"] - pull["price"]) / PIP / leg * 100
                    found.append(dict(side=1, trigger=j, entry_i=j+1, entry=entry,
                                      room=room, pullback_pct=pull_pct,
                                      score=predict(room, pull_pct, atr_pips(c, j), c[j]["t"].hour)))
                    break
        if a["kind"] == "L" and b["kind"] == "H" and minor["kind"] == "L" and pull["kind"] == "H":
            earlier = [x for x in sw[:idx-3]]
            highs = [x for x in earlier if x["kind"] == "H"]
            lows = [x for x in earlier if x["kind"] == "L"]
            if not highs or not lows:
                continue
            if not (a["price"] < lows[-1]["price"] and b["price"] < highs[-1]["price"]):
                continue
            if pull["price"] >= b["price"]:
                continue
            trigger_i = pull["known"]
            for j in range(trigger_i, min(trigger_i+12, len(c)-1)):
                if c[j]["c"] < minor["price"]:
                    entry = c[j+1]["o"]
                    room = (entry - a["price"]) / PIP
                    leg = max((b["price"] - a["price"]) / PIP, 1)
                    pull_pct = (pull["price"] - a["price"]) / PIP / leg * 100
                    found.append(dict(side=-1, trigger=j, entry_i=j+1, entry=entry,
                                      room=room, pullback_pct=pull_pct,
                                      score=predict(room, pull_pct, atr_pips(c, j), c[j]["t"].hour)))
                    break
    seen, clean = set(), []
    for s in sorted(found, key=lambda x: x["entry_i"]):
        if s["entry_i"] not in seen and s["room"] >= MIN_ROOM_PIPS:
            seen.add(s["entry_i"]); clean.append(s)
    return clean

def run_bot(c, all_setups, conservative=False):
    trades, busy_until = [], -1
    daily = defaultdict(lambda: dict(losses=0, pips=0.0))
    for s in all_setups:
        entry_i, entry = s["entry_i"], s["entry"]
        if conservative:
            ok = False
            for j in range(entry_i, min(entry_i+6, len(c)-1)):
                if s["side"] == 1 and c[j]["l"] <= entry + PIP and c[j]["c"] > entry:
                    entry_i, entry, ok = j+1, c[j+1]["o"], True; break
                if s["side"] == -1 and c[j]["h"] >= entry - PIP and c[j]["c"] < entry:
                    entry_i, entry, ok = j+1, c[j+1]["o"], True; break
            if not ok:
                continue
        if entry_i <= busy_until or entry_i >= len(c):
            continue
        t = c[entry_i]["t"]
        if not (SESSION_START <= t.hour < SESSION_END):
            continue
        day = daily[t.date()]
        if day["losses"] >= 3 or day["pips"] >= 12:
            continue
        target = entry + s["side"] * TARGET_GROSS * PIP
        stop = entry - s["side"] * (STOP_NET - COST_PIPS) * PIP
        result, net, exit_i = "OPEN", None, len(c)-1
        for j in range(entry_i, len(c)):
            hit_t = c[j]["h"] >= target if s["side"] == 1 else c[j]["l"] <= target
            hit_s = c[j]["l"] <= stop if s["side"] == 1 else c[j]["h"] >= stop
            if hit_t and hit_s:
                result, net, exit_i = "LOSS", -STOP_NET, j; break
            if hit_t:
                result, net, exit_i = "WIN", TARGET_GROSS-COST_PIPS, j; break
            if hit_s:
                result, net, exit_i = "LOSS", -STOP_NET, j; break
        busy_until = exit_i
        if net is not None:
            day["pips"] += net
            if net < 0: day["losses"] += 1
        trades.append(dict(time=t.strftime("%Y-%m-%d %H:%M"),
                           side="BUY" if s["side"] == 1 else "SELL",
                           entry=round(entry, 5), score=s["score"],
                           result=result, net_pips=net))
    return trades

def scoreboard(trades):
    closed = [t for t in trades if t["net_pips"] is not None]
    wins = sum(1 for t in closed if t["net_pips"] > 0)
    net = round(sum(t["net_pips"] for t in closed), 1)
    return dict(runs=len(closed), wins=wins,
                win_rate=round(100*wins/len(closed), 1) if closed else None,
                net_pips=net,
                expectancy=round(net/len(closed), 2) if closed else None)

def learning_note(trades):
    closed = [t for t in trades if t["net_pips"] is not None]
    if len(closed) < 30:
        return "Collecting samples. No lesson trusted under 30 closed runs."
    hi = [t for t in closed if t["score"] >= 65]
    lo = [t for t in closed if t["score"] < 65]
    def wr(x): return round(100*sum(1 for t in x if t["net_pips"] > 0)/len(x), 1) if x else None
    return f"Score 65%+ winrate {wr(hi)}% ({len(hi)} runs) vs below 65% winrate {wr(lo)}% ({len(lo)} runs). Proposal needs your approval."

if __name__ == "__main__":
    candles = fetch()
    all_setups = setups(candles)
    bot1 = run_bot(candles, all_setups, conservative=False)
    bot2 = run_bot(candles, all_setups, conservative=True)
    s1, s2 = scoreboard(bot1), scoreboard(bot2)
    last = candles[-1]
    fresh = None
    if all_setups and all_setups[-1]["entry_i"] >= len(candles)-3:
        x = all_setups[-1]
        fresh = dict(side="BUY" if x["side"] == 1 else "SELL", score=x["score"])
    passed = s1["runs"] >= 100 and (s1["win_rate"] or 0) >= 65 and (s1["expectancy"] or 0) > 0.5
    bots = [
        dict(name="Bot 1 · Trader", job="EUR/USD Surf, immediate pullback break", state="PAPER",
             note="Main bot. Judged first.", **s1),
        dict(name="Bot 2 · Challenger", job="EUR/USD Surf, conservative retest entry", state="SHADOW",
             note="Must beat Bot 1 or be deleted.", **s2),
        dict(name="Bot 3 · Prediction", job="Pattern recognizer, scores every setup", state="SCORING",
             runs=len(all_setups), win_rate=None, net_pips="–", expectancy="–",
             note="v0 rule score. Trained model comes after labelled samples collect."),
        dict(name="Bot 4 · Learning", job="Trainer and post-run analysis", state="REPORTING",
             runs=s1["runs"], win_rate=None, net_pips="–", expectancy="–",
             note=learning_note(bot1)),
        dict(name="Bot 5 · Auto-Trading", job="Executor only, no strategy of its own",
             state="UNLOCKED" if passed else "LOCKED",
             runs=0, win_rate=None, net_pips=0, expectancy="–",
             note="Demo first after Bot 1 passes. No pass, no auto-trading."),
    ]
    data = dict(price=last["c"], asof=(last["t"]+dt.timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M"),
                stale=dt.datetime.now(UTC) - last["t"] > dt.timedelta(minutes=20),
                signal=fresh, bots=bots, trades=bot1[-20:][::-1])
    os.makedirs("site", exist_ok=True)
    json.dump(data, open("site/data.json", "w"))
    for name in ("index.html", "sw.js"):
        if os.path.exists(name):
            with open(name) as a, open("site/"+name, "w") as b:
                b.write(a.read())
    print(data["asof"], "setups:", len(all_setups))
    print("Bot1:", s1)
    print("Bot2:", s2)