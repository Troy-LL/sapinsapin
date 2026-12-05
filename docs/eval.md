# Eval

Kill tests for the first 30 minutes. Fail a floor → drop or narrow the idea as stated.

## 1. Stress accuracy

- **Probe:** 10 unseen homograph sentences, sampled from the TDR test benchmark (`data/benchmark.jsonl` in github.com/thelionlies/tdr-evals, field `bare_sentence`). Prefer TDR's workable homographs so both variants appear. The native speaker may swap in their own sentences for words TDR lacks (`pito`, `aso`, `batà`).
- **Gold:** TDR's `sentence` field, checked by a native speaker before the run. Speaker's call wins on disagreement.
- **Prior:** zero-shot Llama-3.1-8B and SEA-LION-8B score below TDR's majority baseline (arXiv 2610.17597). Frontier LLMs untested. Before dropping, try the fallbacks in `docs/architecture.md` (Stress model).
- **Floor:** LLM must get **8 of 10**, or drop the idea.
- **Follow-on:** If the native speaker rejects any AI stress mark in those 10, cut live typing and demo from logged runs only (see kill test 3).

## 2. Audible fix

- **Probe:** Blind Filipino listener hears 5 stress pairs.
- **Rule:** Same SapinSapin voice for default and Diin.
- **Voices:** run both arms; each arm compares Default and Diin within one voice.
  - **Arm A, SpeechT5 respelling (any CPU laptop, T+0:05):** `python scripts/kill_test_voice.py` writes Default, `pi-TO`, and `piTO` variants for 5 pairs from `speecht5_tts-fsc` with the FSC-mean x-vector, about 0.3 s per clip. Prior: likely inert (English tokenizer; training text never used capitals for stress; see `docs/research.md`), but it is the cheapest test.
  - **Arm B, Orpheus tuldik (GPU laptop only):** `orpheus-3b-0.1-pretrained-char-pld-fil`, Default = unmarked text, Diin = NFC tuldik, same speaker label. The only SapinSapin voice trained on stress-marked text. ~2.7 min/sentence on CPU, so 10 clips without a GPU take about 27 min; skip the arm if no GPU.
- **Prior:** TDR's check on MOSS-TTS (not SapinSapin) cut homograph mispronunciation from 35.7% to 12.4% with restored marks.
- **Floor:** in at least one arm, Default must miss at least **3** that Diin fixes, or drop the idea. The demo uses the passing arm's voice for both buttons.
- Decides whether respelling or tuldik actually moves the voice.
- Shuffle and rename clips before the listener hears them.

## 3. Live typing rule

- If kill test 1's native speaker rejects any AI stress mark in the 10-sentence set, cut live typing.
- Demo from logged runs only.

## Artifact shape (when code exists)

Gold command, write path, and dated scores land under `evals/` once the harness exists. Prompt text lives in `prompts/`.
