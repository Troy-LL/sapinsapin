# Eval

Kill tests for the first 30 minutes. Fail a floor → drop or narrow the idea as stated.

## 1. Stress accuracy

- **Probe:** 10 unseen homograph sentences.
- **Gold:** A native speaker writes the correct marks first.
- **Floor:** LLM must get **8 of 10**, or drop the idea.
- **Follow-on:** If the native speaker rejects any AI stress mark in those 10, cut live typing and demo from logged runs only (see kill test 3).

## 2. Audible fix

- **Probe:** Blind Filipino listener hears 5 stress pairs.
- **Rule:** Same SapinSapin voice for default and Diin.
- **Floor:** Default must miss at least **3** that Diin fixes, or drop the idea.
- Decides whether respelling / tuldik actually moves the voice.
- **Clips:** `python scripts/kill_test_voice.py` writes Default, `pi-TO`, and `piTO` variants for 5 pairs from `speecht5_tts-fsc` (CPU). Shuffle and rename before the listener hears them.

## 3. Live typing rule

- If kill test 1's native speaker rejects any AI stress mark in the 10-sentence set, cut live typing.
- Demo from logged runs only.

## Artifact shape (when code exists)

Gold command, write path, and dated scores land under `evals/` once the harness exists. Prompt text lives in `prompts/`.
