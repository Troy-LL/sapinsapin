# Data

Open lexicons, corpora, and tools for Filipino (Tagalog) stress, plus Cebuano. Checked 2026-12-05 against the live source. "Our check" means we downloaded or queried it ourselves.

## Use today

| Name | License | Size | Stress marks | IPA | Audio | Diin use |
| --- | --- | --- | --- | --- | --- | --- |
| [Wiktionary Tagalog via kaikki.org](https://kaikki.org/dictionary/Tagalog/) | Wiktionary text is [CC BY-SA 4.0](https://en.wiktionary.org/w/api.php?action=query&meta=siteinfo&siprop=rightsinfo&format=json) | 153 MB JSONL | Yes (canonical forms) | Yes | No | Seed lexicon: candidates, glosses, syllables |
| [Wiktionary Cebuano via kaikki.org](https://kaikki.org/dictionary/Cebuano/) | CC BY-SA 4.0 (as above) | 26 MB JSONL | Yes, fewer | Some | No | Cebuano seed lexicon (next step) |
| [TDR dataset](https://huggingface.co/datasets/tdr-research-team/tdr-dataset) | "other: mixed", research use; text copyright stays with news outlets | 29.9 MB parquet | Yes, 40 homographs in context | No | No | Few-shot examples, offline accuracy check |
| [TDR models](https://huggingface.co/tdr-research-team) | CC BY-SA 4.0 (RoBERTa MCQ cards) | 436 MB (tgl-base MCQ) | Predicts the form | No | No | CPU fallback picker for the 40 TDR homographs |

### Wiktionary Tagalog (kaikki.org)

- Extracted 2026-10-30 from the enwiktionary dump of 2026-10-01 (kaikki page). File: `kaikki.org-dictionary-Tagalog.jsonl`.
- Our check: 40,946 entries, 34,331 distinct words, 38,369 with IPA, 38,149 with hyphenation (syllables), 20,550 with an accented canonical form.
- Our check: 2,627 lowercase single words have two or more stress spellings across entries. Examples: `buhay` (life) vs `buháy` (alive); `pito` (whistle) vs `pitó` (seven); `batà` (child) vs `batá` (endure) vs `bata` (house gown); `aso` (dog) vs `asó` (smoke).
- Fields Diin reads: `word`, `forms[tags=canonical]`, `sounds[].ipa`, `hyphenations[].parts`, `senses[].glosses`.
- Cite Wiktextract (Ylonen, LREC 2022) per kaikki.org.
- Built lexicon: [`data/lexicon/diin.tsv`](../data/lexicon/diin.tsv) and the homograph list [`data/lexicon/homographs.tsv`](../data/lexicon/homographs.tsv). Counts, the CC BY-SA share-alike note, and the rebuild command are in [lexicon.md](lexicon.md).

### Wiktionary Cebuano (kaikki.org)

- Our check: 19,081 entries, 5,980 with IPA, 2,526 with an accented canonical form, 161 words with two or more stress spellings (e.g. `pitó` seven vs `píto` whistle).

### TDR: Tagalog Diacritic Restoration

- Card: 10,065 BalitaNLP news articles, 146,310 sentences, 48,478 diacritized homograph instances, 40 homographs (includes `buhay`, `puno`, `baka`, `pala`, `bukas`, `galing`; not `pito` or `aso`).
- Benchmark: 7,718 four-choice questions in [`thelionlies/tdr-evals`](https://github.com/thelionlies/tdr-evals) (`data/benchmark.jsonl`).
- Paper [arXiv 2610.17597](https://arxiv.org/abs/2610.17597): zero-shot Llama and SEA-LION (8B) score below the majority baseline on multiple choice (macro-F1 0.276 and 0.330 vs 0.558). Fine-tuned: SEA-LION 0.838, RoBERTa-Tagalog-large 0.815, logistic regression 0.800.
- Annotators consulted UP Diksiyonaryong Filipino plus native intuition.

## Voice and speech corpora

| Name | License | Size | Stress marks in text | Diin use |
| --- | --- | --- | --- | --- |
| [FSC (`sapinsapin/filipinospeechcorpus`)](https://huggingface.co/datasets/sapinsapin/filipinospeechcorpus) | Card tag MIT; card text says "distributed for research use". A [third-party survey](https://hq.flipvox.ph/voice-ai/filipino-speech-datasets-landscape) lists the original as ELRA User Agreement. Treat as research-only. | 6.9 GB, 305,246 segments, 65.1 h, 125 speakers | None in 600 sampled transcripts (our check) | Trained `speecht5_tts-fsc`; source of the speaker x-vector |
| [PLD (`sapinsapin/pld`)](https://huggingface.co/datasets/sapinsapin/pld) | "other: up-dsp-research"; contact UP-DSP beyond research | 25.1 GB, 334,268 utterances, 448.2 h, 980 speakers, 10 languages | Yes for Cebuano (see below); Filipino share unverified | Trained Orpheus and PLD SpeechT5; possible stress-annotated TTS data after the event |
| [FLEURS `fil_ph`](https://huggingface.co/datasets/google/fleurs) | CC-BY-4.0 | Audio tars 1.39 GB train, 367 MB dev, 889 MB test | 14 of 1,884 train lines have an accented vowel (our check) | Not needed today |
| [Common Voice](https://commonvoice.mozilla.org/languages) | n/a | No release | n/a | Tagalog is "In Progress", 901 of 2,000 sentences (page updated 2026-12-04). Nothing to download. |

- FSC card: 56% of segments are single machine-segmented words; sentence-level read and spontaneous speech is about 8,500 utterances (~7 h). `speecht5_tts-fsc` used 1,867 read clips, 1,000 steps.
- PLD Filipino: 50,993 utterances, 52.1 h. Cebuano: 56,928 utterances, 58.5 h.
- PLD stress: halohalo's `normalise_text` docstring says "PLD's transcripts mark stress (ganína, ihúnong)" and that 35% of Cebuano reference words carry stress marks or punctuation ([`halolib/finetune.py`](https://github.com/sapinsapin/halohalo/blob/main/halolib/finetune.py)). Demo prompts confirm it: "Paúnsa niyá nakít-an ang butáng ni James?" (Cebuano). The two Filipino demo prompts carry no marks. Unverified: how many Filipino PLD transcripts carry tuldik (the dataset filter API timed out).

## Models we touch

| Model | License | Files | Notes |
| --- | --- | --- | --- |
| [`sapinsapin/speecht5_tts-fsc-ONNX`](https://huggingface.co/sapinsapin/speecht5_tts-fsc-ONNX) | MIT | 2.5 GB all variants; int8 set about 229 MB | **Primary Diin voice.** ONNX export of `speecht5_tts-fsc` for Transformers.js (WebGPU/WASM), vocoder bundled in `decoder_postnet_and_vocoder`. Same tokenizer, so same accent limits. Not run by us yet. |
| [`sapinsapin/speecht5_tts-fsc`](https://huggingface.co/sapinsapin/speecht5_tts-fsc) | MIT | 578 MB | PyTorch reference for the primary voice (kill test 2 script). CPU. Vocab has no `á à â í ó ú ô` (has `é ê`); unknown characters become `<unk>` and vanish, so `pitó` reads as `pit` (our check). |
| [`microsoft/speecht5_hifigan`](https://huggingface.co/microsoft/speecht5_hifigan) | MIT | 51 MB | Vocoder |
| [`speechbrain/spkrec-xvect-voxceleb`](https://huggingface.co/speechbrain/spkrec-xvect-voxceleb) | Apache-2.0 | 33 MB | Builds the speaker x-vector once |
| [`sapinsapin/orpheus-3b-0.1-pretrained-char-pld-fil`](https://huggingface.co/sapinsapin/orpheus-3b-0.1-pretrained-char-pld-fil) | CC-BY-NC-4.0 | 412 MB LoRA + 6.63 GB base [`unsloth/orpheus-3b-0.1-pretrained`](https://huggingface.co/unsloth/orpheus-3b-0.1-pretrained) + 79 MB [`hubertsiuzdak/snac_24khz`](https://huggingface.co/hubertsiuzdak/snac_24khz) | Optional fallback only, GPU. Char frontend lowercases and strips punctuation except `'`, keeps accented letters ([`finetune_orpheus.py`](https://github.com/sapinsapin/halohalo/blob/main/finetune_orpheus.py)). |
| [`sapinsapin/whisper-small-pld-fil`](https://huggingface.co/sapinsapin/whisper-small-pld-fil) | Apache-2.0 | 971 MB | Dictionary loop STT. Output is lowercase, no accents. |
| [`sapinsapin/whisper-small-pld-ceb`](https://huggingface.co/sapinsapin/whisper-small-pld-ceb) | Apache-2.0 | 971 MB | Cebuano STT |
| [`Splintir/speecht5_tts-pld-ceb-v2`](https://huggingface.co/Splintir/speecht5_tts-pld-ceb-v2) | Card says MIT; trained on PLD (research-only) | 578 MB | Third-party continue-finetune of SapinSapin's PLD Cebuano SpeechT5; ships `speaker.npy`. Candidate for the one Cebuano clip. |
| [`facebook/mms-tts-tgl`](https://huggingface.co/facebook/mms-tts-tgl) | CC-BY-NC-4.0 | 291 MB | Outside backup (Meta), not SapinSapin |
| [`lowestofthelow/filipino-byt5-g2p`](https://huggingface.co/lowestofthelow/filipino-byt5-g2p) | No license stated on card or [repo](https://github.com/dlsu-cse-nlp/filipino-byt5-g2p) | 1.2 GB | Stress-aware sentence G2P ([arXiv 2609.09974](https://arxiv.org/abs/2609.09974)): 83 to 89% stress-class accuracy on ambiguous words. After-event reference only until licensed. |

Hosted: SapinSapin Space [`halohalo-dashboard`](https://huggingface.co/spaces/sapinsapin/halohalo-dashboard) (Gradio, free CPU) exposes `/synthesize` and `/transcribe` (our check of `gradio_api/info`). Private PLD SpeechT5 checkpoints (`sapinsapin/speecht5_tts-pld-fil`) return 401 to anonymous API calls.

## G2P and phonemizers

| Tool | Tagalog | Stress | Notes |
| --- | --- | --- | --- |
| [espeak-ng](https://github.com/espeak-ng/espeak-ng) | No | n/a | Not in `docs/languages.md`; `espeak-ng-data/lang/poz` holds only `id`, `mi`, `ms` (our check) |
| [epitran](https://github.com/dmort27/epitran) (MIT) | `tgl-Latn`, `tgl-Latn-red`; also `ceb-Latn` | No | Map has no accented letters; the ByT5 G2P paper confirms Epitran does not output stress |
| [WikiPron](https://github.com/CUNY-CL/wikipron) (Apache-2.0 code, Wiktionary data) | `tgl_latn_broad` 28,295, `tgl_latn_narrow` 33,062 | Yes (IPA stress mark) | Cebuano: 4,100 broad, 4,031 narrow. Same source as kaikki, simpler TSV. |

## Reference only (no reuse)

- **UP Diksiyonaryong Filipino** (Almario; 2nd ed. listed by [Sentro ng Wikang Filipino](https://sentrofilipino.upd.edu.ph/print/up-diksiyonaryong-filipino-ikalawang-edisyon/)). Copyrighted UP publication. SWF's [open-access policy](https://sentrofilipino.upd.edu.ph/patakaran-sa-bukas-na-akses/) allows download and use of their posted materials with citation, no modification, no commercial use. No dataset or API. A native speaker may consult it; Diin does not scrape it.
- **KWF Diksiyonaryo ng Wikang Filipino** ([kwfdiksiyonaryo.ph](https://kwfdiksiyonaryo.ph/tungkosa.php)): based on a 1989 dictionary of 31,245 entries. No download or API. KWF's [Repositoryo terms](https://kwfwikaatkultura.ph/mga-tuntunin-at-kondisyon/) restrict use to academic and research purposes. Ask `kwf-diksiyonaryo@kwf.gov.ph` before any reuse.

## Unverified

- Share of Filipino PLD transcripts with tuldik.
- `diksiyonaryo.ph` ownership and terms.
- BalitaNLP license (the HF card has no license field).
- Whether capital letters or hyphens change SpeechT5 stress (kill test 2 decides).
