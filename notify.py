import json, os, os.path, urllib.request
from datetime import datetime, timezone, timedelta

topic = os.environ.get("NTFY_TOPIC", "").strip()
if not topic:
    print("No NTFY_TOPIC secret, skipping alert")
    raise SystemExit

def send(title, msg, priority="high", tags="bell"):
    req = urllib.request.Request(
        f"https://ntfy.sh/{topic}",
        data=msg.encode(),
        headers={"Title": title, "Priority": priority, "Tags": tags},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        print(f"Alert sent, ntfy replied {r.status}")

if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
    send("ATLAS test", "Notifications are working. Breakout strategy live (paper).")
    raise SystemExit

path = "site/data.json" if os.path.exists("site/data.json") else "data.json"
with open(path) as f:
    d = json.load(f)

signals = d.get("signals") or []
if not signals:
    print("No fresh signals, no alert")
    raise SystemExit

try:
    signal_time = datetime.strptime(d["asof"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
except Exception:
    signal_time = None

now = datetime.now(timezone.utc)
if signal_time and now - signal_time > timedelta(minutes=90):
    print("Signal is old, no alert")
    raise SystemExit

for s in signals:
    msg = (
        f"ATLAS {s['side']} {s['symbol']}\n"
        f"Entry {s['entry']}\n"
        f"Stop {s['stop']}\n"
        f"Target {s['target']}\n"
        f"168h breakout, 4R target\n"
        f"Hour ending {d['asof']} UTC\n"
        f"Paper trade only"
    )
    send(
        f"ATLAS {s['side']} {s['symbol']}",
        msg,
        tags="chart_with_upwards_trend" if s["side"] == "BUY" else "chart_with_downwards_trend",
    )