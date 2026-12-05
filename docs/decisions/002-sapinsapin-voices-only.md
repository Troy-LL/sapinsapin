# SapinSapin voices only

Status: Accepted

## Context

The build hosts SapinSapin AI. Google Cloud TTS would sound better out of the box and would hide stress failures. The demo should run on the hosts' own technology.

## Decision

We will **not** use Google Cloud TTS. We will use SapinSapin's own open voice models: SpeechT5 on CPU is the Diin voice (`speecht5_tts-fsc-ONNX`, with `speecht5_tts-fsc` as the PyTorch reference; Troy, 2026-12-05). Orpheus is an optional fallback only if SpeechT5 respelling fails kill test 2, never a demo dependency. `facebook/mms-tts-tgl` is an outside backup (Meta, CC-BY-NC), not a SapinSapin voice; use it only if every SapinSapin voice is down, under the same same-voice rule, and say so on screen.

## Consequences

- Default reading is audibly off; Diin's job is visible.
- Latency and quality limits of SapinSapin (and PLD research-only licenses) bind the demo.
- Voice adapter formats follow SapinSapin input quirks (respell vs tuldik). See `docs/architecture.md`.
