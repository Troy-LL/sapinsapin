# Training and phonetics

Today: no model training. We pick stress from a lexicon plus an LLM, and respell for the voice. After the event: fine-tune a small picker and, with a license, the voice. Sources in [data.md](data.md).

## 1. Stress marker

| Approach | Today | Why |
| --- | --- | --- |
| Lexicon lookup + rules | Yes, first pass | Wiktionary gives real candidate forms with glosses. A word with one stress spelling needs no model. |
| LLM picks among lexicon candidates | Yes, for homographs | Context decides `buhay`/`buháy`. Constrained choice cannot invent a form. |
| LLM free marking (no candidates) | Fallback only, flagged | TDR found zero-shot 8B models below the majority baseline on homograph choice. Frontier models untested there; kill test 1 measures ours. |
| TDR RoBERTa MCQ on CPU | Backup picker | Released, CC BY-SA 4.0, 436 MB. Covers only TDR's 40 homographs. |
| Fine-tune a small model | After the event | TDR: fine-tuned models reach 0.80 to 0.84 macro-F1. Needs labeled sentences per homograph. |

### Today's algorithm

1. Tokenize; lowercase for lookup; keep original casing for output.
2. Living dictionary hit (native-confirmed) wins. Stop.
3. Wiktionary lookup gives the candidate set (unmarked form counts as a candidate: unmarked = malumay, penultimate stress, no glottal).
4. One candidate: write it.
5. Two or more: send the sentence, the target index, and each candidate with its gloss to the LLM. It answers one candidate string. Reject anything outside the set.
6. Not in lexicon: leave unmarked and log it.

Prompt shape (lives in `prompts/`): system rule "answer with exactly one candidate"; 3 to 5 few-shot items written by our native speaker, or drawn from the TDR train pool for research use; then the item. Example item:

```
Sentence: Pito ang anak nila.
Word: Pito (index 0)
Candidates: pito = whistle (device) | pitó = seven
Answer:
```

Limits: Wiktionary lists roots. Affixed forms (`nabuhay`, `kabataan`) miss lookup today and stay unmarked.

## 2. Voice side

### SpeechT5 (`sapinsapin/speecht5_tts-fsc`, MIT, CPU)

- Our check: vocab (81 tokens) includes ASCII letters in both cases, `é ê æ œ`, and `! " ' ( ) , - . / : ; ? [ ] { }`. `á à â í ó ú ô` become `<unk>` and are dropped. `pitó` is read as `pit`, `buháy` as `buhy`.
- Rule: the adapter strips every tuldik before SpeechT5, then respells only words Diin changed.
- Respelling: syllables joined by `-`, stressed syllable in capitals: `pitó` → `pi-TO`, `buháy` → `bu-HAY`, `asó` → `a-SO`. Syllables come from Wiktionary `hyphenations`.
- Second format to test: capitals only (`piTO`). `scripts/kill_test_voice.py` writes both.
- Glottal stop (`batà`, `punô`): no form chosen yet. FSC transcripts carry no glottal marks, so any symbol is a guess. Kill test 2 can add a variant (trailing `'` or `-`) if the first two formats move stress.
- Speaker: the mean x-vector of FSC read clips (how halohalo made the card samples). PLD x-vectors from halohalo made the same model stop early in our test.
- Our run (CPU, 4 cores): about 0.3 s per short sentence. Whisper round-trip of short 4 to 5 word lines is often partial; the card's 6-word sample line round-trips exactly. Nobody has listened for stress yet.

### Orpheus (`orpheus-3b-0.1-pretrained-char-pld-fil`, CC-BY-NC, GPU)

- Pass tuldik through. The char frontend lowercases, drops punctuation except `'`, keeps accented letters.
- Needs the halohalo prompt framing (`frontend_text(text, "char")`, SNAC decode). Base weights are 6.63 GB in bf16, so only the GPU laptop tries it.
- Stretch only. Same-voice rule applies: Default and Diin both on Orpheus.

### Fine-tuning SpeechT5 on stress-annotated text

Out of scope today. After the event it is feasible:

- Data: audio whose transcripts carry stress. PLD transcripts mark stress (Cebuano confirmed, Filipino share unverified). FSC has none.
- Text form: either convert PLD tuldik to our respelling, or add `á à â í ó ú` tokens to the char tokenizer and resize embeddings.
- Compute reference: [`Splintir/speecht5_tts-pld-ceb-v2`](https://huggingface.co/Splintir/speecht5_tts-pld-ceb-v2) continued SpeechT5 on 14,007 PLD clips (19 h), 4,000 steps, fp32, on one free Colab T4 in about 3 h. `speecht5_tts-fsc` itself is 1,000 steps on 1,867 clips.
- Blocker: PLD is research-only, so a model trained on it is too.

## 3. Pronunciation dictionary

One TSV, `data/lexicon/diin.tsv`, UTF-8, one row per pronunciation:

| Column | Example | Meaning |
| --- | --- | --- |
| `word` | `pito` | Unmarked lookup key, lowercase |
| `marked` | `pitó` | Written form with tuldik |
| `syllables` | `pi.to` | Dot-separated |
| `stress` | `final` | `penult` or `final` |
| `glottal` | `0` | `1` if final glottal stop |
| `class` | `mabilis` | `malumay`, `mabilis`, `malumi`, `maragsa` |
| `gloss` | `seven` | Short meaning, English or Filipino |
| `lang` | `tl` | `tl` or `ceb` |
| `source` | `wiktionary` | `wiktionary`, `native:<name>`, `elder:<id>` |
| `audio` | | Optional path to the elder clip |

Classes map to marks: malumay none, mabilis `á`, malumi `à` (penult + glottal), maragsa `â` (final + glottal).

Rows with `native:` or `elder:` source override `wiktionary` rows for the same `word` and `marked`.

### Correction and elder loop

1. Elder records a word or sentence.
2. `whisper-small-pld-fil` (or `-ceb`) drafts spelling. It outputs lowercase without accents, so it never supplies stress.
3. A native speaker picks or writes `marked`, `class`, `gloss`.
4. Row appended with `source=elder:<id>` and the clip path.
5. Next run, the dictionary wins over the LLM.

Every native correction to an AI mark is also logged as a labeled example. After the event those rows become training and few-shot data.

## 4. Eval tie-in ([eval.md](eval.md))

- Kill test 1 (stress, floor 8 of 10): the native speaker writes 10 unseen homograph sentences and gold marks before the stress owner sees them. Run steps 1 to 6 above. Optional offline pre-check on TDR benchmark items, which does not replace the native gold.
- Kill test 2 (audible fix, Default must miss at least 3 that Diin fixes): `scripts/kill_test_voice.py` writes Default and Diin clips for 5 pairs from the same voice. A blind Filipino listener picks the meaning heard.
- Results land in `evals/` with date, input, marks, and scores.

## After the event

1. Grow `diin.tsv` from native corrections and elder sessions.
2. Fine-tune the RoBERTa-Tagalog MCQ picker on TDR plus our rows, beyond TDR's 40 homographs.
3. Ask UP-DSP about PLD terms, then fine-tune SpeechT5 with stress-bearing text.
4. Cebuano: kaikki Cebuano lexicon, `whisper-small-pld-ceb`, a Cebuano SpeechT5.
