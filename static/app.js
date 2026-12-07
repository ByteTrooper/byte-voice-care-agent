const $ = (id) => document.getElementById(id);
const log = $("log"), robot = $("robot"), mic = $("mic");
let sessionId = null;

function add(cls, text, meta) {
  const d = document.createElement("div");
  d.className = "msg " + cls;
  d.textContent = text;
  if (meta) { const s = document.createElement("small"); s.textContent = meta; d.appendChild(s); }
  log.appendChild(d);
  log.scrollTop = log.scrollHeight;
  return d;
}
function mode(m) { robot.className = "robot " + (m || ""); }

add("bot", "Hi, I'm Byte, the front desk at Greenleaf Family Clinic (demo). I can book, check or cancel appointments. How can I help?");

function speak(text) {
  if (!$("speak").checked || !("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = $("lang").value;
  u.onstart = () => mode("talking");
  u.onend = () => mode("");
  speechSynthesis.speak(u);
}

async function send(text) {
  text = text.trim();
  if (!text) return;
  add("me", text);
  $("text").value = "";
  mode("thinking");
  try {
    const r = await fetch("/api/chat", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, text }),
    });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || r.status);
    sessionId = j.session_id;
    $("alert").hidden = !j.urgent;
    const meta = (j.tools.length ? "tools: " + j.tools.join(", ") + " · " : "") + (j.latency_ms / 1000).toFixed(1) + "s";
    add("bot", j.reply, meta);
    $("stat").textContent = "last reply: " + (j.latency_ms / 1000).toFixed(1) + "s";
    mode("");
    speak(j.reply);
  } catch (e) {
    mode("");
    add("bot", "Sorry, I hit a problem: " + e.message);
  }
}

$("form").addEventListener("submit", (e) => { e.preventDefault(); send($("text").value); });

const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null, listening = false;
if (!SR) { mic.disabled = true; mic.title = "Speech recognition not supported in this browser"; }
else {
  mic.addEventListener("click", () => {
    if (listening) { rec.stop(); return; }
    speechSynthesis.cancel();
    rec = new SR();
    rec.lang = $("lang").value;
    rec.interimResults = true;
    rec.onstart = () => { listening = true; mic.classList.add("on"); mode("listening"); };
    rec.onresult = (ev) => {
      let t = ""; for (const r of ev.results) t += r[0].transcript;
      $("text").value = t;
      if (ev.results[ev.results.length - 1].isFinal) send(t);
    };
    rec.onend = () => { listening = false; mic.classList.remove("on"); if (robot.classList.contains("listening")) mode(""); };
    rec.onerror = () => { listening = false; mic.classList.remove("on"); mode(""); };
    rec.start();
  });
}
