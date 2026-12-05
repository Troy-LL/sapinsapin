# Audio quality samples

- `baseline/`: mean FSC x-vector, `maxlenratio=12` behavior via `--raw` (no trim), reproduces the raspy/short baseline.
- `improved/`: single-speaker x-vector + post-processing (default pipeline).

Each folder has `index.csv` with duration, peak, and RMS per clip. See `docs/audio-quality.md`.