# Architecture

## Pipeline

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

| Voice | Input form | Notes |
| --- | --- | --- |
| SpeechT5 (`speecht5_tts-fsc`, PLD Space) | Strip tuldik, then respell, e.g. `bu-HAY`, `pi-TO`; commas for pauses | Vocab has no á/à/â/í/ó/ú/ô (has é/ê); unknown characters are dropped, so `pitó` reads as `pit`. Has capitals, hyphens, commas. Private PLD SpeechT5 (Space) assumed same, unchecked. |
| Orpheus (`orpheus-3b-0.1-pretrained-char-pld-fil`) | Pass tuldik marks directly | Keeps accents; strips commas/hyphens. Stretch: needs GPU + halohalo code. CC-BY-NC. |
| Outside backup (Meta, not SapinSapin) | `facebook/mms-tts-tgl` | CC-BY-NC; same same-voice rule. |

Live SpeechT5 options: local public `speecht5_tts-fsc` (laptop CPU), or halohalo Space `/synthesize` (private PLD models, free CPU, serial, ~10–20s).

Untested: whether either format actually moves the voice. Kill test 2 decides.

Stress method and respelling rules: [training.md](training.md). HTTP contracts between pieces: [team-plan.md](team-plan.md#contracts-freeze-at-t030).

## Hosts we call

**SapinSapin AI** ([sapinsapin.ai](https://sapinsapin.ai), Hugging Face org)

- TTS / ASR for 9 Philippine languages + Philippine English (PLD from UP Diliman DSP Lab).
- STT for the dictionary loop: `whisper-small-pld-fil` (and Cebuano) via Space `/transcribe`. ASR drafts spelling; best models strip accents, so stress still comes from a native speaker.

**BetterGov.PH** ([data.bettergov.ph](https://data.bettergov.ph), MCP at `data.bettergov.ph/mcp`)

- Philippine Critical Facilities (hospitals, schools, fire, police from UP WebGIS). Flood scene names a real nearby school; place names stress-test the pipeline.
- `gov-library` rows checked are English legal text, not today's test-sentence source.

## Preservation loop

1. Elder records a word or sentence.
2. SapinSapin STT drafts spelling.
3. Native speaker confirms stress marks.
4. Entry enters the living pronunciation dictionary.
5. Diin checks the dictionary before the LLM guesses.

## Cebuano / Bisaya

Same method with a Cebuano lexicon in front of SapinSapin's Cebuano voice. Not tested. Next step, not a working feature.
