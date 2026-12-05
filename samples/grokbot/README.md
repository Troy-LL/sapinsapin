# Boses transport sample

`kumusta.wav` is the unmodified speech for **“Kumusta ka na? Bukas na tayo umalis.”**
It was generated once with [SapinSapin Boses](https://boses.sapinsapin.ai/)
using the ordinary public demo, not the authenticated Grokbot relay. The
session reported model `halohalo/tts-fil`, language `fil`, speaker `FIL_0078`
and a completed `audio_end`. Only the audio framing was changed: the original
24 kHz mono PCM16 samples were wrapped in a WAV container.

77,824 samples; SHA-256 `a8727ec047ff236741f4929dd67dc2696ac74dda796feb985d0d27225fa4257d`.
This is a playback fixture, not evidence that a native listener approved a
pronunciation. The relay never substitutes this recording for a user's reply.

Verification in the development VM: a loopback relay injected with this fixture
passed the bytes unchanged to the device client. A real `ffplay` process with
SDL's dummy output launched after 26.1 ms; redelivering the same turn did not
launch it again. That observation excludes live synthesis and physical-speaker
latency.
