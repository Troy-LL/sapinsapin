const $ = (id) => document.getElementById(id);

const BACKEND_LABELS = {
  local: "This laptop (SpeechT5)",
  hosted: "Sapin cloud (stress marks)",
};

const PICKS_LOCAL = [
  { value: "default", label: "Default" },
  { value: "respell_a", label: "Spelling A" },
  { value: "respell_b", label: "Spelling B" },
  { value: "respell_c", label: "Spelling C" },
  { value: "no difference", label: "No difference" },
  { value: "all bad", label: "All sound wrong" },
];

const PICKS_HOSTED_EXTRA = { value: "tuldik", label: "Stress marks (tuldik)" };

let meta = null;
let lines = [];
let lastSettings = "";
let lastLabels = [];

function friendlyError(message) {
  const m = String(message || "");
  if (m.includes("429") || /too many requests/i.test(m)) {
    return "Couldn't generate audio. Check Wi‑Fi or try again in a minute.";
  }
  if (m.includes("Internal Server Error")) {
    return "Couldn't generate audio. The voice may still be loading—wait and try again.";
  }
  return m;
}

async function fetchJson(url, options) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data.detail || res.statusText;
    throw new Error(friendlyError(typeof detail === "string" ? detail : JSON.stringify(detail)));
  }
  return data;
}

function setStatus(msg, isError = false) {
  const el = $("status");
  el.textContent = msg;
  el.classList.toggle("error", isError);
}

function currentBackend() {
  return $("backend").value;
}

function synthPayload(text) {
  return {
    text,
    speaker: $("speaker").value || null,
    backend: currentBackend(),
    hosted_voice: $("hosted-voice").value || null,
  };
}

function b64ToAudioUrl(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
  const blob = new Blob([bytes], { type: "audio/wav" });
  return URL.createObjectURL(blob);
}

function clipCardForAud(audioEl) {
  return audioEl.closest(".clip-card");
}

function setCardLoading(audioEl, loading) {
  const card = clipCardForAud(audioEl);
  if (!card) return;
  card.classList.toggle("is-loading", loading);
  card.classList.remove("has-error");
}

function setCardError(audioEl) {
  const card = clipCardForAud(audioEl);
  if (card) {
    card.classList.remove("is-loading");
    card.classList.add("has-error");
  }
}

async function playText(text, audioEl, statsEl) {
  setCardLoading(audioEl, true);
  try {
    const data = await fetchJson("/api/synthesize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(synthPayload(text)),
    });
    lastSettings = data.settings;
    if (statsEl) {
      statsEl.textContent = data.stats || "";
      statsEl.hidden = !data.stats;
    }
    const url = b64ToAudioUrl(data.audio_base64);
    audioEl.src = url;
    audioEl.hidden = false;
    setCardLoading(audioEl, false);
    await audioEl.play();
    return data;
  } catch (err) {
    setCardError(audioEl);
    throw err;
  }
}

function variantTexts() {
  const plain = $("plain").value.trim();
  const tuldik = $("tuldik").value.trim();
  const ra = $("respell-a").value.trim();
  const rb = $("respell-b").value.trim();
  const rc = $("respell-c").value.trim();
  if (currentBackend() === "hosted") {
    return [
      { key: "default", text: plain, aud: $("aud-default"), stats: $("stats-default"), empty: $("empty-default") },
      { key: "tuldik", text: tuldik || plain, aud: $("aud-a"), stats: $("stats-a"), empty: $("empty-a"), slot: "a" },
      { key: "respell_b", text: rb, aud: $("aud-b"), stats: $("stats-b"), empty: $("empty-b"), slot: "b" },
      { key: "respell_c", text: rc, aud: $("aud-c"), stats: $("stats-c"), empty: $("empty-c"), slot: "c" },
    ];
  }
  return [
    { key: "default", text: plain, aud: $("aud-default"), stats: $("stats-default"), empty: $("empty-default") },
    { key: "respell_a", text: ra, aud: $("aud-a"), stats: $("stats-a"), empty: $("empty-a"), slot: "a" },
    { key: "respell_b", text: rb, aud: $("aud-b"), stats: $("stats-b"), empty: $("empty-b"), slot: "b" },
    { key: "respell_c", text: rc, aud: $("aud-c"), stats: $("stats-c"), empty: $("empty-c"), slot: "c" },
  ];
}

function renderPickOptions() {
  const hosted = currentBackend() === "hosted";
  const container = $("pick-options");
  const picks = [...PICKS_LOCAL];
  if (hosted && meta?.hosted_available) {
    picks.splice(1, 0, PICKS_HOSTED_EXTRA);
  }
  container.innerHTML = picks
    .map(
      (p) =>
        `<label><input type="radio" name="pick" value="${p.value}" /> ${p.label}</label>`,
    )
    .join("");
}

function updateBackendUi() {
  const hosted = currentBackend() === "hosted";
  $("speaker-wrap").hidden = hosted;
  $("hosted-wrap").hidden = !hosted || !meta?.hosted_available;
  $("label-a").textContent = hosted ? "Stress marks" : "Spelling A";
  $("tuldik-wrap").hidden = !hosted;
  renderPickOptions();
  updateEmptyStates();
}

function updateEmptyStates() {
  const hosted = currentBackend() === "hosted";
  const slots = [
    { key: "a", text: hosted ? $("tuldik").value.trim() : $("respell-a").value.trim() },
    { key: "b", text: $("respell-b").value.trim() },
    { key: "c", text: $("respell-c").value.trim() },
  ];
  for (const { key, text } of slots) {
    const emptyEl = $(`empty-${key}`);
    const aud = $(`aud-${key}`);
    const has = Boolean(text);
    if (emptyEl) {
      emptyEl.hidden = has;
      emptyEl.textContent = has ? "" : "Not set";
    }
    if (!has && aud) {
      aud.removeAttribute("src");
      aud.hidden = true;
    } else if (aud) {
      aud.hidden = false;
    }
  }
}

function lineOptionLabel(row, index) {
  const plain = (row.plain || "").trim();
  const short = plain.length > 42 ? `${plain.slice(0, 42)}…` : plain;
  const meaning = (row.meaning || "").trim();
  return `${index + 1} · ${short}${meaning ? ` — ${meaning}` : ""}`;
}

function stressHintFromRow(row) {
  const meaning = (row.meaning || "").trim();
  if (!meaning) return "";
  if (meaning.includes("not")) {
    return `Stress target: ${meaning.charAt(0).toUpperCase()}${meaning.slice(1)}`;
  }
  return "";
}

function firstRespellDelta(plain, respell) {
  if (!plain || !respell) return "";
  const pw = plain.split(/\s+/);
  const rw = respell.split(/\s+/);
  for (let i = 0; i < Math.min(pw.length, rw.length); i += 1) {
    if (pw[i].replace(/[^\w]/g, "").toLowerCase() !== rw[i].replace(/[^\w-]/g, "").toLowerCase()) {
      return `Changed word: “${pw[i]}” → “${rw[i]}”`;
    }
    if (pw[i] !== rw[i]) {
      return `Changed word: “${pw[i]}” → “${rw[i]}”`;
    }
  }
  return "";
}

async function loadMeta() {
  meta = await fetchJson("/api/meta");
  $("backend").innerHTML = meta.backends
    .map((b) => `<option value="${b}">${BACKEND_LABELS[b] || b}</option>`)
    .join("");
  $("backend").value = meta.default_backend;
  $("speaker").innerHTML = meta.speakers.map((s) => `<option value="${s}">${s}</option>`).join("");
  $("speaker").value = meta.active_speaker;
  $("hosted-voice").innerHTML = meta.hosted_voices
    .map((v) => `<option value="${v}">${v}</option>`)
    .join("");
  $("hosted-voice").value = meta.hosted_voice;
  updateBackendUi();
}

async function loadLines() {
  const data = await fetchJson("/api/lines");
  lines = data.lines;
  const sel = $("line-select");
  const prev = sel.value;
  sel.innerHTML = lines
    .map((row, i) => `<option value="${row.id}">${lineOptionLabel(row, i)}</option>`)
    .join("");
  if (prev && lines.some((r) => r.id === prev)) sel.value = prev;
  fillFields();
  setStatus(`Loaded ${lines.length} test lines.`);
}

function fillFields() {
  const id = $("line-select").value;
  const row = lines.find((r) => r.id === id);
  if (!row) return;
  const plain = row.plain || "";
  $("plain").value = plain;
  $("sentence-display").textContent = plain.trim() || "—";
  $("tuldik").value = row.tuldik || "";
  $("respell-a").value = row.respell_a || "";
  $("respell-b").value = row.respell_b || "";
  $("respell-c").value = row.respell_c || "";
  const meaning = (row.meaning || "").trim();
  $("listen-meaning").textContent = meaning || "—";
  const hint = stressHintFromRow(row);
  const hintEl = $("stress-hint");
  if (hint) {
    hintEl.textContent = hint;
    hintEl.hidden = false;
  } else {
    hintEl.hidden = true;
  }
  const delta = firstRespellDelta(row.plain, row.respell_a);
  if (delta && !hint) {
    hintEl.textContent = delta;
    hintEl.hidden = false;
  }
  const notesEl = $("notes");
  if (row.notes) {
    notesEl.textContent = row.notes;
    notesEl.hidden = false;
  } else {
    notesEl.hidden = true;
  }
  updateEmptyStates();
}

async function playAll() {
  const btn = $("play-all");
  btn.disabled = true;
  btn.setAttribute("aria-busy", "true");
  const variants = variantTexts();
  lastLabels = [];
  const errors = [];
  for (const v of variants) {
    if (v.key !== "default" && !v.text) {
      if (v.stats) {
        v.stats.textContent = "";
        v.stats.hidden = true;
      }
      lastLabels.push(`${v.key} (empty)`);
      continue;
    }
    try {
      await playText(v.text || $("plain").value.trim(), v.aud, v.stats);
      lastLabels.push(v.key);
    } catch (err) {
      errors.push(`${v.key}: ${err.message}`);
      if (v.stats) {
        v.stats.textContent = err.message;
        v.stats.hidden = false;
      }
    }
  }
  btn.disabled = false;
  btn.removeAttribute("aria-busy");
  if (errors.length) setStatus(errors.join(" · "), true);
  else setStatus("All clips rendered. Use the players to replay any variant.");
}

async function saveRespellings() {
  const id = $("line-select").value;
  await fetchJson(`/api/lines/${encodeURIComponent(id)}/respellings`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      respell_a: $("respell-a").value,
      respell_b: $("respell-b").value,
      respell_c: $("respell-c").value,
    }),
  });
  await loadLines();
  setStatus("Spellings saved.");
}

function chosenTextForPick(pick) {
  const plain = $("plain").value.trim();
  const map = {
    default: plain,
    respell_a: $("respell-a").value.trim(),
    tuldik: $("tuldik").value.trim(),
    respell_b: $("respell-b").value.trim(),
    respell_c: $("respell-c").value.trim(),
  };
  return map[pick] || "";
}

async function savePick() {
  const pick = document.querySelector('input[name="pick"]:checked')?.value;
  if (!pick) {
    setStatus("Choose which clip sounded best.", true);
    $("pick-fieldset").scrollIntoView({ behavior: "smooth", block: "nearest" });
    return;
  }
  const data = await fetchJson("/api/picks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      tester: "",
      line_id: $("line-select").value,
      pick,
      chosen_text: chosenTextForPick(pick),
      note: $("note").value,
      backend: currentBackend(),
      hosted_voice: $("hosted-voice").value,
      voice_settings: lastSettings,
      candidate_labels: lastLabels.join("|"),
    }),
  });
  setStatus(`Saved your pick (${data.path || "results file"}).`);
}

$("reload-lines").addEventListener("click", () => loadLines().catch((e) => setStatus(e.message, true)));
$("line-select").addEventListener("change", fillFields);
$("play-all").addEventListener("click", () => playAll().catch((e) => setStatus(e.message, true)));
$("save-respellings").addEventListener("click", () => saveRespellings().catch((e) => setStatus(e.message, true)));
$("save-pick").addEventListener("click", () => savePick().catch((e) => setStatus(e.message, true)));
$("backend").addEventListener("change", updateBackendUi);
["respell-a", "respell-b", "respell-c", "tuldik"].forEach((id) => {
  $(id).addEventListener("input", updateEmptyStates);
});

await loadMeta();
await loadLines();
// Clear noisy initial status after first paint
if ($("status").textContent.startsWith("Loaded")) {
  setTimeout(() => {
    if ($("status").textContent.startsWith("Loaded")) $("status").textContent = "";
  }, 2500);
}