# Research

Verified 2026-12-05 against primary sources: HF Hub API, model cards, halohalo source (github.com/sapinsapin/halohalo), BetterGov portal, arXiv. Applied to `docs/architecture.md`, `docs/eval.md` and `README.md`.

## 1. Voices: what actually reads stress marks

| Voice | Tokenizer / frontend (verified) | Saw stress marks in training? | Live speed | Verdict for Diin |
| --- | --- | --- | --- | --- |
| `sapinsapin/speecht5_tts-fsc` (MIT, public) | Unchanged `microsoft/speecht5_tts` English char tokenizer (`finetune_tts.py` loads processor from `microsoft/speecht5_tts`). No á/à/â. | **No.** FSC text is mostly single words (`unahan`, `mag-asawa`, `telepono`; 56% machine-segmented word tokens per the card), no accents. Capitals appear only word-initially (28 of 600 sampled transcripts, e.g. `Agaw`, `Bote`), never as stress. 1,000 steps on 1,867 clips. | CPU, local, ~0.3 s/clip (our run) | Weak prior: capitals were never seen as stress. Accented input is dropped as `<unk>` (`pitó` reads as `pit`), so strip tuldik and respell. Needs the FSC-mean x-vector; PLD x-vectors made it stop early. Cheapest kill test 2 arm (`scripts/kill_test_voice.py`). |
| `speecht5_tts-pld-<lang>` (private, via halohalo Space Synthesize tab) | Same English char tokenizer → PLD accented chars became `<unk>` in training. | No (accents dropped to unk). | Free CPU, serial, ~10–20 s | Org's own Space says these are **"retired" and "unintelligible in most of the ten languages."** |
| `sapinsapin/orpheus-3b-0.1-pretrained-char-pld-fil` (CC-BY-NC, LoRA on unsloth Orpheus 3B) | `frontend_text(text,'char')`: lowercase, strip every char matching `[^\w\s']` (so commas, hyphens, periods die), keep `\w` → **precomposed á/à/â survive**, spelled out char-by-char with `|` word delimiter. | **Yes.** PLD marks stress on ~⅓ of words (stated in Space). | GPU required. ~2.7 min/sentence on the Space CPU (Space says so). | **Only SapinSapin voice that could plausibly respond to tuldik.** Org's recommended TTS (★). CER 5.9% own judge / 12.0% MMS judge. |
| `facebook/mms-tts-tgl` (backup, CC-BY-NC) | vocab.json: lowercase a–z, ñ, `-`, `'`, `ʼ`, digits. **No accented vowels.** | No | CPU OK | Can't take tuldik. Respelling only. Not a SapinSapin model anyway (decision 002). |

Notes:
- Orpheus input must be **NFC** (precomposed). Decomposed U+0301 is not `\w` in Python and would be stripped.
- Orpheus speaker = label, not clone; speaker similarity 0.36. Same-voice rule still holds (same label both runs).
- Space pre-renders Orpheus clips only ("Compare voices" tab). No live Orpheus endpoint exists.
- `speecht5_tts-fsc-ONNX` exists (transformers.js) → SpeechT5 on CPU or in browser. It is the primary Diin voice (decision 002, 2026-12-05). Doesn't fix the stress problem by itself; Diin respells.
- halohalo `serving/tts-ws` = SpeechT5 PLD WebSocket server (fil/ceb/hil) built for Agora. Gotchas it documents: unreliable stop token (split only at clause boundaries), seconds of leading noise (trim per segment).

**Decision (Troy, 2026-12-05):** SpeechT5 on CPU is the Diin voice, with stress applied by respelling (`pitó` → `pi-TO`). The evidence above stays as the stated risk: respelling may be inert. Kill test 2 tests SpeechT5 respelling first. Orpheus, the stronger bet on evidence, is an optional fallback only if that fails; it needs a GPU and `finetune_orpheus.py` + SNAC decode from halohalo, and is not a demo dependency.

## 2. Stress prediction: prior work says zero-shot is bad

**TDR: Tagalog Diacritic Restoration Dataset.** De Leon et al., arXiv 2610.17597, O-COCOSDA 2026 (Ateneo). HF: `tdr-research-team/tdr-dataset`. Code: github.com/thelionlies/tdr-evals.

- 40 frequent homographs, 48k diacritized instances, 10,065 BalitaNLP news articles. κ = 0.977.
- Benchmark `data/benchmark.jsonl`: `bare_sentence`, `sentence` (gold), `choices`, `gold_variant`.
- **Zero-shot Llama-3.1-8B / SEA-LION-8B: below the majority baseline** (macro-F1 0.28/0.33 vs 0.56). Sentence reconstruction: ~0% exact.
- Fine-tuned 8B: ~97% recovery. Per-homograph logistic regression: 93.7%. Majority baseline alone: 85.2%.
- **TTS check (MOSS-TTS-v1.5):** homograph pronunciation error 35.7% undiacritized → 12.4% LLM-restored → 11.5% gold. Same voice, same seed. This is Diin's thesis, already measured once on a non-SapinSapin voice.
- Published fine-tuned models: RoBERTa MCQ (MIT / CC-BY-SA), Llama/SEA-LION recon adapters. Dataset license "mixed", research use; article text copyright stays with outlets.
- Frontier LLMs (Claude/GPT/Gemini) **not tested** in the paper. Kill test 1 is the real gate.
- TDR marks every stressed syllable (`búhay`, `bílang`), not only the disambiguating ones. Pick one convention for Diin and say it.

Homographs with both variants well represented (good judge-card words): galit, kilala, puno, taong, galing, huli, pagod, bukas, gamit, takot, tapos, kita, abala, baka, buhay.
Doc's `pito/pitó` and `batà/batá` are **not** in TDR: fine for the opener, but no gold data for them.

**Implication:** kill test 1 samples TDR's test benchmark; a native speaker still checks gold. Fallbacks if the LLM misses are in `docs/architecture.md`.

## 3. BetterGov

- MCP `https://data.bettergov.ph/mcp`: stateless JSON-RPC, no auth, 300 req/min/IP, 7 read-only tools (`search_datasets`, `get_dataset`, `list_resources`, `get_resource`, …). **Metadata + download URLs only, no row queries.** The doc's "MCP answers dataset lookups so the app can pull this without scraping" is half true: MCP finds the file; app downloads and filters.
- Philippine Critical Facilities (dataset 26): `facilities.json` 9 MB, 55,829 points (32,575 schools). Fields: `type, name, amenity, osm_id`, GeoJSON point. **No barangay/city field**, so "nearby" needs coordinates.
- Better for naming a school in a barangay: **PH Basic Education School Master List (DepEd 2020)**, dataset 41: has barangay, municipality, division.
- Install for Claude Code: `claude mcp add --transport http open-data-portal https://data.bettergov.ph/mcp`.

## 4. SapinSapin extras worth knowing

- 53 public models. ASR to use: `whisper-large-v3-pld-<lang>-norm` (★, but outputs lowercase, no accents; confirms "STT drafts spelling, human adds marks").
- `kuya-j-gemma4-e2b`: civic-tech, tool-calling, on-device Gemma 4 LoRA for PH languages (new, Nov 27). Possible host-native LLM for stress, untested.
- `gpt-oss-20b-balitanlp-cpt`: Tagalog continued-pretrain on BalitaNLP (same source as TDR).
- `halo-lid` / `wikalid`: language ID incl. Taglish; could route Tagalog vs Cebuano.
