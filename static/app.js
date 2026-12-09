const $ = (id) => document.getElementById(id);
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;

let recognition = null;
let listening = false;
let finalText = "";
let editingId = null;

const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ---------- Real-time transcription (Web Speech API) ----------
function render(interim = "") {
  $("live").innerHTML = esc(finalText) + (interim ? `<span class="interim">${esc(interim)}</span>` : "");
}

function setStatus(text, on = false) {
  $("status").textContent = text;
  $("status").classList.toggle("on", on);
}

function buildRecognition() {
  const r = new SR();
  r.continuous = true;
  r.interimResults = true;
  r.lang = $("lang").value;

  r.onresult = (e) => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const t = e.results[i][0].transcript;
      if (e.results[i].isFinal) finalText += t.trim() + " ";
      else interim += t;
    }
    render(interim);
  };
  r.onerror = (e) => {
    if (e.error === "no-speech") return;
    setStatus("Error: " + e.error);
    if (e.error === "not-allowed" || e.error === "service-not-allowed") stopListening();
  };
  // Chrome ends the session after silence; restart while user hasn't pressed Stop
  r.onend = () => { if (listening) { try { r.start(); } catch (_) {} } };
  return r;
}

function startListening() {
  finalText = $("live").innerText.trim() ? $("live").innerText.trim() + " " : "";
  recognition = buildRecognition();
  listening = true;
  recognition.start();
  $("start").disabled = true; $("stop").disabled = false; $("lang").disabled = true;
  setStatus("● Listening…", true);
}

function stopListening() {
  listening = false;
  if (recognition) recognition.stop();
  $("start").disabled = false; $("stop").disabled = true; $("lang").disabled = false;
  setStatus("Idle");
  render();
}

// ---------- API helpers ----------
async function api(url, method = "GET", body) {
  const res = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || res.statusText);
  return res.status === 204 ? null : res.json();
}

async function copyText(text) {
  if (!text.trim()) {
    $("feedback").textContent = "There is no transcript to copy.";
    return;
  }
  try {
    await navigator.clipboard.writeText(text);
    $("feedback").textContent = "Transcript copied.";
  } catch (_) {
    $("feedback").textContent = "Clipboard access is unavailable in this browser.";
  }
}

// ---------- Dashboard (CRUD) ----------
async function loadHistory() {
  const q = encodeURIComponent($("search").value.trim());
  const items = await api(`/api/transcriptions?q=${q}`);
  $("empty").hidden = items.length > 0;
  $("rows").innerHTML = items.map((t) => `
    <tr>
      <td>${t.id}</td>
      <td class="text">${esc(t.text)}</td>
      <td>${esc(t.language)}</td>
      <td>${new Date(t.created_at).toLocaleString()}</td>
      <td class="actions">
        <button data-copy="${t.id}">Copy</button>
        <button data-edit="${t.id}">Edit</button>
        <button class="danger" data-del="${t.id}">Delete</button>
      </td>
    </tr>`).join("");
  window.__items = Object.fromEntries(items.map((t) => [t.id, t]));
}

$("rows").addEventListener("click", async (e) => {
  const copy = e.target.dataset.copy, edit = e.target.dataset.edit, del = e.target.dataset.del;
  if (copy) {
    await copyText(window.__items[copy].text);
  } else if (edit) {
    editingId = edit;
    $("editText").value = window.__items[edit].text;
    $("editDlg").showModal();
  } else if (del && confirm("Delete this transcription?")) {
    await api(`/api/transcriptions/${del}`, "DELETE");
    loadHistory();
  }
});

$("editCancel").onclick = () => $("editDlg").close();
$("editSave").onclick = async () => {
  await api(`/api/transcriptions/${editingId}`, "PUT", { text: $("editText").value });
  $("editDlg").close();
  loadHistory();
};

$("save").onclick = async () => {
  const text = $("live").innerText.trim();
  if (!text) return alert("Nothing to save yet.");
  await api("/api/transcriptions", "POST", { text, language: $("lang").value });
  finalText = ""; render();
  loadHistory();
};
$("copyLive").onclick = () => copyText($("live").innerText.trim());
$("clear").onclick = () => { finalText = ""; render(); };

let timer;
$("search").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(loadHistory, 250); });

$("start").onclick = startListening;
$("stop").onclick = stopListening;

if (!SR) { $("unsupported").hidden = false; $("start").disabled = true; }
loadHistory();
