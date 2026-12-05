"use strict";

const reply = document.querySelector("#reply");
const token = document.querySelector("#token");
const maxChars = 4096;
const tracks = [...document.querySelectorAll("[data-mode]")].map((section) => ({
  mode: section.dataset.mode, button: section.querySelector("button"),
  audio: section.querySelector("audio"), download: section.querySelector("a"),
  status: section.querySelector('[role="status"]'), url: null, request: null,
}));

function refreshButtons() {
  const length = [...reply.value].length;
  const tooLong = length > maxChars;
  const empty = !reply.value.trim();
  document.querySelector("#count").textContent = `${length} / ${maxChars}`;
  const hint = document.querySelector("#hint");
  const nextHint = tooLong ? "Shorten the reply to 4096 characters to enable playback."
    : empty ? "Enter a Tagalog reply to enable playback." : "Edit the reply to compare another reading.";
  if (hint.textContent !== nextHint) hint.textContent = nextHint;
  reply.setAttribute("aria-invalid", String(tooLong));
  for (const track of tracks) {
    track.button.disabled = empty || tooLong || Boolean(track.request);
  }
}

function reset(track) {
  track.request?.abort();
  track.request = null;
  track.audio.pause();
  track.audio.removeAttribute("src");
  track.audio.load();
  if (track.url) URL.revokeObjectURL(track.url);
  track.url = null;
  track.download.removeAttribute("href");
  track.download.hidden = track.audio.hidden = true;
  track.status.textContent = "";
  track.status.dataset.error = "false";
}

async function play(track) {
  if (track.url) {
    track.audio.currentTime = 0;
    await track.audio.play().catch(() => { track.status.textContent = "Use the audio player to listen."; });
    return;
  }
  const request = new AbortController();
  track.request = request;
  refreshButtons();
  track.status.dataset.error = "false";
  track.status.textContent = "Generating clip…";
  const headers = { "Content-Type": "application/json" };
  if (token.value) headers.Authorization = `Bearer ${token.value}`;
  try {
    const response = await fetch("/speak", {
      method: "POST", headers, signal: request.signal,
      body: JSON.stringify({ text: reply.value, mode: track.mode }),
    });
    if (!response.ok) {
      if (response.status === 401) {
        document.querySelector("#auth").hidden = false;
        token.focus();
      }
      const error = await response.json().catch(() => null);
      throw new Error(error?.detail || `Could not generate the clip (${response.status}). Try again.`);
    }
    if (!response.headers.get("content-type")?.startsWith("audio/wav")) {
      throw new Error("The relay did not return a WAV. Check the relay address and try again.");
    }
    const blob = await response.blob();
    if (request.signal.aborted) return;
    document.querySelector("#auth").hidden = true;
    track.url = URL.createObjectURL(blob);
    track.audio.src = track.download.href = track.url;
    track.audio.hidden = track.download.hidden = false;
    const backend = response.headers.get("X-Grokbot-Backend");
    const fallback = response.headers.get("X-Grokbot-Fallback") === "true";
    const voice = backend === "boses" ? "Boses."
      : fallback ? "Boses was unavailable. This clip is the local voice."
      : backend === "local" ? "Local voice." : "";
    const base = track.mode === "diin" && response.headers.get("X-Diin-Changed") === "false"
      ? "No reviewed correction matched. This uses the original text." : "Clip ready.";
    track.status.textContent = voice ? `${base} ${voice}` : base;
    await track.audio.play().catch(() => {});
  } catch (error) {
    if (!request.signal.aborted) {
      track.status.dataset.error = "true";
      track.status.textContent = error instanceof TypeError
        ? "Cannot reach the relay. Check the connection and try again." : error.message;
    }
  } finally {
    if (track.request === request) track.request = null;
    refreshButtons();
  }
}

for (const track of tracks) {
  track.button.addEventListener("click", () => play(track));
  track.audio.addEventListener("play", () => {
    for (const other of tracks) if (other !== track) other.audio.pause();
  });
}
reply.addEventListener("input", () => { tracks.forEach(reset); refreshButtons(); });
refreshButtons();
fetch("/voice").then((response) => response.ok ? response.json() : null).then((info) => {
  if (!info) return;
  document.querySelector("#speaker").textContent = info.backend === "boses"
    ? "Boses FIL_0078 · 24 kHz mono WAV"
    : "Local CPU voice · 24 kHz mono WAV";
}).catch(() => {});
