const TEXT_DEFAULT = "Pito ang anak nila.";
const TEXT_DIIN_SYNTH = "pi-TO ang anak nila.";
const FALLBACK_DEFAULT = "/samples/audio_quality/improved/pito_seven__default.wav";
const FALLBACK_DIIN = "/samples/audio_quality/improved/pito_seven__diin.wav";
const SYNTH_TIMEOUT_MS = 8000;

const statusEl = document.getElementById("play-status");
const audioEl = document.getElementById("hero-audio");
const btnDefault = document.getElementById("play-default");
const btnDiin = document.getElementById("play-diin");
const playButtons = [btnDefault, btnDiin].filter(Boolean);

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function setStatus(message) {
  if (statusEl) statusEl.textContent = message;
}

function setBusy(busy) {
  for (const btn of playButtons) {
    if (!btn) continue;
    btn.disabled = busy;
    btn.setAttribute("aria-busy", busy ? "true" : "false");
  }
}

function restoreButtonLabels() {
  if (btnDefault) btnDefault.innerHTML = '<span class="icon-play" aria-hidden="true"></span> Play default';
  if (btnDiin) btnDiin.innerHTML = '<span class="icon-play" aria-hidden="true"></span> Play Diin';
}

async function fetchSynth(text) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), SYNTH_TIMEOUT_MS);
  try {
    const res = await fetch("/api/synthesize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, backend: "local" }),
      signal: controller.signal,
    });
    if (!res.ok) {
      const detail = (await res.json().catch(() => ({}))).detail;
      throw new Error(typeof detail === "string" ? detail : "Synth failed");
    }
    return res.json();
  } finally {
    window.clearTimeout(timer);
  }
}

function playBase64Wav(b64) {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  const blob = new Blob([bytes], { type: "audio/wav" });
  const url = URL.createObjectURL(blob);
  audioEl.src = url;
  audioEl.onended = () => URL.revokeObjectURL(url);
  return audioEl.play();
}

function playStaticUrl(url) {
  audioEl.src = url;
  return audioEl.play();
}

async function playMode(mode) {
  const isDefault = mode === "default";
  const text = isDefault ? TEXT_DEFAULT : TEXT_DIIN_SYNTH;
  const fallback = isDefault ? FALLBACK_DEFAULT : FALLBACK_DIIN;
  const activeBtn = isDefault ? btnDefault : btnDiin;
  const originalLabel = activeBtn?.textContent?.trim() ?? "";

  setBusy(true);
  if (activeBtn) activeBtn.textContent = "Generating…";
  setStatus("Generating audio…");

  try {
    const body = await fetchSynth(text);
    await playBase64Wav(body.audio_base64);
    setStatus("Playing live synth from this laptop.");
  } catch {
    try {
      await playStaticUrl(fallback);
      setStatus("Playing saved sample—live synth was unavailable.");
    } catch {
      setStatus("Couldn't play audio. Check that the server is running and try again.");
    }
  } finally {
    restoreButtonLabels();
    setBusy(false);
    if (activeBtn && !statusEl?.textContent) {
      setStatus(originalLabel);
    }
  }
}

btnDefault?.addEventListener("click", () => playMode("default"));
btnDiin?.addEventListener("click", () => playMode("diin"));

document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
  anchor.addEventListener("click", (event) => {
    const id = anchor.getAttribute("href");
    if (!id || id === "#") return;
    const target = document.querySelector(id);
    if (!target) return;
    event.preventDefault();
    const behavior = reducedMotion ? "auto" : "smooth";
    target.scrollIntoView({ behavior, block: "start" });
    if (id === "#demo-card" && target.tabIndex < 0) target.tabIndex = -1;
    if (id === "#demo-card") target.focus({ preventScroll: true });
  });
});