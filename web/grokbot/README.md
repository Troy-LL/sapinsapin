# Optional Filipino voice relay

The relay runs separately from the Diin landing page and `/listen`. Both relay
modes send text to SapinSapin Boses (`halohalo/tts-fil`, speaker `FIL_0078`).
Default removes tuldik. Diin keeps existing marks and applies unambiguous,
native-reviewed corrections. The dictionary starts empty. These are hosted
requests, so use text you can share with the provider.

From the repository root, in a Python 3.12 virtual environment, set
`SAPIN_API_KEY` on the server and run

```sh
python -m pip install -r requirements-grokbot.txt
python -m diin.grokbot
```

Open http://127.0.0.1:8766/ or send `POST /speak` with
`Content-Type: application/json` and `{"text":"Kumusta po?","mode":"diin"}`.
The optional mode defaults to `diin`. Up to 4,096 characters produce one
24 kHz mono PCM16 WAV. This private endpoint is separate from the local
16 kHz SpeechT5 adapter.

The optional device client needs Python and the system player (`afplay`,
`aplay`, or Windows PowerShell). Use a stable ID for each completed turn.
After a playback attempt, the device's SQLite ledger suppresses retries
for that ID, even across restarts.

```sh
python -m diin.device --turn-id example-1 'Kumusta po?'
```

The server binds to loopback. For another device use a private tunnel,
or set `GROKBOT_TOKEN` on the server and device and place the relay behind
a private HTTPS proxy. Set `GROKBOT_SERVICE_URL` on the device. Keep
`SAPIN_API_KEY` off the device and out of the browser.

## Local reviews and evaluation

Use `python -m scripts.review_pronunciation add --help` to record a native
review of the meaning, context and actual Boses rendering. Pass
`--dictionary output/grokbot/dictionary.sqlite3` for the default relay
database or use the server's `DIIN_DICTIONARY` path. The next request
reads updated decisions. No reviews ship with the relay.

To source review candidates from private local Parquet shards, install
`requirements-corpus.txt`. Supply a root containing `train`, `validation`
and `test` directories. Only training examples enter the queue. Keep
the shards, queue, review data, ballots and generated audio out of Git.

```sh
python -m scripts.corpus_workflow extract --root scratch/corpus --out scratch/leads.jsonl
python -m scripts.review_pronunciation queue --queue scratch/leads.jsonl
```

Prepare a blind evaluation offline with
`python -m scripts.boses_eval prepare scratch/boses`. The candidate readings
need native review. Use `predict` for the dictionary, `render` for 30 hosted
clips and `score` for the completed ballots. Missing evidence leaves scores
pending. Run each subcommand with `--help` for arguments.
