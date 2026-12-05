# Local Grokbot voice

The relay can synthesize a 24 kHz mono PCM16 WAV on CPU with no API key. The
learned piece is one acoustic model. Griffin-Lim turns its mel spectrogram into
a waveform and has no weights of its own.

This is a real trained model. It is not an intelligible Tagalog voice. The
check below says so with the numbers we measured.

## What runs

`POST /speak` is unchanged: `{"text", "mode"}`. `mode=diin` still runs
`diin.pronunciation.prepare` and the backend receives that string. `mode=default`
sends the original text.

| `GROKBOT_TTS_BACKEND` | Behavior |
| --- | --- |
| unset or `auto` | Boses when `SAPIN_API_KEY` is set, otherwise local |
| `local` | Local only |
| `boses` | Boses, then local if the key is missing or the call fails |

The response headers `X-Grokbot-Backend` and `X-Grokbot-Fallback` say which
path produced the WAV. `python -m diin.grokbot --backend local` pins it.

Text is normalized (numbers, `'y` / `'t`) and phonemized by rules in
`diin/voice/tagalog_text.py`. `ng` is one velar, unmarked words take penultimate
stress, and tuldik or a fully capitalized hyphen syllable overrides that.
Taglish is read with Filipino letter rules, not an English dictionary.
The acoustic net predicts an 80-bin log10 mel at 16 kHz (hop 256, Hann 1024,
Slaney 80–7600 Hz). Griffin-Lim runs 24 iterations. The waveform is resampled
to 24 kHz and peak-normalized to 0.9.

ONNX Runtime is forced onto `CPUExecutionProvider`.

## Weights

Counted from ONNX initializers after export (`diin.voice.local.onnx_parameter_count`):

| File | Bytes | Parameters |
| --- | --- | --- |
| `voices/grokbot-tl/encoder.onnx` | 11,106,395 | (with the decoder) |
| `voices/grokbot-tl/decoder.onnx` | 10,399,856 | |
| **Total learned** | **21,506,251** | **5,365,409** |

PyTorch `numel()` on the same checkpoint is also 5,365,409. Griffin-Lim adds
zero. 5,365,409 is under 100 million.

The net is 256 channels, 6 dilated residual conv blocks in the encoder and
again in the decoder, a duration head, and a mel post-net. Frame position is
added after phoneme expansion so a repeated phoneme vector is not constant.
Norm is per-frame LayerNorm.

## Data and license

Training audio is Google FLEURS, config `fil_ph`, Hugging Face snapshot
`70bb2e84b976b7e960aa89f1c648e09c59f894dd`. The dataset card license is
`cc-by-4.0`. The weights in this repo are released under CC-BY-4.0.
Attribute Conneau et al., FLEURS, Google (`voices/grokbot-tl/ATTRIBUTION.txt`).

The train TSV has 1,884 rows. 205 are labeled MALE and were not used. Of the
female rows, 181 were longer than 20 seconds after silence trim and 5 were
too short to align, leaving 1,493 clips. A seeded holdout of 40 of those is
validation. The fit used 1,453 clips.

Mel-frame hours, including STFT center padding, are 4.857 train and 0.137
validation. The untrimmed duration of the 1,493 kept files, before the holdout,
was 5.839 hours.

The official dev TSV in this snapshot is 418/418 MALE, so it is not the
validation set for this female pool.

Durations are proportional to phoneme weights (stressed vowels longest, then
vowels, then consonants, pauses longer than a consonant). An EM pass that
re-aligned frames to phoneme-mean spectra was discarded: it put hundreds of
frames on one phoneme and one frame on the rest.

FLEURS text is mostly unaccented. Stress in training is the penultimate
default, not a mark from the recording. Diin can still change the phoneme
ids (`pito` vs `pitó`). The two shipped WAVs are not byte-identical. That does
not mean a listener hears the stress.

We did not train on `facebook/mms-tts-tgl` (CC-BY-NC-4.0) or on
`IhorShevchuk/piper-voice-tl-filipino` (CC-BY-NC-SA-4.0). The Piper card says
its Indonesian base checkpoint is NC-SA. We did not train on
`Ridhesh34/filipino-tts-10k`.

## The run that produced these files

Final checkpoint: step 6000 of AdamW (lr 3e-4, betas 0.9/0.98, weight decay
1e-6, clip 1.0, 100-step warmup), batch size 8, seed 30462. Each step is a
random run of whole phonemes up to 240 mel frames.

Machine: Intel Xeon, 4 cores, no GPU. Wall time 1077.5 seconds.
Device string recorded by the script: `cpu`.

Losses at step 6000: train mel L1 0.527, validation-crop mel L1 0.724.
The lowest validation-crop score during the run was 0.590 at step 1500.
Validation is 12 random crops, so that minimum is noisy. Export used the
final step.

On one training utterance, predicted duration mean was 4.81 frames against a
target mean of 6.51, correlation 0.87.

Earlier attempts that are **not** the exported weights: a 10,000-step run whose
GroupNorm depended on crop length, so full sentences got durations near 2
frames; and an 8,000-step run before LayerNorm. Those checkpoints were not
exported.

## Measured audio

Samples, from the exported ONNX graphs:

- `samples/local-tts/kumusta.wav`
- `samples/local-tts/umaga.wav`
- `samples/local-tts/bukas.wav`
- `samples/local-tts/pito.wav`
- `samples/local-tts/pito-stress.wav`
- `samples/local-tts/buhay.wav`

Latency, five calls after one warmup, ONNX Runtime CPU, this VM (not the
Windows laptop), text `Magandang umaga po. Kumusta ka na?`:

| | |
| --- | --- |
| Median synthesis | 0.136 s |
| Audio length | 3.168 s |
| Median real-time factor | 0.043 |
| WAV | 24 kHz, mono, 16-bit |

Real-time factor is synthesis time divided by audio length. 0.043 is faster
than real time on this 4-core VM.

Intelligibility, faster-whisper `small` int8, language `tl`, 2026-12-05T12:02:08Z.
Mean character error rate **1.099**. Hypotheses were empty or the stock
hallucination `thank you for watching!`. The model does not pass a Tagalog
round trip.

| Clip | Reference | Hypothesis | CER |
| --- | --- | --- | --- |
| kumusta | kumusta ka na | thank you for watching! | 1.385 |
| umaga | magandang umaga po | thank you for watching! | 1.056 |
| bukas | bukas na tayo umalis | (empty) | 1.000 |
| pito | pito ang anak nila | thank you for watching! | 1.056 |
| buhay | ang buhay ay mahalaga | (empty) | 1.000 |

`SAPIN_API_KEY` was not set, so there is no Boses comparison.

A separate check, not part of the five-line table: Griffin-Lim and SpeechT5
HiFi-GAN (`microsoft/speecht5_hifigan`, MIT, 12,656,257 parameters) can both
vocode a **real** FLEURS log-mel into something Whisper-small partially reads.
The same vocoders on this model's predicted mel do not. The gap is the
predicted mel, not Griffin-Lim alone. HiFi-GAN is not shipped.

## Why this shape

Piper/VITS and MMS-TTS are the usual small CPU voices. Training a VITS from
scratch was not a fit for a 4-core CPU run, and the published Filipino
checkpoints we found are non-commercial. A supervised mel model with
proportional durations can finish on CPU. It also makes the failure visible:
durations correlate with the targets, and the spectrogram is still too blurred
for Whisper.

## Train again

GPU or CPU. Colab: `notebooks/train_local_voice.ipynb`.

```sh
pip install torch --index-url https://download.pytorch.org/whl/cpu   # skip on a CUDA machine
pip install -r requirements-train.txt
PYTHONPATH=. python scripts/train_local_voice.py prepare
PYTHONPATH=. python scripts/train_local_voice.py train --steps 20000 --device auto
PYTHONPATH=. python scripts/train_local_voice.py export
PYTHONPATH=. python scripts/train_local_voice.py samples
PYTHONPATH=. python scripts/train_local_voice.py eval
```

`prepare` downloads FLEURS `fil_ph` from Hugging Face. More steps on a GPU are
the same script. They are not the run described above.

## Windows 10, CPU only

The machine this was aimed at is a Lenovo Yoga Slim 7 Pro (AMD, no NVIDIA GPU).
These commands were not run on that laptop. RTF above is from the Linux VM.

From the repo root, in PowerShell or `cmd`:

```bat
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-grokbot.txt
set GROKBOT_TTS_BACKEND=local
.venv\Scripts\python -m diin.grokbot --backend local
```

No API key. ONNX Runtime's default Windows wheel is CPU. Then:

```bat
.venv\Scripts\python -m diin.device --turn-id demo:1 "Kumusta ka na?"
```

The device client still requires 24 kHz mono PCM16. The relay's local path
returns that format.

## Limits

- Not intelligible on the Whisper-small check above.
- Many female speakers are averaged. There is no speaker id in the TSV we used.
- Penultimate stress is a writing rule. It will be wrong for ultima-stressed words
  until Diin marks them, and the audio may still not move.
- Final glottal is a `q` phoneme. Clips with no glottal in the text do not teach it.
- Numbers are Filipino cardinals (`21` becomes `dalawamput isa`). Digit readings
  in the FLEURS audio may not match that expansion.
- `ng` is always the velar, including English `-ing`.
