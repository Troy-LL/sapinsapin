# Diin

Diin adds the right stress marks to Filipino text before it reaches an existing voice, so the same voice stops reading our words like a foreigner reading off a card.

Lane: Our languages. Build event with SapinSapin AI, BetterGov.PH, and The Philippine AI Report, December 5, 2026.

## Who it is for

- A Lola who stops listening when a phone butchers her language.
- Her grandkid in Cebu, whose apps only sound right in English.

Stress changes meaning: *buhay* (life) vs *buháy* (alive); *pito* (whistle) vs *pitó* (seven); *batà* (child) vs *batá* (endure).

## Setup (once)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

First run downloads SpeechT5 (~630 MB) and builds a speaker embedding from FSC read speech (needs network once).

### Optional: hosted Sapin voice (Orpheus, stress marks)

The listening harness can call SapinSapin's preview API (`halohalo/tts-fil`, 24 kHz). The API key never goes to the browser: the Python server proxies `POST https://api.nyolab.ai/v1/audio/speech`.

```bash
export SAPIN_API_KEY='your-key-from-boses.sapinsapin.ai'
PYTHONPATH=. .venv/bin/python scripts/test_harness.py
```

Without `SAPIN_API_KEY`, only **local** SpeechT5 is offered. On **hosted**, Diin sends **tuldik** text (e.g. `Pitó`); on **local**, Diin uses **respellings** from `data/lines.csv`. Pick backend and `FIL_*` voice in the tester page; picks log `backend` and `hosted_voice`.

## Tweak and listen (non-technical, ~30 seconds)

1. **Setup once:** `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
2. **Start the tester page:** `PYTHONPATH=. .venv/bin/python scripts/test_harness.py` and open the URL shown (usually `http://127.0.0.1:7860`).
3. **Loop:** pick **local** or **hosted** backend, edit respellings (local) or tuldik (hosted), hit **Play**. Edit `data/lines.csv` or `config/voice.yaml` and play again — no restart. Use **Reload lines from disk** after spreadsheet saves.

Picks go to `data/listener_results.csv` with the exact respelling text and voice settings used. **Save respell A/B/C to lines.csv** writes your edits back to the spreadsheet file.

## Generate clips (batch)

`data/lines.csv` + `config/voice.yaml` are the only inputs:

```bash
PYTHONPATH=. .venv/bin/python scripts/generate_clips.py
```

Writes `output/clips/{id}__default.wav` and `{id}__diin.wav` (uses `respell_a`) plus `index.csv`.

## Voice

- **Local (default):** SpeechT5 on CPU (`sapinsapin/speecht5_tts-fsc`). Stress via respelling (`pitó` → `pi-TO`). Settings in `config/voice.yaml`.
- **Hosted (optional):** Sapin API `halohalo/tts-fil` (Orpheus 3B Filipino, stress-trained). Stress via tuldik in the CSV. Preview API; errors surface in the harness status line.

See `docs/phonetics-respell.md` and `docs/audio-quality.md`.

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
- [docs/data.md](docs/data.md): datasets, lexicons, licenses
- [docs/training.md](docs/training.md): stress marker, voice respelling, dictionary format
- [docs/decisions/](docs/decisions/): locked choices