# Grokbot can speak from a small local CPU model

Status: Accepted

## Context

The relay in `diin/grokbot.py` could only call hosted Boses `halohalo/tts-fil`
(FIL_0078). That needs an API key and a network. The listening-test choice in
[002](002-sapinsapin-voices-only.md) still stands for that demo: SpeechT5 on
CPU, Orpheus only as a fallback, no Google Cloud TTS. This decision is only
about the Grokbot relay's offline path.

A community Piper Filipino voice exists (`IhorShevchuk/piper-voice-tl-filipino`)
and `facebook/mms-tts-tgl` speaks Tagalog. Both are CC-BY-NC. The Piper voice is
NC-SA because its Indonesian base checkpoint is NC-SA, even though one of its
datasets is CC-BY. Those weights are the wrong default if the voice may be used
commercially.

## Decision

The relay's offline backend is a convolutional acoustic model trained in this
repo on the female clips of Google FLEURS `fil_ph` (CC-BY-4.0), exported to
ONNX, and inverted with Griffin-Lim. Learned parameter count is 5,365,409.
Boses remains available when `SAPIN_API_KEY` is set. Diin still prepares the
text before either backend.

## Consequences

- The claim "a sub-100M local model" is true of the shipped ONNX weights. It is
  not a claim that the voice is intelligible. The measured Whisper-small CER is
  about 1.10. See [local-tts.md](../local-tts.md).
- FLEURS attribution is required (CC-BY-4.0). See `voices/grokbot-tl/ATTRIBUTION.txt`.
- Unmarked words are phonemized as penultimate stress. FLEURS text rarely has
  tuldik, so stress is an orthographic default, not a label from the recording.
- The listening tester is still SpeechT5. This model is not a SapinSapin voice.
