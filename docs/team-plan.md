# Team plan

Six people, six laptops, one afternoon. Assume CPU-only laptops, mixed OS, and Wi-Fi that drops. No GPU is needed for the demo.

## Roles

| # | Role | Owns (only they edit) | Laptop runs |
| --- | --- | --- | --- |
| P1 | Integrator and demo lead | `diin/server.py`, `README.md`, `docs/`, merges to `main` | Final demo machine: server + web UI + SpeechT5 |
| P2 | Stress marker | `diin/stress/`, `prompts/` | LLM calls (API or hosted), stress server on `:8001` |
| P3 | Lexicon and dictionary loop | `data/lexicon/`, `scripts/build_lexicon.py`, `diin/lexicon/` | kaikki JSONL parse, `whisper-small-pld-fil` STT |
| P4 | Voice adapter | `diin/voice/`, `scripts/kill_test_voice.py` | SpeechT5 on CPU (`speecht5_tts-fsc-ONNX`, PyTorch reference for kill test 2) on `:8002` |
| P5 | Native speaker and eval | `evals/` | Gold sentences, blind listening, score sheets. Must be a native Tagalog speaker. |
| P6 | Web UI and BetterGov | `web/` | Static page, run log view, BetterGov MCP facility names |

If SpeechT5 fails kill test 2 and anyone happens to have a GPU, that laptop may try the Orpheus fallback. Nobody plans around it.

## Contracts (freeze at T+0:30)

JSON over HTTP on localhost or the team LAN. UTF-8, NFC. Each piece ships a stub returning canned output by T+0:45 so others never wait.

### Stress marker: `POST :8001/mark`

```json
{"text": "Pito ang anak nila."}
```

```json
{
  "text": "Pito ang anak nila.",
  "marked": "Pitó ang anak nila.",
  "changes": [
    {"index": 0, "surface": "Pito", "marked": "Pitó", "syllables": ["pi", "to"],
     "stress": "final", "glottal": false, "source": "llm", "candidates": ["pito", "pitó"]}
  ]
}
```

`source` is `dictionary`, `wiktionary`, `llm`, or `unchanged`. `index` counts whitespace-split words.

### Voice adapter: `POST :8002/speak`

```json
{"marked": "Pitó ang anak nila.", "changes": [...], "voice": "speecht5-fsc", "mode": "diin"}
```

Returns `audio/wav` (16 kHz mono). `mode: "default"` ignores `changes` and speaks `text` stripped of tuldik. `voice` is `speecht5-fsc` (default), `speecht5-space` (halohalo Space `/synthesize`), or `orpheus-pld-fil` (optional fallback). Both modes always use the same `voice`.

Adapter rule for SpeechT5: strip tuldik, then respell changed words as `pi-TO` (see [training.md](training.md)). Orpheus gets `marked` as is.

### Lexicon: `data/lexicon/diin.tsv`

Columns and override rule in [training.md](training.md#3-pronunciation-dictionary). P2 reads it; P3 writes it; the UI appends via `POST :8001/lexicon` with one row as JSON.

### Run log: `evals/runs.jsonl`

One line per run: `{"ts", "text", "marked", "changes", "voice", "default_wav", "diin_wav"}`. The demo falls back to these.

## Shared download (one download, pass by USB)

P1 downloads at home or on the first good connection, then copies to two USB sticks.

```bash
hf download sapinsapin/speecht5_tts-fsc-ONNX --local-dir models/speecht5_tts-fsc-ONNX
hf download sapinsapin/speecht5_tts-fsc --local-dir models/speecht5_tts-fsc
hf download microsoft/speecht5_hifigan --local-dir models/speecht5_hifigan
hf download sapinsapin/whisper-small-pld-fil --local-dir models/whisper-small-pld-fil
hf download tdr-research-team/roberta-tgl-base-mcq-tdr-finetuned --local-dir models/roberta-tgl-base-mcq
curl -O https://kaikki.org/dictionary/Tagalog/kaikki.org-dictionary-Tagalog.jsonl
curl -O https://kaikki.org/dictionary/Cebuano/kaikki.org-dictionary-Cebuano.jsonl
python scripts/kill_test_voice.py   # online once: builds scratch/kill_test_voice/.cache/fsc_mean_xvector.npy
```

| Item | Size | Who needs it |
| --- | --- | --- |
| speecht5_tts-fsc-ONNX (all variants; int8 set about 229 MB) | 2.5 GB | P1, P4, P6 (browser) |
| speecht5_tts-fsc + hifigan (PyTorch reference) | 578 + 51 MB | P4 |
| `fsc_mean_xvector.npy` | 2 KB | P1, P4 |
| whisper-small-pld-fil | 971 MB | P3 |
| kaikki Tagalog + Cebuano | 153 + 26 MB | P2, P3 |
| roberta-tgl-base MCQ | 436 MB | P2 (offline backup) |
| Orpheus LoRA + base + SNAC | 412 MB + 6.63 GB + 79 MB | Not on the USB; fallback only, fetch if needed |

- Use `--local-dir` (plain files). The default HF cache uses symlinks, which FAT32/exFAT sticks drop.
- Offline: `HF_HUB_OFFLINE=1 python scripts/kill_test_voice.py --tts models/speecht5_tts-fsc --vocoder models/speecht5_hifigan --xvector fsc_mean_xvector.npy`. We ran it this way.
- Python packages: each person installs `torch torchaudio transformers sentencepiece soundfile numpy speechbrain` before arriving. Wheels differ by OS, so the USB cannot carry one set for all.
- Wi-Fi down: SpeechT5 and the lexicon run offline; the LLM and BetterGov do not. P2 falls back to the RoBERTa picker (40 homographs) and P6 to a saved facility name. One phone hotspot is reserved for the LLM.

## Timeline

| Time | P1 | P2 | P3 | P4 | P5 | P6 |
| --- | --- | --- | --- | --- | --- | --- |
| T+0:00 | Hand out USB, freeze repo layout | Prompt v1 | Parse kaikki to `diin.tsv` | Run `kill_test_voice.py` (SpeechT5 respelling) | Pick 10 TDR test sentences, check gold, swap in own for missing words | Page skeleton |
| T+0:20 | Shuffle and rename the clips | Run kill test 1 on P5's 10 | Hand P2 candidate lists | Hand clips to P1 | Blind listener (recruit a non-team Filipino) | Stub server calls |
| T+0:30 | **Go/no-go** on both kill tests ([eval.md](eval.md)) | | | | Scores to `evals/` | |
| T+0:30 to 1:30 | Server wiring, stubs | `/mark` real | Lexicon lookup API, override rule | `/speak` real, respell adapter | Second gold set for the live demo; homograph list for judges | Text box, two buttons, highlights |
| T+1:30 | **First end-to-end** on P1's laptop | | | | Listen and log failures | |
| T+1:30 to 2:30 | Fix integration | Few-shot from P5's corrections | Lola loop: record, STT draft, confirm | Pre-render with the passing arm's voice | Elder or native recordings for the loop | BetterGov flood line, Lola screen |
| T+2:30 | **Feature freeze** | | | | | |
| T+2:30 to 3:00 | Pre-generate prepared lines | Lock prompt | Lock lexicon | Lock voice | Final listen | Run log fallback |
| T+3:00 to 3:30 | Rehearse twice; demo | | | | | |

If kill test 1 fails: P2 narrows to lexicon + RoBERTa picker on TDR homographs. If kill test 2 fails on SpeechT5: try Orpheus only if a GPU is at hand, else the idea drops per [eval.md](eval.md); do not swap voices ([decision 001](decisions/001-same-voice-honesty.md)).

## Merge plan

- One owner per path (table above). Nobody edits another owner's path; ask in chat.
- Branch per person: `p2-stress`, `p3-lexicon`, and so on. Small PRs to `main` every hour; P1 merges.
- Contracts live in this file. Changing one needs P1 and both sides to agree, then P1 edits it.
- Shared files (`README.md`, `requirements.txt`, `docs/`) belong to P1. Send additions as a chat line, not an edit.
- No large files in git: models, wavs, and JSONL dumps stay in `models/` and `scratch/` (gitignored).
- At T+2:30 P1 tags `demo`. After that, fixes only.
