<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ATLAS</title>
<meta name="theme-color" content="#0b1020">
<link rel="manifest" href="manifest.json">
<style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: radial-gradient(1200px 600px at 50% -10%, #1b2450 0%, #0b1020 55%);
    color: #eef1ff; min-height: 100vh; padding: 20px 16px 40px;
  }
  .wrap { max-width: 560px; margin: 0 auto; }
  h1 { text-align: center; letter-spacing: 6px; font-size: 28px; color: #f5c451; }
  .sub { text-align: center; color: #9aa6d8; font-size: 13px; margin: 6px 0 18px; }
  .card {
    background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.09);
    border-radius: 16px; padding: 16px; margin-bottom: 14px;
    backdrop-filter: blur(6px);
  }
  .price { text-align: center; }
  .price .pair { color: #9aa6d8; font-size: 13px; letter-spacing: 2px; }
  .price .value { font-size: 42px; font-weight: 700; margin: 4px 0; }
  .price .asof { color: #9aa6d8; font-size: 13px; }
  .stale { color: #f5c451; font-size: 13px; margin-top: 6px; }
  .signal { text-align: center; }
  .signal .big { font-size: 30px; font-weight: 800; letter-spacing: 3px; }
  .signal .note { color: #9aa6d8; font-size: 14px; margin-top: 6px; line-height: 1.5; }
  .buy { color: #3ddc84; } .sell { color: #ff6b6b; } .wait { color: #f5c451; }
  h2 { font-size: 15px; letter-spacing: 2px; color: #9aa6d8; margin: 20px 0 10px; }
  .bot-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
  .bot-name { font-weight: 700; font-size: 16px; }
  .badge {
    font-size: 11px; font-weight: 700; letter-spacing: 1px; padding: 4px 10px;
    border-radius: 999px; background: rgba(245,196,81,0.15); color: #f5c451;
    border: 1px solid rgba(245,196,81,0.4); white-space: nowrap;
  }
  .job { color: #9aa6d8; font-size: 13px; margin: 4px 0 12px; }
  .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; text-align: center; }
  .stat .num { font-size: 17px; font-weight: 700; }
  .stat .lab { font-size: 11px; color: #9aa6d8; margin-top: 2px; }
  .note { color: #c6cdf5; font-size: 13px; margin-top: 12px; line-height: 1.55; }
  .pos { color: #3ddc84; } .neg { color: #ff6b6b; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th { color: #9aa6d8; text-align: left; padding: 8px 6px; font-weight: 600; }
  td { padding: 8px 6px; border-top: 1px solid rgba(255,255,255,0.07); }
  .foot { text-align: center; color: #6b76a8; font-size: 12px; margin-top: 22px; line-height: 1.6; }
  #musicBtn {
    position: fixed; right: 16px; bottom: 16px; z-index: 50;
    background: rgba(245,196,81,0.16); color: #f5c451;
    border: 1px solid rgba(245,196,81,0.55); border-radius: 999px;
    padding: 12px 18px; font-size: 15px; font-weight: 700;
    backdrop-filter: blur(6px); cursor: pointer;
  }
  #musicBtn.playing { background: rgba(61,220,132,0.16); color: #3ddc84; border-color: rgba(61,220,132,0.55); }
</style>
</head>
<body>
<div class="wrap">
  <h1>ATLAS</h1>
  <div class="sub">EUR/USD · Wick Rejection Surf · Paper Only</div>

  <div class="card price">
    <div class="pair">EUR / USD</div>
    <div class="value" id="price">—</div>
    <div class="asof" id="asof">Loading…</div>
    <div class="stale" id="stale"></div>
  </div>

  <div class="card signal">
    <div class="big wait" id="signalBig">WAIT</div>
    <div class="note" id="signalNote">Loading signal…</div>
  </div>

  <h2>THE FIVE BOTS</h2>
  <div id="bots"></div>

  <h2>RECENT BOT 1 RUNS</h2>
  <div class="card">
    <table>
      <thead><tr><th>Time (UTC)</th><th>Side</th><th>Entry</th><th>Score</th><th>Result</th><th>Net</th></tr></thead>
      <tbody id="trades"></tbody>
    </table>
  </div>

  <div class="foot">Paper trading only. No broker connected.<br>Bot 5 stays locked until forward evidence passes.</div>
</div>

<button id="musicBtn">♪ Music</button>

<script>
function fmt(v) {
  if (v === null || v === undefined) return "—";
  return v;
}
function cls(v) {
  if (typeof v !== "number") return "";
  return v > 0 ? "pos" : v < 0 ? "neg" : "";
}
async function load() {
  try {
    const r = await fetch("data.json?t=" + Date.now());
    const d = await r.json();
    document.getElementById("price").textContent = Number(d.price).toFixed(5);
    document.getElementById("asof").textContent = "Updated " + d.asof + " UTC";
    document.getElementById("stale").textContent = d.stale ? "⚠ Stale data. Market may be closed or feed delayed." : "";
    const big = document.getElementById("signalBig");
    const note = document.getElementById("signalNote");
    if (d.signal) {
      big.textContent = d.signal.side;
      big.className = "big " + (d.signal.side === "BUY" ? "buy" : "sell");
      note.textContent = "Fresh wick rejection setup, H1 aligned. Bot 3 score " + d.signal.score + ". Paper only.";
    } else {
      big.textContent = "WAIT";
      big.className = "big wait";
      note.textContent = "No fresh wick rejection setup right now. ATLAS is watching EUR/USD pullbacks for seller or buyer rejection.";
    }
    document.getElementById("bots").innerHTML = d.bots.map(b => `
      <div class="card">
        <div class="bot-head"><div class="bot-name">${b.name}</div><div class="badge">${b.state}</div></div>
        <div class="job">${b.job}</div>
        <div class="stats">
          <div class="stat"><div class="num">${fmt(b.runs)}</div><div class="lab">Runs</div></div>
          <div class="stat"><div class="num">${b.win_rate === null || b.win_rate === undefined ? "—" : b.win_rate + "%"}</div><div class="lab">Win rate</div></div>
          <div class="stat"><div class="num ${cls(b.net_pips)}">${fmt(b.net_pips)}</div><div class="lab">Net pips</div></div>
          <div class="stat"><div class="num ${cls(b.expectancy)}">${fmt(b.expectancy)}</div><div class="lab">Expectancy</div></div>
        </div>
        <div class="note">${b.note}</div>
      </div>`).join("");
    document.getElementById("trades").innerHTML = (d.trades || []).map(t => `
      <tr>
        <td>${t.time}</td>
        <td class="${t.side === "BUY" ? "buy" : "sell"}">${t.side}</td>
        <td>${Number(t.entry).toFixed(5)}</td>
        <td>${t.score}</td>
        <td class="${t.result === "WIN" ? "pos" : t.result === "LOSS" ? "neg" : ""}">${t.result}</td>
        <td class="${cls(t.net_pips)}">${t.net_pips === null ? "—" : t.net_pips}</td>
      </tr>`).join("") || `<tr><td colspan="6">No runs yet.</td></tr>`;
  } catch (e) {
    document.getElementById("asof").textContent = "Could not load data.json";
  }
}
load();
setInterval(load, 60000);

/* Generated calming music + rain. No file needed. */
let audio = null, musicOn = false, noteTimer = null, dropTimer = null;
const btn = document.getElementById("musicBtn");

function makeRain(master) {
  const len = audio.sampleRate * 3;
  const buffer = audio.createBuffer(1, len, audio.sampleRate);
  const data = buffer.getChannelData(0);
  let last = 0;
  for (let i = 0; i < len; i++) {
    const white = Math.random() * 2 - 1;
    last = (last + 0.02 * white) / 1.02;      // soften into brown-ish noise
    data[i] = last * 3.2;
  }
  const src = audio.createBufferSource();
  src.buffer = buffer; src.loop = true;

  const low = audio.createBiquadFilter();
  low.type = "lowpass"; low.frequency.value = 1400;

  const high = audio.createBiquadFilter();
  high.type = "highpass"; high.frequency.value = 350;

  const rainGain = audio.createGain();
  rainGain.gain.value = 0.55;

  // Slow swell, like rain easing and returning
  const lfo = audio.createOscillator();
  lfo.frequency.value = 0.07;
  const lfoGain = audio.createGain();
  lfoGain.gain.value = 0.14;
  lfo.connect(lfoGain); lfoGain.connect(rainGain.gain);

  src.connect(low); low.connect(high); high.connect(rainGain); rainGain.connect(master);
  src.start(); lfo.start();
}

function droplet(master) {
  if (!musicOn) return;
  const f = 900 + Math.random() * 1400;
  const o = audio.createOscillator();
  o.type = "sine";
  o.frequency.setValueAtTime(f, audio.currentTime);
  o.frequency.exponentialRampToValueAtTime(f * 0.55, audio.currentTime + 0.09);
  const g = audio.createGain();
  g.gain.setValueAtTime(0.0, audio.currentTime);
  g.gain.linearRampToValueAtTime(0.035 + Math.random() * 0.04, audio.currentTime + 0.01);
  g.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + 0.22);
  o.connect(g); g.connect(master);
  o.start(); o.stop(audio.currentTime + 0.25);
  dropTimer = setTimeout(() => droplet(master), 120 + Math.random() * 700);
}

function startMusic() {
  audio = new (window.AudioContext || window.webkitAudioContext)();
  const master = audio.createGain();
  master.gain.value = 0.0;
  master.connect(audio.destination);
  master.gain.linearRampToValueAtTime(0.42, audio.currentTime + 2.5); // louder

  const filter = audio.createBiquadFilter();
  filter.type = "lowpass"; filter.frequency.value = 750; // warmer, calmer
  filter.connect(master);

  // Slow breathing pad, Cmaj9: C3 G3 B3 D4
  [130.81, 196.0, 246.94, 293.66].forEach((f, i) => {
    const o = audio.createOscillator();
    o.type = "sine"; o.frequency.value = f;
    const g = audio.createGain();
    g.gain.value = i < 2 ? 0.16 : 0.055;
    const lfo = audio.createOscillator();
    lfo.frequency.value = 0.04 + i * 0.02;
    const lfoGain = audio.createGain();
    lfoGain.gain.value = 0.035;
    lfo.connect(lfoGain); lfoGain.connect(g.gain);
    o.connect(g); g.connect(filter);
    o.start(); lfo.start();
  });

  makeRain(master);
  droplet(master);

  // Very slow, sparse piano-like notes
  const notes = [392, 440, 493.88, 587.33, 659.25];
  function pluck() {
    if (!musicOn) return;
    const f = notes[Math.floor(Math.random() * notes.length)];
    const o = audio.createOscillator();
    o.type = "sine"; o.frequency.value = f;
    const g = audio.createGain();
    g.gain.setValueAtTime(0.0, audio.currentTime);
    g.gain.linearRampToValueAtTime(0.07, audio.currentTime + 0.08);
    g.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + 4.5);
    o.connect(g); g.connect(master);
    o.start(); o.stop(audio.currentTime + 4.8);
    noteTimer = setTimeout(pluck, 3500 + Math.random() * 4500);
  }
  pluck();
  audio._master = master;
}
function stopMusic() {
  if (!audio) return;
  clearTimeout(noteTimer);
  clearTimeout(dropTimer);
  audio._master.gain.linearRampToValueAtTime(0.0, audio.currentTime + 1.0);
  const a = audio;
  setTimeout(() => a.close(), 1100);
  audio = null;
}
btn.addEventListener("click", () => {
  musicOn = !musicOn;
  if (musicOn) {
    startMusic();
    btn.textContent = "🌧 Playing";
    btn.classList.add("playing");
  } else {
    stopMusic();
    btn.textContent = "♪ Music";
    btn.classList.remove("playing");
  }
});
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}
</script>
</body>
</html>