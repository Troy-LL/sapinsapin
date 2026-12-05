# SapinSapin voices only

Status: Accepted

## Context

The build hosts SapinSapin AI. Google Cloud TTS would sound better out of the box and would hide stress failures. The demo should run on the hosts' own technology.

## Decision

We will **not** use Google Cloud TTS. We will use SapinSapin's own open voice models (SpeechT5 public/PLD Space, Orpheus as stretch, `facebook/mms-tts-tgl` as backup under the same same-voice rule).

## Consequences

- Default reading is audibly off; Diin's job is visible.
- Latency and quality limits of SapinSapin (and PLD research-only licenses) bind the demo.
- Voice adapter formats follow SapinSapin input quirks (respell vs tuldik) — see `docs/architecture.md`.
