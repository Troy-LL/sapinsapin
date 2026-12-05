# Does Boses actually say the intended word?

There are three independent checks: Can Diin choose the reading in unseen text? Does one preselected spelling fix an audible mistake on the **same Boses voice**? Does the voice sound conversational? A written accent, HTTP 200, playable WAV, changed waveform, or preference for the nicer clip does not answer the second question.

`data/boses_eval/candidates.json` contains **proposals**, not native-approved gold, a pronunciation dictionary, or results. The five stress contexts include *bukas* meaning “open” and *bukas* meaning “tomorrow.” Each is rendered four ways: plain, candidate tuldik, deliberately hyphenated/capitalized, and capitals only. Everything outside the target word stays the same. The ten reading sentences are separate from these five, and the ten casual Tagalog/Taglish lines are separate again.

## 1. Set up a run offline
From the repository root (Python 3.10+):

```sh
run=scratch/boses-eval/run-01
python3 scripts/boses_eval.py prepare "$run" --primary tuldik
python3 scripts/boses_eval.py score "$run"
```

Choose **one** primary treatment (`tuldik`, `hyphen_caps`, or `caps_only`) **before hearing any clips**. Use it for all five stress cases; never pick a different winner per word or reroll a run on the same rated cases to rescue the floor. The other treatments are exploratory. Each run gets new opaque IDs, shuffled ballots and a private key. `prepare` refuses to overwrite a run. At this point all three gates are `pending` with `scores: null`.

The coordinator keeps `private/` and `render/receipt.json`. In `private/people.json`, record stable participant aliases and set `native_filipino` to `true` **only** on an actual native Filipino speaker's confirmation. No names or credentials belong in the repository.

A native reviewer checks the **original contexts, intended meanings, stress and final glottal stops** before testing; also check that the ten tone prompts are plausible casual conversation. Mark each reviewed row `yes` or `no` in the `approve` column of `private/language.csv`. Approval is of the stimulus and proposed lexical reading, **not** a claim that the experimental spelling works in Boses. Leave untouched items blank. If the reviewer disagrees, correct the source in a separate case file and start a fresh run with `--cases <file>`; never change the key, sentences, or primary treatment mid-run.

## 2. Check the reading choice (no TTS needed)
To evaluate the shipped Grokbot resolver, use its actual dictionary:

```sh
python3 scripts/boses_eval.py predict "$run" --dictionary output/grokbot/dictionary.sqlite3
```

This reads only the blind sheet, derives the lexical reading from the same
matched entry used at runtime, and writes `ABSTAIN` if no unique reading was
resolved. A fresh install with an empty dictionary abstains on all ten items.
An abstention is not a correct prediction. The command refuses to overwrite a
completed or partially filled sheet. If evaluating another system instead:

Give the system under test **only** the bare sentences and targets in `reading.csv`. Capture its predicted **lexical reading** for each target in `predicted_token` (one word, written with tuldik; not the acoustic respelling). Record `ABSTAIN` for an actual abstention and leave blank for an item not yet tested. Where the system exposes a sense/stress decision instead of a marked token, have the native reviewer transcribe that decision without correcting it. Do not copy answers from the candidate file. Keep the system/version and raw decisions with the private run.

“Unseen” is about the system under test, not the file name: keep the ten sentences out of prompts, dictionaries and tuning. If they have already been used, substitute ten genuinely held-out contexts in a copy of the case file **before** preparing the run. With native-checked gold and all ten decisions recorded, the scorer compares marked tokens (Unicode NFC, case-insensitive). Floor: **8/10**; the report lists mismatched IDs. This is a text score, never a count of audible fixes.

## 3. Render online and listen blind
On the server with `SAPIN_API_KEY` set in its environment, run:

```sh
python3 scripts/boses_eval.py probe "$run/smoke.wav"
python3 scripts/boses_eval.py render "$run"
```

`probe` preflights Boses and speaks one short line; it is a transport smoke test, not an eval score. `render` preflights once and sends all 30 texts (20 stress, 10 tone) through the same `BosesClient` — `halohalo/tts-fil`, `FIL_0078`. It records the model, voice, key fingerprint and WAV hashes, not the API key. It publishes the packet only when complete. On interruption, retry `render` with the same run and blank ballots; a completed packet cannot be overwritten. With no key, skip these two commands: no synthetic stand-in is evidence.

- **Stress listener:** supply `blind/stress.csv` and the matching `render/audio/<id>.wav` files, **not** the key, candidate spellings or receipt. Play in ballot order on the intended speaker at a consistent volume. For each clip ask: “Does the word *as pronounced* convey the stated sense in this sentence?” Mark `correct=yes` only for an audibly correct reading; use `no` for a wrong or unintelligible reading. Don't infer correctness from the surrounding words. An unheard clip stays blank.
- **Tone listeners:** two distinct native speakers work separately, without seeing each other's answers. Give each their own shuffled sheet (`blind/tone_a.csv` or `blind/tone_b.csv`) and the same ten corresponding WAVs. Ask: “Would this sound natural and casual coming from a Filipino conversational partner?” `casual=yes` or `no` for every heard clip. Don't rate how much you like the written sentence. Record the two aliases separately.

Return the filled CSVs to their original paths. Only edit answer columns; row order may change. Don't let listeners inspect `private/` before submitting answers.

## 4. Read the report and apply the right gate

```sh
python3 scripts/boses_eval.py score "$run" > "$run/report.json"
```

- **Audible improvement:** at least **3/5 wrong → right** comparing plain with the **preselected** treatment. Each other outcome is reported separately by case: right → wrong (regression), both right, and both wrong (two kinds of tie). A tie is not a fix. Exploratory counts are reported but cannot pass the gate.
- **Tone:** **both** listeners must independently rate **at least 8/10** casual. Their scores are not averaged. A missing listener or using the same alias twice leaves the gate pending.
- `pending` means evidence is missing, not zero correct. `failed` means a completely rated, eligible suite missed its floor. `invalid` means the native reviewer rejected a candidate stimulus; there is no score on that basis. A changed WAV/key or mismatched ballot is an input error, not a result. The three gates report independently.

**Live-path contract:** This harness does not install pronunciations or turn on a global transform. Keep the reply unchanged unless the particular word, context and meaning have native confirmation **and** the actual Boses rendering has native listening evidence. Keep untested, ambiguous and regressing cases plain. Even a passing primary-treatment score cannot approve other contexts, alternate spellings or voices. If the native reviewer rejects **any** intended reading on the unseen ten, do not claim open-ended live typing; use reviewed/logged examples only. A passing tone score is evidence about the tested voice/lines, not about pronunciation fixes.

For comparison, [`scripts/kill_test_voice.py`](../scripts/kill_test_voice.py) is the older SpeechT5 experiment. Its clips and scores do not transfer to Boses. The original reading and audible-fix floors are in [`docs/eval.md`](eval.md).
