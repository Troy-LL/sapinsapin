# From local Filipino text to a reviewed Boses pronunciation

Corpus examples are **review leads**, not pronunciation labels. The app starts with no active overrides. Neither installing the corpus tools nor building a queue changes the voice. Only a native Filipino review of the meaning in context **and** the actual Boses audio can activate an entry.

## 1. Inventory the local snapshot
Run the commands from the repository root. Only the offline corpus commands need `python3 -m pip install -r requirements-corpus.txt`. The dictionary, review CLI and `prepare` helper do not need PyArrow.

```sh
# Point to the local directory above train/, validation/ and test/.
ROOT=/tmp/grokbot-corpus/data
OUT=output/grokbot
python3 -m scripts.corpus_workflow inventory --root "$ROOT" --out "$OUT/inventory.json"
```

The JSON manifest records each shard’s relative path, split, byte size, row count, schema and SHA-256 of the **actual file**. It also counts language guesses, buckets, registers and contamination verdicts separately for each split. Discovery is recursive; unrelated or ambiguous split directories are not silently treated as training data. The manifest describes the files present, not the size or completeness of a remote dataset.

## 2. Make a private train-only queue

```sh
python3 -m scripts.corpus_workflow extract --root "$ROOT" \
  --out "$OUT/train-candidates.jsonl" --words buhay puno pito baka bukas --per-word 20
python3 -m scripts.review_pronunciation queue --queue "$OUT/train-candidates.jsonl" --limit 3
```

Each JSON line holds an unmarked target, a short contiguous excerpt with the original wording, a stable candidate ID and `status: needs_native_review`. It retains the training document ID and supplied text hash, source name/type/URL, license, redistribution and train-only flags, language/register metadata, upstream `lineage_source_*` identifiers, shard SHA-256 and zero-based row. A missing URL stays missing; it is not guessed. Keep the queue, manifest and dictionary local (the suggested `output/` directory is ignored). A candidate and its source flags do not grant rights to publish text.

Selection rules:
- Use **only train** rows with `language_guess == "tl"` and `language_bucket` equal to `filipino_casual` or `filipino_formal`. Take casual leads first, then formal up to the per-word cap; report actual counts even when a bucket has no examples.
- Skip train-only material (this project does not train), flagged upstream overlap and known upstream validation/dev/test rows. A null upstream contamination flag means *unreported*, not clean; run the local holdout checks either way.
- Read the local validation and test shards **only for exclusion**. Exclude overlapping document IDs, text hashes (including a recomputed case/spacing/punctuation-normalized hash), source URLs and upstream row identities/hashes. Also exclude matching normalized target windows when either the train or held-out excerpt contains the other.
- Deduplicate documents and target windows across the train shards. A shared URL can conservatively exclude different documents. The check is for exact normalized overlap within the supplied snapshot, not paraphrases or unseen shards. No validation/test text is written to the queue.

## 3. Record a listening decision

A native reviewer chooses the intended sense and a contiguous phrase that distinguishes it, identifies the syllables and stress (numbered from 1), and explicitly marks whether the word ends in a glottal stop. Listen to the proposed **single-word rendering in that context on Boses**. Leave the lead unapproved if the meaning, pronunciation or audio is unclear. There is no automatic conversion from stress labels to acoustic cues.

After both checks, supply the reviewer's actual decision (the shell variables below are placeholders):

```sh
DB="$OUT/dictionary.sqlite3"
python3 -m scripts.review_pronunciation add \
  --dictionary "$DB" --queue "$OUT/train-candidates.jsonl" --candidate-id "$ID" \
  --context "$DISTINGUISHING_PHRASE" --meaning "$SENSE" \
  --syllables "$DOT_SEPARATED_SYLLABLES" --stressed-syllable "$ONE_BASED_INDEX" \
  --final-glottal-stop "$YES_OR_NO" --rendering "$WORD_HEARD_ON_BOSES" \
  --reviewer "$LOCAL_REVIEWER_ID" --confirm-native-meaning-context --confirm-native-boses
python3 -m scripts.review_pronunciation list --dictionary "$DB"
python3 -m scripts.review_pronunciation prepare --dictionary "$DB" "$TEXT"
```

`--context` must be a whole-token contiguous excerpt from that candidate (default: its full excerpt). Use one occurrence of the target and at least one other context word. `--final-glottal-stop` accepts `yes` or `no`. For a native-authored example, replace `--queue … --candidate-id …` with `--source "$PROVENANCE_NOTE" --word "$UNMARKED_WORD"` and provide `--context`. The two confirmation flags are required on both paths. Adding the same review again is a no-op; differing senses remain separate records.

## What goes to Boses

`diin.pronunciation.prepare(text: str, dictionary: pathlib.Path) -> str` reads the persisted SQLite dictionary afresh. With a missing dictionary, no match or an unresolved sense, it passes the input through unchanged. It never uses the corpus at runtime. The app’s default dictionary is `output/grokbot/dictionary.sqlite3`; set `DIIN_DICTIONARY` to use another local path.

Matching uses contiguous whole tokens, exact punctuation and whitespace, and case-insensitive NFC word comparison. It does not match inside a longer word, reduplication or hyphenated compound. Only the target word may change. Ordinary diacritic-only renderings retain the input’s casing; case-dependent or hyphenated acoustic cues apply literally only to the reviewed target spelling. Surrounding text, including punctuation, case, emoji and spacing, is copied untouched. Rendering validation disallows new/different letters or extra words. Several matching rules for **one occurrence** must agree on meaning, syllables, stress, final glottal stop and result, or that occurrence stays unchanged. Dictionary writes go through the local CLI, not an HTTP endpoint.
