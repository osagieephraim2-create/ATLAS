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

# Manual run from Actions tab = test buzz, bypass signal checks
if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
    send("ATLAS test", "Notifications are working")
    raise SystemExit

path = "site/data.json" if os.path.exists("site/data.json") else "data.json"
with open(path) as f:
    d = json.load(f)

if d.get("signal") not in ("BUY", "SELL"):
    print("Signal is WAIT, no alert")
    raise SystemExit

try:
    signal_time = datetime.strptime(d["asof"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
except Exception:
    signal_time = None

now = datetime.now(timezone.utc)
if signal_time and now - signal_time > timedelta(minutes=90):
    print("Signal is old, no alert")
    raise SystemExit

msg = (
    f"ATLAS {d['signal']} EUR/USD\n"
    f"Entry {d['entry']:.5f}\n"
    f"Stop {d['stop']:.5f}\n"
    f"Target {d['target']:.5f}\n"
    f"Hour ending {d['asof']} UTC\n"
    f"Paper trade only, unconfirmed pattern"
)

send(
    f"ATLAS {d['signal']} EUR/USD",
    msg,
    tags="chart_with_upwards_trend" if d["signal"] == "BUY" else "chart_with_downwards_trend",
)