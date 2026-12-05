# Audio quality (SpeechT5 baseline vs pipeline)

Measured on the eight lines in `data/lines.csv`, 2026-12-05, CPU, `sapinsapin/speecht5_tts-fsc`.

## What Troy heard on the old baseline

Raspy voice, clips feel short (about 0.96 to 1.95 s on full sentences). Matches the uploaded baseline run (mean x-vector, `maxlenratio=12`, no edge trim).

## Changes in `diin/voice/synth.py`

| Change | Why |
| --- | --- |
| Single-speaker x-vector (default) | Mean of 16 FSC speakers smears timbre. On `Lumikas na po…`, mean embedding peaked at **0.752**; single-speaker **0.357** at similar length. |
| `maxlenratio=20` (was 12) | More headroom before early stop (halohalo documents unreliable stop token). |
| Trim leading hiss only (`trim_leading_only: true`) | Full trim cut `Maraming a-SO…` at a quiet gap after `a-SO`, dropping `sa kusina` (~0.84 s vs ~2 s raw). |
| 15 ms fade, 180 ms tail pad, peak limit 0.92 | Softer onsets, no abrupt file end, less clipping. |

Reproduce baseline: `PYTHONPATH=. python scripts/generate_clips.py --out … --xvector mean --raw`.

## Before / after (Default variant only)

Wavs under `samples/audio_quality/baseline/` vs `samples/audio_quality/improved/`.

| id | baseline s | improved s | baseline peak | improved peak |
| --- | --- | --- | --- | --- |
| pito_seven | 1.12 | 1.52 | 0.310 | 0.406 |
| buhay_alive | 1.12 | 1.52 | 0.814 | 0.438 |
| aso_smoke | 1.70 | 2.11 | 0.445 | 0.308 |
| puno_full | 0.99 | 1.24 | 0.295 | 0.388 |
| baka_maybe | 1.31 | 1.94 | 0.893 | 0.516 |
| magandang_umaga | 0.90 | 1.92 | 0.310 | 0.375 |
| lumikas_na | 2.05 | 2.38 | 0.620 | 0.401 |
| salamat_po | 1.76 | 1.98 | 0.484 | 0.382 |

Median default duration rose from **1.31 s** to **1.94 s**. Max peak on default clips fell from **0.893** to **0.516** (`baka_maybe`).

ONNX is not wired in this PR; PyTorch only.

## Default listening setup (2026-12-05)

- `config/voice.yaml`: `active_speaker: spk_42` (not `mean_16`).
- Bundled x-vectors under `data/speakers/` (from `data/speakers/refs/*.wav`) so Play works without hammering datasets-server.
- Slightly stronger trim: `trim_threshold: 0.10`, `peak_limit: 0.88`, `tail_pad_ms: 200`.

Refresh embeddings after rate limits clear: `PYTHONPATH=. python scripts/bundle_speakers.py`.