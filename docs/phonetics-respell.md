# Respelling conventions (SpeechT5)

SpeechT5 cannot read `á/à/â` (they become `<unk>`). Diin feeds **respelled** text instead. Only human listening decides what works; this doc records what we tried for the eight seed lines in `data/lines.csv`.

## Conventions tested

| Style | Example (`pitó`) | In generate? | Notes |
| --- | --- | --- | --- |
| Hyphen + stressed syllable caps | `pi-TO` | Yes (column `respelled`) | Matches `docs/training.md` and kill-test script. Easy for spreadsheet editors. |
| Caps only, no hyphen | `piTO` | No (run `scripts/kill_test_voice.py` for extras) | Same tokenizer tokens as hyphen form; listening may not differ. |
| Doubled vowel | `piito` | Not in CSV | No evidence it helps; not run in this PR. |
| Tuldik in text | `pitó` | Never for SpeechT5 | Stripped to `pit` by tokenizer. |

## Line-by-line choices (`data/lines.csv`)

| id | Stress target | `respelled` | Meaning |
| --- | --- | --- | --- |
| `pito_seven` | final `pitó` | `pi-TO ang anak nila.` | seven |
| `buhay_alive` | final `buháy` | `bu-HAY pa ang lola ko.` | alive |
| `aso_smoke` | final `asó` | `Maraming a-SO sa kusina.` | smoke |
| `puno_full` | final `punô` | `pu-NO na ang bus.` | full (tree would be `PUNO` penult) |
| `baka_maybe` | penult `baká` | `ba-KA umulan mamaya.` | maybe |
| `magandang_umaga` | none | unchanged | demo |
| `lumikas_na` | none | unchanged | evacuation |
| `salamat_po` | none | unchanged | thanks |

Honest limit: we have not completed a blind listening pass on all eight after the audio-quality changes. Use `scripts/test_harness.py` to record picks in `data/listener_results.csv`.