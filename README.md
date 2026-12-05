# Diin

Diin adds the right stress marks to Filipino text before it reaches an existing voice, so the same voice stops reading our words like a foreigner reading off a card.

Lane: Our languages. Build event with SapinSapin AI, BetterGov.PH, and The Philippine AI Report, December 5, 2026.

## Who it is for

- A Lola who stops listening when a phone butchers her language.
- Her grandkid in Cebu, whose apps only sound right in English.

Stress changes meaning: *buhay* (life) vs *buháy* (alive); *pito* (whistle) vs *pitó* (seven); *batà* (child) vs *batá* (endure).

## Give Grokbot a voice

Grokbot writes the reply; the robot plays it. The Python relay returns one
complete 24 kHz mono PCM16 WAV.

Offline, that WAV comes from a local CPU model: a 5,365,409-parameter
convolutional acoustic net plus Griffin-Lim. No GPU and no API key. The weights
were trained here on FLEURS Filipino (`fil_ph`, CC-BY-4.0). Whisper-small
round-trip CER on five short lines is 1.099, so this is not an
intelligible voice yet. Counts, the training run, and that CER are in
[docs/local-tts.md](docs/local-tts.md).

When `SAPIN_API_KEY` is set and the backend is left on auto, the relay still
sends the reply to Boses `halohalo/tts-fil`, speaker `FIL_0078`. If that call
fails, it falls back to the local model. `GROKBOT_TTS_BACKEND=local` or
`boses` pins one. The local model does not need a Rust toolchain.

On the **relay**, from this checkout:

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-grokbot.txt
# Provision SAPIN_API_KEY in the server environment (use a replacement if shared).
.venv/bin/python -m diin.grokbot
```

Open `http://127.0.0.1:8766/` for the HTML listening page. Play Default, then
Diin; download either WAV. Both use the same speaker. Diin keeps the original
text when there is no reviewed, unambiguous match. For a live smoke test:

```sh
.venv/bin/python scripts/boses_eval.py probe output/grokbot-smoke.wav
```

On the **device**, run the relay on the same host, or tunnel its loopback
port to the robot. With its speaker connected (`aplay` on Linux):

```sh
python3 -m diin.device --turn-id demo:1 "Kumusta ka na?"
```

In the bot loop, pass the **final reply and its stable turn ID** to
`GrokbotClient.speak`. A redelivered turn won't launch the player a second
time. See [device setup, remote access and failure semantics](docs/device.md).
The relay accepts `POST /speak` with `{"text":"Kumusta ka na?","mode":"diin"}`;
`default` bypasses the dictionary. `SAPIN_API_KEY` never goes into the page or
robot client. For a non-loopback bind, configure `GROKBOT_TOKEN` on both ends
and use a trusted tunnel or HTTPS.

**What actually learns:** a local dictionary remembers native-reviewed
pronunciations by meaning and context. [Inspect the corpus and record a
correction](docs/corpus-workflow.md); [run the blind listening tests](docs/boses-eval.md).
The three named Parquet files contained 119 train, 2,835 validation and 2,753
test documents. The train shard yielded 129 candidate contexts across nine
words. All 119 train documents were labeled formal; none are tone or stress
labels. No candidate was promoted automatically.

**[Hear the real Boses sample](samples/grokbot/kumusta.wav).** Long-reply chunking, a single ordered WAV, at-most-once player
launch and browser playback/download were exercised with test audio. Boses's
official public demo also synthesized “Kumusta ka na? Bukas na tayo umalis.”
Its session confirmed `halohalo/tts-fil`, `fil`, `FIL_0078`; the resulting
3.24-second WAV passed the robot client's format check. This was a plain-text
sample, not a pronunciation score. Authenticated relay synthesis,
listening on the physical Grokbot, and the native reading, stress and tone
scores are not verified here. The local SpeechT5 samples below are not evidence
for this Boses voice.

## Phonetics test (about 10 minutes)

Headphones on. This is the eight-line sheet: read Meaning, then Default, A, B, and C.

```bash
PYTHONPATH=. .venv/bin/python scripts/phonetics_server.py
```

Open the printed link on this laptop, or the same Wi-Fi link on a phone. Type your name. Leave Backend on local. The clips in `samples/phonetics/` are already rendered with Filipino `FIL_0078`, so Play does not download SpeechT5. The eight plain readings, in order, are also one file: `samples/phonetics/eight-lines.wav`. Picks append to `data/listener_results.csv`. A new Respell C that is not in that folder needs `SAPIN_API_KEY` on the server. Hearing the clips is not a passing score until someone writes the pick.

## Legacy SpeechT5 listening tester: setup (once)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

First run downloads SpeechT5 (~630 MB) and builds a speaker embedding from FSC read speech (needs network once).

## Start the listening tester (one command)

```bash
PYTHONPATH=. .venv/bin/python scripts/listening_server.py
```

The script prints two URLs:

- **On this laptop:** `http://127.0.0.1:8765/`
- **Same Wi-Fi:** `http://<your-laptop-LAN-IP>:8765/` (phones/tablets on the event Wi-Fi open this; the laptop must stay running and allow incoming connections on port **8765**)

Plain HTML in the browser talks to a local FastAPI server that loads SpeechT5 **once** and re-reads `data/lines.csv` + `config/voice.yaml` on every **Play** (no restart).

Optional Gradio UI (same backend files): `PYTHONPATH=. .venv/bin/python scripts/test_harness.py`

### Optional: hosted Sapin voice (Orpheus, stress marks)

Set `SAPIN_API_KEY` on the laptop **before** starting the server. The key stays server-side; the page only hits `/api/synthesize`.

```bash
export SAPIN_API_KEY='your-key-from-boses.sapinsapin.ai'
PYTHONPATH=. .venv/bin/python scripts/listening_server.py
```

On **hosted**, Diin uses **tuldik** from the CSV; on **local**, Diin uses **respell_a/b/c**.

## Tweak and listen (non-technical, ~30 seconds)

1. **Setup once** (command above).
2. **Open the URL** the start command prints (laptop or same Wi-Fi).
3. **Loop:** pick a line → edit respellings (or tuldik for hosted) → **Play** → **Save respell A/B/C** or log a pick. After editing the spreadsheet on disk, click **Reload lines from disk**. Change `config/voice.yaml` (speaker, `tail_pad_ms`, …) and **Play** again — no server restart.

Picks append to `data/listener_results.csv` with your name, exact respelling text, backend, and voice settings JSON.

## Generate clips (batch)

```bash
PYTHONPATH=. .venv/bin/python scripts/generate_clips.py
```

Writes `output/clips/{id}__default.wav` and `{id}__diin.wav` (uses `respell_a`) plus `index.csv`.

## Voice

- **Local (default):** SpeechT5 on CPU (`sapinsapin/speecht5_tts-fsc`). Stress via respelling (`pitó` → `pi-TO`). Settings in `config/voice.yaml`.
- **Hosted (optional):** Sapin API `halohalo/tts-fil` (Orpheus 3B Filipino, stress-trained). Stress via tuldik in the CSV.

**In-browser ONNX (not built here):** `sapinsapin/speecht5_tts-fsc-ONNX` targets Transformers.js, but a full browser pipeline still needs the HiFi-GAN vocoder, an FSC speaker x-vector, and a few hundred MB of WASM — more than a quick hackathon add-on.

See `docs/phonetics-respell.md` and `docs/audio-quality.md`.

## Verify live reload (developers)

```bash
PYTHONPATH=. python scripts/verify_live_reload.py
PYTHONPATH=. python -m unittest tests/test_listening_server.py -v
```

## Demo (event)

1. Opener: "Pito or pitó. Whistle or seven."
2. Prepared homograph line: Default, then Diin, same voice.
3. Evacuation notice "Lumikas na po" naming a real school from BetterGov Critical Facilities: flat, then fixed.
4. Live proof: judge picks or writes a sentence with a homograph from the card (galit, puno, bukas, buhay, kita: TDR words with both readings well attested); Diin marks, highlights, speaks. No team peek beforehand.
5. Dictionary loop: add one Lola's word and replay.
6. Closing pitch (verbatim):

> So, you know how AI voices read Tagalog? Kind of flat, like a foreigner reading off a card. A Lola hears that on her phone and just tunes out. It's the stress and the glottal stop. Buhay, buháy. Pito, pitó. Different words. We're not building a new model. We add the stress marks before the text hits an existing voice. Listen, same line twice. Flat... then fixed. Next, same method for Bisaya, so a kid in Cebu hears apps that sound like home.

## Limits

- Tagalog and Taglish first. Cebuano/Bisaya is the same method next, not a working feature today (one prepared clip only).
- SapinSapin PLD-trained voices are research-only (CC-BY-NC). Fine for the demo; deployment needs a license check.
- SpeechT5 voices never saw stress marks; respelling (`pi-TO`) may be inert until listeners confirm. See [docs/eval.md](docs/eval.md).
- Zero-shot small LLMs fail Tagalog stress restoration (TDR, arXiv 2610.17597). Kill test 1 decides for our model.

## Docs

- [AGENTS.md](AGENTS.md): agent map
- [docs/architecture.md](docs/architecture.md): pipeline and hosts
- [docs/design.md](docs/design.md): screens
- [docs/eval.md](docs/eval.md): kill tests
- [docs/phonetics-respell.md](docs/phonetics-respell.md): respelling conventions for the eight seed lines
- [docs/audio-quality.md](docs/audio-quality.md): raspiness and truncation fixes
- [docs/research.md](docs/research.md): verified facts on voices, TDR, BetterGov
- [docs/team-plan.md](docs/team-plan.md): 6-person split, contracts, USB downloads, timeline
- [docs/data.md](docs/data.md): datasets, licenses
- [docs/training.md](docs/training.md): stress marker, voice respelling, dictionary format
- [docs/decisions/](docs/decisions/): locked choices