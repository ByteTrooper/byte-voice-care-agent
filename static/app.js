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

const TOOL_LABEL = {
  check_availability: "checking the schedule…", book_appointment: "booking your slot…",
  cancel_appointment: "cancelling…", escalate_to_human: "getting a person…",
};

// Pre-written filler lines, shown (and spoken) right away while the real reply is generated.
const FILLERS = {
  "en-IN": ["One moment, let me check that.", "Sure, give me a second.", "Okay, looking into it.", "Let me pull that up for you."],
  "hi-IN": ["एक second, मैं देखती हूँ।", "ठीक है, एक पल रुकिए।", "जी, मैं check करती हूँ।"],
  "te-IN": ["ఒక్క నిమిషం, చూస్తాను.", "సరే, ఒక్క క్షణం.", "అవును, చెక్ చేస్తాను."],
  "kn-IN": ["ಒಂದು ನಿಮಿಷ, ನೋಡುತ್ತೇನೆ.", "ಸರಿ, ಒಂದು ಕ್ಷಣ.", "ಹೌದು, ಚೆಕ್ ಮಾಡುತ್ತೇನೆ."],
  "ta-IN": ["ஒரு நிமிடம், பார்க்கிறேன்.", "சரி, ஒரு நொடி.", "சரிங்க, செக் பண்றேன்."],
};
let lastFiller = "";
function pickFiller() {
  const list = FILLERS[$("lang").value] || FILLERS["en-IN"];
  const opts = list.filter((f) => f !== lastFiller);
  return (lastFiller = opts[Math.floor(Math.random() * opts.length)]);
}
function sayFiller(bubble) {
  const f = pickFiller();
  bubble.querySelector(".status").textContent = f;
  if ($("speak").checked && !useFish() && "speechSynthesis" in window) {
    const u = new SpeechSynthesisUtterance(f); u.lang = $("lang").value; u.rate = 1.05;
    u.onstart = () => mode("talking"); u.onend = () => { if (!speechSynthesis.speaking) mode("thinking"); };
    speechSynthesis.speak(u);
  }
}

function typingBubble() {
  const d = add("bot typing", "");
  d.innerHTML = '<span class="dots"><i></i><i></i><i></i></span><span class="status"></span>';
  return d;
}

// Speak sentence by sentence while the reply is still streaming in.
let spoken = 0;
function speakChunk(full, final) {
  if (!$("speak").checked || useFish() || !("speechSynthesis" in window)) return;
  const rest = full.slice(spoken);
  const m = final ? [rest] : rest.match(/^[\s\S]*?[.!?।]\s/);
  if (!m || !m[0].trim()) return;
  spoken += m[0].length;
  const u = new SpeechSynthesisUtterance(m[0]);
  u.lang = $("lang").value;
  u.onstart = () => mode("talking");
  u.onend = () => { if (!speechSynthesis.speaking && !speechSynthesis.pending) mode(""); };
  speechSynthesis.speak(u);
}


// Fish Audio S3 Pro voice (server proxies the API so the key stays secret).
let fishAudio = null;
async function fishSpeak(text, btn) {
  if (fishAudio) { fishAudio.pause(); fishAudio = null; }
  const t0 = performance.now();
  if (btn) btn.textContent = "…";
  mode("thinking");
  try {
    const r = await fetch("/api/tts", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ text: text.slice(0, 400), voice: $("engine").value === "fish-default" ? "default" : "indian" }) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
    const url = URL.createObjectURL(await r.blob());
    $("stat").textContent = "Fish voice ready in " + ((performance.now() - t0) / 1000).toFixed(1) + "s";
    fishAudio = new Audio(url);
    fishAudio.onplay = () => mode("talking");
    fishAudio.onended = fishAudio.onerror = () => mode("");
    await fishAudio.play();
  } catch (e) { mode(""); $("stat").textContent = "Fish voice: " + e.message; }
  finally { if (btn) btn.textContent = "🐟 replay in Fish voice"; }
}
function addReplay(bubble, text) {
  const b = document.createElement("button");
  b.type = "button"; b.className = "replay"; b.textContent = "🐟 replay in Fish voice";
  b.onclick = () => fishSpeak(text, b);
  bubble.appendChild(b);
}
const useFish = () => $("engine").value.startsWith("fish");

let busy = false;
async function send(text) {
  text = text.trim();
  if (!text || busy) return;
  busy = true; $("send").disabled = true;
  add("me", text);
  $("text").value = "";
  mode("thinking");
  speechSynthesis.cancel(); spoken = 0; if (fishAudio) { fishAudio.pause(); fishAudio = null; }
  const t0 = performance.now();
  const bubble = typingBubble();
  let reply = "", got = false, fillerDone = false;
  const fillerTimer = setTimeout(() => { if (!got && !fillerDone) { fillerDone = true; sayFiller(bubble); } }, 900);
  try {
    const r = await fetch("/api/stream", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, text }),
    });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
    const rd = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await rd.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const ev = JSON.parse(buf.slice(0, i).replace(/^data: /, "")); buf = buf.slice(i + 2);
        if (ev.type === "start") { sessionId = ev.session_id; $("alert").hidden = !ev.urgent; }
        else if (ev.type === "tool") {
          if (!fillerDone) { fillerDone = true; sayFiller(bubble); }
          else bubble.querySelector(".status").textContent = TOOL_LABEL[ev.name] || "working…";
        } else if (ev.type === "early") { fillerDone = true; add("bot", ev.text); if ($("speak").checked && !useFish()) { const u = new SpeechSynthesisUtterance(ev.text); u.lang = $("lang").value; speechSynthesis.speak(u); } }
        else if (ev.type === "delta") {
          if (!got) { got = true; clearTimeout(fillerTimer); if (spoken === 0) speechSynthesis.cancel(); bubble.className = "msg bot"; bubble.textContent = ""; $("stat").textContent = "first words: " + ((performance.now() - t0) / 1000).toFixed(1) + "s"; }
          reply += ev.text; bubble.textContent = reply; log.scrollTop = log.scrollHeight;
          speakChunk(reply, false);
        } else if (ev.type === "error") throw new Error(ev.message);
        else if (ev.type === "done") {
          const meta = (ev.tools.length ? "tools: " + ev.tools.join(", ") + " · " : "") +
            (ev.first_ms != null ? "first words " + (ev.first_ms / 1000).toFixed(1) + "s · " : "") + "total " + (ev.latency_ms / 1000).toFixed(1) + "s";
          const s = document.createElement("small"); s.textContent = meta; bubble.appendChild(s);
          $("stat").textContent = "last reply: " + (ev.latency_ms / 1000).toFixed(1) + "s (first words " + ((ev.first_ms || ev.latency_ms) / 1000).toFixed(1) + "s)";
        }
      }
    }
    if (!got) { bubble.className = "msg bot"; bubble.textContent = "(no reply)"; }
    speakChunk(reply, true);
    if (got && reply.trim()) { addReplay(bubble, reply.trim()); if ($("speak").checked && useFish()) fishSpeak(reply.trim()); }
    if (!speechSynthesis.speaking && !fishAudio) mode("");
  } catch (e) {
    mode("");
    bubble.className = "msg bot"; bubble.textContent = "Sorry, I hit a problem: " + e.message;
  } finally { clearTimeout(fillerTimer); busy = false; $("send").disabled = false; }
}

// Warm the server and the model connection as soon as the page opens.
fetch("/api/warm", { method: "POST" }).catch(() => {});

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
