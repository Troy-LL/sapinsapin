# Architecture

## Pipeline

1. Text in (Tagalog and Taglish first).
2. Dictionary check: living pronunciation entries win over the LLM.
3. LLM reads the whole sentence and picks stress per word from context (same spelling, different meaning — a word list alone cannot decide).
4. Write tuldik: pahilis (á), paiwà (à), pakupyâ (â).
5. Convert marks to the chosen voice's input form.
6. Voice speaks.

```
text → dictionary? → LLM stress → tuldik → voice adapter → SapinSapin TTS → audio
```

## Voice adapters

Checked 2026-12-05 against model cards and halohalo source — see `docs/research.md`.

| Voice | Input form | Saw stress marks in training? | Notes |
| --- | --- | --- | --- |
| Orpheus (`orpheus-3b-0.1-pretrained-char-pld-fil`) | Tuldik marks directly, **NFC** (precomposed á/à/â) | Yes — PLD marks stress on ~⅓ of words | **Primary.** halohalo `frontend_text(text, "char")`: lowercases, strips everything but letters/digits/space/`'` (commas, hyphens, periods dropped), spells out by character. GPU required; ~2.7 min/sentence on CPU. No live endpoint — Space only plays pre-rendered clips. CC-BY-NC. |
| SpeechT5 (`speecht5_tts-fsc`, PLD Space) | Respell, e.g. `ba-HAY`, `pi-TO` | No | Unchanged English char tokenizer. FSC training text is lowercase single words with no accents; PLD accents became `<unk>`. Capitals never meant stress, so respelling is likely inert. Space labels these voices "retired". Fallback probe only. |
| Backup | `facebook/mms-tts-tgl` | No | Vocab is lowercase a–z, ñ, `-`, `'` — no accented vowels. Respelling only. Not a SapinSapin model; non-commercial. |

Live SpeechT5 options: local public `speecht5_tts-fsc` (laptop CPU, or `speecht5_tts-fsc-ONNX` in browser), or halohalo Space `/synthesize` (private PLD models, free CPU, serial, ~10–20s). halohalo `serving/tts-ws` notes: unreliable stop token (split at clause boundaries), seconds of leading noise (trim per segment).

Untested: whether tuldik actually moves Orpheus. Kill test 2 decides.

## Stress model

Zero-shot small LLMs fail this task. TDR (arXiv 2610.17597) found Llama-3.1-8B and SEA-LION-8B score below the majority baseline; fine-tuned on TDR they recover ~97% of sentences. Frontier LLMs untested — kill test 1 decides.

Fallback order if the LLM misses: few-shot with TDR examples → `tdr-research-team/roberta-tgl-large-mcq-tdr-finetuned` (40 homographs) → per-homograph logistic regression on TDR.

Mark convention: TDR marks every stressed syllable (`búhay`, `bílang`). Diin follows TDR so gold data lines up.

## Hosts we call

**SapinSapin AI** ([sapinsapin.ai](https://sapinsapin.ai), Hugging Face org)

- TTS / ASR for 9 Philippine languages + Philippine English (PLD from UP Diliman DSP Lab).
- STT for the dictionary loop: `whisper-large-v3-pld-fil-norm` (org's recommended ASR) or `whisper-small-pld-fil` (faster), Cebuano versions too, via Space `/transcribe`. The `-norm` models output lowercase with no accents — stress still comes from a native speaker.

**BetterGov.PH** ([data.bettergov.ph](https://data.bettergov.ph), MCP at `data.bettergov.ph/mcp`)

- MCP: stateless JSON-RPC, no auth, 300 req/min/IP, 7 read-only tools. Returns dataset metadata and download URLs, **not rows** — app downloads the file and filters.
- Philippine Critical Facilities (dataset 26): `facilities.json`, 9 MB, 55,829 points (32,575 schools). Fields: `type, name, amenity, osm_id`, GeoJSON point. No barangay or city field — "nearby" needs coordinates.
- PH Basic Education School Master List, DepEd 2020 (dataset 41): has barangay, municipality, division. Use it to name a school in a given barangay; Critical Facilities for coordinates.
- `gov-library` rows checked are English legal text — not today's test-sentence source.

## Preservation loop

1. Elder records a word or sentence.
2. SapinSapin STT drafts spelling.
3. Native speaker confirms stress marks.
4. Entry enters the living pronunciation dictionary.
5. Diin checks the dictionary before the LLM guesses.

## Cebuano / Bisaya

Same method with a Cebuano lexicon in front of SapinSapin's Cebuano voice. Not tested. Next step, not a working feature.
