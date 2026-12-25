import json, os, urllib.request
from datetime import datetime, timezone, timedelta

topic = os.environ.get("NTFY_TOPIC", "").strip()
if not topic:
    print("No NTFY_TOPIC secret, skipping alert")
    raise SystemExit

with open("data.json") as f:
    d = json.load(f)

if d.get("signal") not in ("BUY", "SELL"):
    print("Signal is WAIT, no alert")
    raise SystemExit

# Only alert for a fresh signal, so rerunning the workflow
# hours later doesn't buzz you again for an old trade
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

req = urllib.request.Request(
    f"https://ntfy.sh/{topic}",
    data=msg.encode(),
    headers={
        "Title": f"ATLAS {d['signal']} EUR/USD",
        "Priority": "high",
        "Tags": "chart_with_upwards_trend" if d["signal"] == "BUY" else "chart_with_downwards_trend",
    },
)
urllib.request.urlopen(req, timeout=15)
print("Alert sent")
