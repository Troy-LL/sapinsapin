# Architecture

## Grokbot: the implemented device path

Grokbot supplies a completed Tagalog reply and a stable turn ID to
[`GrokbotClient`](../diin/device.py). The device posts only the reply text and
reading mode to [`/speak`](../diin/grokbot.py). Default passes the text through;
Diin applies only native-reviewed context matches in its local SQLite dictionary.
An unknown or conflicting meaning leaves the word untouched. There is no LLM
invocation or corpus upload in this path. The same prepared string is what
either speech backend receives.

Offline, or when Boses fails, the relay renders with the local CPU voice in
[local-tts.md](local-tts.md): a convolutional acoustic model under 100 million
parameters and a Griffin-Lim vocoder. `GROKBOT_TTS_BACKEND` selects `local` or
`boses`. Auto uses Boses only when `SAPIN_API_KEY` is set. The listening-test
SpeechT5 path is unchanged.

The [Boses adapter](../diin/voice/boses.py) sends text to the
[SapinSapin speech API](https://boses.sapinsapin.ai/quickstart) using only
`halohalo/tts-fil` / `FIL_0078`. It splits long replies at natural boundaries
within 450 characters per call, validates the completed PCM16 mono 24 kHz
segments, and joins the samples under one WAV header. Failure of any segment
fails the whole reply. Only the relay owns `SAPIN_API_KEY`. The HTML page uses
the same endpoint as the robot. The device validates the whole WAV before
launching its player; a persistent turn ledger suppresses duplicate launches.

Offline, the [corpus workflow](corpus-workflow.md) inventories the actual
Parquet shards and mines train-only contexts. Only a native-reviewed meaning
and audible rendering can enter the dictionary. The [Boses evaluation](boses-eval.md)
separates ten contextual decisions from five same-speaker stress comparisons
and two listeners' judgments of ten casual lines. No listening scores are
available yet; the service ships with no unreviewed transforms enabled.

## Research pipeline and legacy listening tester

The local model choices and experiments below describe the earlier Diin
prototype. They are not fallback backends for Grokbot.

1. Text in (Tagalog and Taglish first).
2. Dictionary check: living pronunciation entries win over the LLM.
3. LLM reads the whole sentence and picks stress per word from context (same spelling, different meaning; a word list alone cannot decide).
4. Write tuldik: pahilis (á), paiwà (à), pakupyâ (â).
5. Convert marks to the chosen voice's input form.
6. Voice speaks.

```
text → dictionary? → LLM stress → tuldik → voice adapter → SapinSapin TTS → audio
```

## Voice adapters

Checked 2026-12-05 against model cards, tokenizers, and halohalo source. Evidence: `docs/research.md`, `docs/data.md`, `docs/training.md`.

| Voice | Input form | Saw stress marks in training? | Notes |
| --- | --- | --- | --- |
| **Primary:** SpeechT5 (`speecht5_tts-fsc-ONNX` for CPU/browser, `speecht5_tts-fsc` PyTorch reference) | Strip tuldik, then respell, e.g. `bu-HAY`, `pi-TO` | No | See SpeechT5 row below. Same voice for Default and Diin. |
| Optional fallback: Orpheus (`orpheus-3b-0.1-pretrained-char-pld-fil`) | Tuldik marks directly, **NFC** (precomposed á/à/â) | Yes, PLD marks stress on ~⅓ of words | Only if SpeechT5 fails kill test 2; not a demo dependency. halohalo `frontend_text(text, "char")`: lowercases, strips everything but letters/digits/space/`'` (commas, hyphens, periods dropped), spells out by character. GPU required; ~2.7 min/sentence on CPU. No live endpoint; Space only plays pre-rendered clips. CC-BY-NC. |
| SpeechT5 (`speecht5_tts-fsc`, PLD Space) | Strip tuldik, then respell, e.g. `bu-HAY`, `pi-TO` | No | Unchanged English char tokenizer: no á/à/â/í/ó/ú/ô (has é/ê); unknown characters are dropped, so `pitó` reads as `pit`. PLD accents became `<unk>` in training. FSC text has capitals only word-initially (28 of 600 sampled transcripts) and never as stress, so respelling may be inert. Space labels the PLD voices "retired". Runs on any CPU laptop with the FSC-mean x-vector (`scripts/kill_test_voice.py`), so it is tested first. |
| Outside backup (Meta, not SapinSapin) | `facebook/mms-tts-tgl` | No | Vocab is lowercase a–z, ñ, `-`, `'`, no accented vowels. Respelling only. CC-BY-NC; same same-voice rule. |

Live SpeechT5 options: local public `speecht5_tts-fsc` (laptop CPU, or `speecht5_tts-fsc-ONNX` in browser), or halohalo Space `/synthesize` (private PLD models, free CPU, serial, ~10–20s). halohalo `serving/tts-ws` notes: unreliable stop token (split at clause boundaries), seconds of leading noise (trim per segment).

Untested: whether respelling moves SpeechT5. Kill test 2 decides; Orpheus is tried only if it fails.

## Stress model

Zero-shot small LLMs fail this task. TDR (arXiv 2610.17597) found Llama-3.1-8B and SEA-LION-8B score below the majority baseline; fine-tuned on TDR they recover ~97% of sentences. Frontier LLMs untested; kill test 1 decides.

Fallback order if the LLM misses: few-shot with TDR examples → `tdr-research-team/roberta-tgl-large-mcq-tdr-finetuned` (40 homographs) → per-homograph logistic regression on TDR.

Mark convention: TDR marks every stressed syllable (`búhay`, `bílang`); Wiktionary leaves malumay unmarked (`buhay`). Diin displays TDR style so gold data lines up. The lexicon and `changes[].stress` carry the stress class either way, and kill test 1 scores stress class per word, so both conventions score the same.

Stress method and respelling rules: [training.md](training.md). HTTP contracts between pieces: [team-plan.md](team-plan.md#contracts-freeze-at-t030).

## Hosts we call

**SapinSapin AI** ([sapinsapin.ai](https://sapinsapin.ai), Hugging Face org)

- TTS / ASR for 9 Philippine languages + Philippine English (PLD from UP Diliman DSP Lab).
- STT for the dictionary loop: `whisper-large-v3-pld-fil-norm` (org's recommended ASR) or `whisper-small-pld-fil` (faster), Cebuano versions too, via Space `/transcribe`. Both output lowercase with no accents, so stress still comes from a native speaker.

**BetterGov.PH** ([data.bettergov.ph](https://data.bettergov.ph), MCP at `data.bettergov.ph/mcp`)

- MCP: stateless JSON-RPC, no auth, 300 req/min/IP, 7 read-only tools. Returns dataset metadata and download URLs, **not rows**; the app downloads the file and filters.
- Philippine Critical Facilities (dataset 26): `facilities.json`, 9 MB, 55,829 points (32,575 schools). Fields: `type, name, amenity, osm_id`, GeoJSON point. No barangay or city field, so "nearby" needs coordinates. Place names also stress-test the pipeline.
- PH Basic Education School Master List, DepEd 2020 (dataset 41): has barangay, municipality, division. Use it to name a school in a given barangay; Critical Facilities for coordinates.
- `gov-library` rows checked are English legal text, not today's test-sentence source.

## Preservation loop

1. Elder records a word or sentence.
2. SapinSapin STT drafts spelling.
3. Native speaker confirms stress marks.
4. Entry enters the living pronunciation dictionary.
5. Diin checks the dictionary before the LLM guesses.

## Cebuano / Bisaya

Same method with a Cebuano lexicon in front of SapinSapin's Cebuano voice. Not tested. Next step, not a working feature.
