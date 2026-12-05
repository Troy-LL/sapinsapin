const $ = (id) => document.getElementById(id);

let meta = null;
let lines = [];
let lastSettings = "";
let lastLabels = [];

async function fetchJson(url, options) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data.detail || res.statusText;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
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

async function loadClip(text, audioEl, statsEl) {
  const data = await fetchJson("/api/synthesize", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(synthPayload(text)),
  });
  lastSettings = data.settings;
  if (statsEl) statsEl.textContent = data.stats || "";
  if (audioEl._url) URL.revokeObjectURL(audioEl._url);
  const url = b64ToAudioUrl(data.audio_base64);
  audioEl._url = url;
  audioEl.src = url;
  return data;
}

function playThrough(audioEl) {
  return new Promise((resolve, reject) => {
    const finish = () => {
      audioEl.removeEventListener("ended", finish);
      audioEl.removeEventListener("error", fail);
      resolve();
    };
    const fail = () => {
      audioEl.removeEventListener("ended", finish);
      audioEl.removeEventListener("error", fail);
      reject(new Error("The clip did not play."));
    };
    audioEl.addEventListener("ended", finish);
    audioEl.addEventListener("error", fail);
    audioEl.play().catch(reject);
  });
}

function variantTexts() {
  const plain = $("plain").value.trim();
  const tuldik = $("tuldik").value.trim();
  const ra = $("respell-a").value.trim();
  const rb = $("respell-b").value.trim();
  const rc = $("respell-c").value.trim();
  if (currentBackend() === "hosted") {
    return [
      { key: "default", text: plain, aud: $("aud-default"), stats: $("stats-default") },
      { key: "tuldik", text: tuldik || plain, aud: $("aud-a"), stats: $("stats-a") },
      { key: "respell_b", text: rb, aud: $("aud-b"), stats: $("stats-b") },
      { key: "respell_c", text: rc, aud: $("aud-c"), stats: $("stats-c") },
    ];
  }
  return [
    { key: "default", text: plain, aud: $("aud-default"), stats: $("stats-default") },
    { key: "respell_a", text: ra, aud: $("aud-a"), stats: $("stats-a") },
    { key: "respell_b", text: rb, aud: $("aud-b"), stats: $("stats-b") },
    { key: "respell_c", text: rc, aud: $("aud-c"), stats: $("stats-c") },
  ];
}

function updateBackendUi() {
  const hosted = currentBackend() === "hosted";
  $("speaker-wrap").hidden = hosted || meta?.show_speaker === false;
  $("hosted-wrap").hidden = !hosted || !meta?.hosted_available;
  $("tuldik-wrap").hidden = !hosted;
  $("pick-tuldik").hidden = !hosted;
  $("label-a").textContent = hosted ? "Tuldik" : "A";
  if (meta?.voice_note) $("voice-note").textContent = meta.voice_note;
}

async function loadMeta() {
  meta = await fetchJson("/api/meta");
  $("backend").innerHTML = meta.backends
    .map((b) => `<option value="${b}">${b}</option>`)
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
    .map((row) => `<option value="${row.id}">${row.id}: ${row.plain}</option>`)
    .join("");
  if (prev && lines.some((r) => r.id === prev)) sel.value = prev;
  fillFields();
  setStatus(`Loaded ${lines.length} lines from disk.`);
}

function clearClips() {
  for (const slot of ["default", "a", "b", "c"]) {
    const aud = $(`aud-${slot}`);
    aud.pause();
    aud.removeAttribute("src");
    $(`stats-${slot}`).textContent = "";
  }
  document.querySelectorAll('input[name="pick"]').forEach((el) => {
    el.checked = false;
  });
  $("note").value = "";
}

function fillFields() {
  const id = $("line-select").value;
  const row = lines.find((r) => r.id === id);
  if (!row) return;
  $("plain").value = row.plain || "";
  $("tuldik").value = row.tuldik || "";
  $("respell-a").value = row.respell_a || "";
  $("respell-b").value = row.respell_b || "";
  $("respell-c").value = row.respell_c || "";
  $("meaning").value = row.meaning || "";
  $("notes").textContent = row.notes || "";
  clearClips();
}

async function playAll() {
  const button = $("play-all");
  button.disabled = true;
  const variants = variantTexts();
  lastLabels = [];
  const errors = [];
  const ready = [];
  setStatus("Loading Default, A, B, and C.");
  for (const v of variants) {
    if (v.key !== "default" && !v.text) {
      v.stats.textContent = "empty";
      v.aud.removeAttribute("src");
      lastLabels.push(`${v.key} empty`);
      continue;
    }
    try {
      await loadClip(v.text || $("plain").value.trim(), v.aud, v.stats);
      lastLabels.push(v.key);
      ready.push(v);
    } catch (err) {
      errors.push(`${v.key}: ${err.message}`);
      v.stats.textContent = err.message;
    }
  }
  if (!ready.length) {
    setStatus(errors.join(" · "), true);
    button.disabled = false;
    return;
  }
  try {
    for (const v of ready) await playThrough(v.aud);
    setStatus(errors.length
      ? `Played the clips that loaded. ${errors.join(" · ")}`
      : "Heard Default, A, B, and C. Pick the one with the right stress, then save.");
  } catch {
    setStatus("The clips are loaded. Press play on Default, then A, B, and C.");
  } finally {
    button.disabled = false;
  }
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
  setStatus(`Saved respellings for ${id}.`);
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
    setStatus("Choose a pick first.", true);
    return;
  }
  const data = await fetchJson("/api/picks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      tester: $("tester").value,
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
  setStatus(`Saved pick to ${data.path}.`);
}

document.querySelectorAll("[data-play]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const slot = btn.getAttribute("data-play");
    const map = {
      default: { text: () => $("plain").value.trim(), aud: $("aud-default"), stats: $("stats-default") },
      a: {
        text: () =>
          currentBackend() === "hosted"
            ? $("tuldik").value.trim() || $("plain").value.trim()
            : $("respell-a").value.trim(),
        aud: $("aud-a"),
        stats: $("stats-a"),
      },
      b: { text: () => $("respell-b").value.trim(), aud: $("aud-b"), stats: $("stats-b") },
      c: { text: () => $("respell-c").value.trim(), aud: $("aud-c"), stats: $("stats-c") },
    };
    const item = map[slot];
    const text = item.text();
    if (!text) {
      item.stats.textContent = "empty";
      setStatus("That clip is empty. Type a spelling in Respell C first.", true);
      return;
    }
    try {
      await loadClip(text, item.aud, item.stats);
      await playThrough(item.aud);
      setStatus(`Played ${slot}.`);
    } catch (err) {
      setStatus(err.message, true);
    }
  });
});

$("reload-lines").addEventListener("click", () => loadLines());
$("line-select").addEventListener("change", fillFields);
$("play-all").addEventListener("click", () => playAll().catch((e) => setStatus(e.message, true)));
$("save-respellings").addEventListener("click", () => saveRespellings().catch((e) => setStatus(e.message, true)));
$("save-pick").addEventListener("click", () => savePick().catch((e) => setStatus(e.message, true)));
$("backend").addEventListener("change", updateBackendUi);

await loadMeta();
await loadLines();