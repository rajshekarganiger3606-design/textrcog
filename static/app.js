const $ = (id) => document.getElementById(id);
const esc = (value) => String(value).replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[c]));

let socket = null;
let mediaRecorder = null;
let stream = null;
let recording = false;
let paused = false;
let elapsed = 0;
let timer = null;
let editingId = null;
let historyPage = 1;
let historyItems = {};

async function api(url, method = "GET", body) {
  const response = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.error || response.statusText);
  }
  return response.status === 204 ? null : response.json();
}

function toast(message, isError = false) {
  const element = $("toast");
  element.textContent = message;
  element.classList.toggle("error", isError);
  element.classList.add("show");
  setTimeout(() => element.classList.remove("show"), 2600);
}

function showView(name) {
  document.querySelectorAll(".view").forEach((view) => view.classList.remove("active"));
  document.querySelectorAll(".nav-item").forEach((item) => item.classList.toggle("active", item.dataset.view === name));
  const view = $(name === "live" ? "liveView" : `${name}View`);
  if (view) view.classList.add("active");
  const titles = {
    dashboard: ["Dashboard", "Overview of your speech-to-text activity"],
    live: ["Live transcription", "Record and transcribe with Faster-Whisper"],
    history: ["Transcription history", "Search, view, edit, and export transcripts"],
    settings: ["Settings", "Configure transcription and appearance"],
  };
  $("pageTitle").textContent = titles[name][0];
  $("pageSubtitle").textContent = titles[name][1];
  if (name === "dashboard") loadStats();
  if (name === "history") loadHistory();
  if (window.innerWidth < 900) document.body.classList.remove("menu-open");
}

document.querySelectorAll(".nav-item").forEach((item) => item.addEventListener("click", () => showView(item.dataset.view)));
$("menu").onclick = () => document.body.classList.toggle("menu-open");

function formatDuration(seconds) {
  const value = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(value / 3600);
  const minutes = Math.floor((value % 3600) / 60);
  const secs = value % 60;
  return hours ? `${hours}h ${minutes}m` : minutes ? `${minutes}m ${secs}s` : `${secs}s`;
}

async function loadStats() {
  try {
    const data = await api("/api/dashboard/stats");
    $("totalCount").textContent = data.total;
    $("totalDuration").textContent = formatDuration(data.duration);
    $("languageCount").textContent = data.languages.length;
    $("recentList").innerHTML = data.recent.length ? data.recent.map((item) => `
      <div class="recent-item"><div class="recent-icon">◉</div><div><strong>${esc(item.text.length > 85 ? item.text.slice(0, 85) + "..." : item.text)}</strong><span>${esc(item.language)} · ${new Date(item.created_at).toLocaleString()}</span></div></div>
    `).join("") : '<p class="muted">No transcriptions yet.</p>';
    $("languageStats").innerHTML = data.languages.length ? data.languages.map((item) => `
      <div class="language-row"><div><span>${esc(item.language)}</span><strong>${item.count}</strong></div><div class="bar"><i style="width:${Math.max(8, item.count / data.total * 100)}%"></i></div></div>
    `).join("") : '<p class="muted">No language data yet.</p>';
  } catch (error) {
    toast(error.message, true);
  }
}

function connectSocket() {
  if (!window.io) {
    $("recordingState").textContent = "Error";
    toast("Socket.IO client could not load.", true);
    return;
  }
  socket = io();
  socket.on("connect", () => setRecordStatus("Ready"));
  socket.on("disconnect", () => {
    if (recording) setRecordStatus("Network disconnected");
  });
  socket.on("processing", () => {
    $("processingStatus").classList.add("visible");
    setRecordStatus("Processing");
  });
  socket.on("transcription", (payload) => {
    $("processingStatus").classList.remove("visible");
    setRecordStatus(recording ? (paused ? "Paused" : "Recording") : "Completed");
    if (payload.confirmed) $("liveTranscript").textContent = payload.confirmed;
    $("detectedLanguage").textContent = payload.language === "unknown" ? "Auto detect" : payload.language;
    $("saveButton").disabled = !$("liveTranscript").innerText.trim();
  });
  socket.on("transcription_error", (payload) => {
    $("processingStatus").classList.remove("visible");
    setRecordStatus("Error");
    toast(payload.error, true);
  });
}

function setRecordStatus(status) {
  $("recordingState").textContent = status;
  $("waveform").classList.toggle("active", status === "Recording");
  document.querySelector(".record-button").classList.toggle("active", status === "Recording");
}

function updateTimer() {
  elapsed += 1;
  $("recordingTimer").textContent = new Date(elapsed * 1000).toISOString().substring(14, 19);
}

async function startRecording() {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    $("unsupported").hidden = false;
    setRecordStatus("Error");
    return;
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
    });
    const preferred = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
    const mimeType = preferred.find((type) => MediaRecorder.isTypeSupported(type));
    mediaRecorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    recording = true;
    paused = false;
    elapsed = 0;
    $("recordingTimer").textContent = "00:00";
    $("liveTranscript").textContent = "";
    socket?.emit("recording_state", { state: "start" });

    mediaRecorder.ondataavailable = async (event) => {
      if (!event.data.size) return;
      const buffer = await event.data.arrayBuffer();
      socket?.emit("audio_chunk", { language: $("languageMode").value, audio: buffer });
    };
    mediaRecorder.onerror = () => {
      setRecordStatus("Error");
      toast("The recorder encountered an audio error.", true);
    };
    mediaRecorder.start(4000);
    timer = setInterval(updateTimer, 1000);
    setRecordStatus("Recording");
    $("startButton").disabled = true;
    $("pauseButton").disabled = false;
    $("stopButton").disabled = false;
    $("saveButton").disabled = true;
  } catch (error) {
    setRecordStatus("Error");
    toast(error.name === "NotAllowedError" ? "Microphone permission was denied." : error.message, true);
  }
}

function pauseRecording() {
  if (!mediaRecorder) return;
  if (!paused && mediaRecorder.state === "recording") {
    mediaRecorder.pause();
    paused = true;
    clearInterval(timer);
    $("pauseButton").textContent = "Resume";
    setRecordStatus("Paused");
  } else if (paused && mediaRecorder.state === "paused") {
    mediaRecorder.resume();
    paused = false;
    timer = setInterval(updateTimer, 1000);
    $("pauseButton").textContent = "Pause";
    setRecordStatus("Recording");
  }
}

function stopRecording() {
  if (!mediaRecorder) return;
  if (mediaRecorder.state !== "inactive") mediaRecorder.stop();
  clearInterval(timer);
  stream?.getTracks().forEach((track) => track.stop());
  recording = false;
  paused = false;
  socket?.emit("recording_state", { state: "stop", duration: elapsed });
  setRecordStatus("Completed");
  $("startButton").disabled = false;
  $("pauseButton").disabled = true;
  $("pauseButton").textContent = "Pause";
  $("stopButton").disabled = true;
  $("saveButton").disabled = !$("liveTranscript").innerText.trim();
}

$("startButton").onclick = startRecording;
$("recordButton").onclick = () => recording ? stopRecording() : startRecording();
$("pauseButton").onclick = pauseRecording;
$("stopButton").onclick = stopRecording;

$("saveButton").onclick = async () => {
  const text = $("liveTranscript").innerText.trim();
  if (!text) return toast("Nothing to save yet.", true);
  try {
    await api("/api/transcriptions", "POST", {
      text,
      language: $("detectedLanguage").textContent === "Auto detect" ? $("languageMode").value : $("detectedLanguage").textContent,
      duration: elapsed,
    });
    toast("Transcription saved.");
    $("saveButton").disabled = true;
    loadStats();
  } catch (error) {
    toast(error.message, true);
  }
};

$("copyButton").onclick = async () => {
  const text = $("liveTranscript").innerText.trim();
  if (!text) return toast("Nothing to copy.", true);
  await navigator.clipboard.writeText(text);
  toast("Copied to clipboard.");
};
$("clearButton").onclick = () => {
  $("liveTranscript").textContent = "";
  $("saveButton").disabled = true;
};

async function loadHistory() {
  const query = encodeURIComponent($("historySearch").value.trim());
  try {
    const data = await api(`/api/transcriptions?q=${query}&page=${historyPage}&per_page=10`);
    historyItems = Object.fromEntries(data.items.map((item) => [item.id, item]));
    $("historyRows").innerHTML = data.items.length ? data.items.map((item) => `
      <tr>
        <td>${item.id}</td>
        <td class="text">${esc(item.text)}</td>
        <td><span class="language-badge">${esc(item.language)}</span></td>
        <td>${formatDuration(item.duration)}</td>
        <td>${new Date(item.created_at).toLocaleString()}</td>
        <td class="actions">
          <button data-view="${item.id}" title="View">View</button>
          <button data-edit="${item.id}" title="Edit">Edit</button>
          <button data-copy="${item.id}" title="Copy">Copy</button>
          <button data-download="${item.id}" title="Download">TXT</button>
          <button class="danger" data-delete="${item.id}" title="Delete">Delete</button>
        </td>
      </tr>
    `).join("") : '<tr><td colspan="6" class="muted">No transcriptions found.</td></tr>';
    $("pageInfo").textContent = `Page ${data.page} of ${Math.max(1, data.pages)}`;
    $("previousPage").disabled = data.page <= 1;
    $("nextPage").disabled = data.page >= data.pages;
  } catch (error) {
    toast(error.message, true);
  }
}

$("historyRows").onclick = async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const id = button.dataset.edit || button.dataset.delete || button.dataset.copy || button.dataset.download || button.dataset.view;
  if (!id) return;
  const item = historyItems[id];
  if (button.dataset.edit) {
    editingId = id;
    $("editText").value = item.text;
    $("editDialog").showModal();
  } else if (button.dataset.delete && confirm("Delete this transcription?")) {
    await api(`/api/transcriptions/${id}`, "DELETE");
    toast("Transcription deleted.");
    loadHistory();
  } else if (button.dataset.copy) {
    await navigator.clipboard.writeText(item.text);
    toast("Copied to clipboard.");
  } else if (button.dataset.download) {
    const url = URL.createObjectURL(new Blob([item.text], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `transcription-${id}.txt`;
    link.click();
    URL.revokeObjectURL(url);
  } else if (button.dataset.view) {
    alert(item.text);
  }
};
$("editCancel").onclick = () => $("editDialog").close();
$("editSave").onclick = async () => {
  await api(`/api/transcriptions/${editingId}`, "PUT", { text: $("editText").value });
  $("editDialog").close();
  toast("Transcription updated.");
  loadHistory();
};
let searchTimer;
$("historySearch").oninput = () => {
  clearTimeout(searchTimer);
  historyPage = 1;
  searchTimer = setTimeout(loadHistory, 250);
};
$("previousPage").onclick = () => { historyPage -= 1; loadHistory(); };
$("nextPage").onclick = () => { historyPage += 1; loadHistory(); };

const savedTheme = localStorage.getItem("theme") || "light";
function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $("themeSetting").value = theme;
  localStorage.setItem("theme", theme);
}
$("themeToggle").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
$("themeSetting").onchange = (event) => setTheme(event.target.value);
$("languageMode").onchange = (event) => localStorage.setItem("languageMode", event.target.value);
$("languageMode").value = localStorage.getItem("languageMode") || "auto";
setTheme(savedTheme);

connectSocket();
loadStats();
