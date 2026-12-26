# Stress lexicon

Dictionary before the LLM. `data/lexicon/diin.tsv` is the Wiktionary seed: one row per stressed spelling of one sense group. `diin.lexicon` loads it. A bare word with exactly one stressed spelling is marked here. Two or more spellings stay unmarked for the LLM step in [training.md](training.md).

Checked against the kaikki.org Tagalog JSONL on 2026-12-05.

## Counts

The dump is the 2026-10-30 extract (enwiktionary of 2026-10-01), 40,946 lines, 147 MB. Recount on that file:

| Dump fact | Count |
| --- | --- |
| Entries | 40,946 |
| Distinct `word` values | 34,331 |
| Entries with IPA | 38,369 |
| Entries with hyphenation | 38,149 |
| Entries with an accented canonical form | 20,566 |
| Unique accented canonical forms | 18,475 |
| Lemmas with 2+ distinct accented canonical forms | 888 |

A scout of the same file reported ~18,464 unique accented forms and 884 lemmas with two or more. The difference is edge punctuation on a canonical form (`saglít!`) and a handful of case duplicates. [data.md](data.md) recorded 20,550 accented entries and 2,627 lowercase single words with two or more stress spellings on an earlier pass over the same dump. Those are dump-level counts. The table below is what the build kept.

| Built file | Count |
| --- | --- |
| Rows in `diin.tsv` | 37,695 |
| Bare forms | 29,530 |
| Rows whose stressed spelling carries tuldik | 19,184 |
| Rows with IPA | 37,107 |
| Homographs (bare form with 2+ stressed spellings) | 2,870 |
| `diin.tsv` size | 4.4 MB |

Stress class of those rows: malumay 19,633, mabilis 14,787, malumi 1,564, maragsa 1,711.

Unmarked malumay counts as its own spelling. `pito` (whistle) has no canonical accent in Wiktionary, and `pitó` (seven) does, so `pito` is a homograph even though only one of the two forms is accented.

Phrases (a space in the headword), character / punctuation / symbol entries, and headwords with no Latin letter are left out. Cebuano is the same script with `--lang ceb`. It is not in this TSV.

## Columns

`docs/training.md` order, then `pos` and `ipa`:

`word`, `marked`, `syllables`, `stress`, `glottal`, `class`, `gloss`, `lang`, `source`, `audio`, `pos`, `ipa`

`word` is lowercase with stress marks removed. `marked` is lowercase NFC. `stress` is `penult` or `final`. `glottal` is `0` or `1`. `class` is `malumay`, `mabilis`, `malumi`, or `maragsa`. `source` is `wiktionary` until a native or elder row is appended. `audio` is empty on this seed.

How the class is read off the spelling:

| Spelling | Class | Stress | Glottal |
| --- | --- | --- | --- |
| no tuldik (`bata`, `pito`) | malumay | penult (final if one vowel) | 0 |
| grave (`batà`, `tubò`) | malumi | penult | 1 |
| acute on the last vowel (`batá`, `pitó`, `buháy`) | mabilis | final | 0 |
| circumflex (`tubô`, `salâ`) | maragsa | final | 1 |
| acute on an earlier vowel (`Kuwáit`) | malumay | penult | 0 |

Grave and circumflex name the class. They usually sit on the last vowel even when the stress is penultimate: `batà` is /ˈbataʔ/. IPA is stored beside the row and is chosen to match that class. It does not invent a tuldik the canonical form did not write.

`syllables` comes from Wiktionary hyphenation (`ba‧ta` → `ba.ta`). A piece with no vowel is joined to its neighbor (`m‧ga` → `mga`).

## Sample rows

`bata`:

```
bata    batà    ba.ta    penult    1    malumi    child; kid | follower; supporter    noun    /ˈbataʔ/
bata    batá    ba.ta    final     0    mabilis   ability to endure pain, hardship, etc.    noun    /baˈta/
```

`pito`:

```
pito    pito    pi.to    penult    0    malumay   whistle (device) | whistle (sound)    noun    /ˈpito/
pito    pitó    pi.to    final     0    mabilis   seven    num    /piˈto/
```

`kumusta` has one stressed spelling, `kumustá`, so the lexicon marks it and does not ask the LLM.

## Homographs

`data/lexicon/homographs.tsv` is one row per bare form with two or more stressed spellings. Columns: `word`, `n_forms`, `candidates`. For the judge card and for LLM prompts.

```
bata    3    bata = house gown; dressing gown (noun) || batà = young (adj); child; kid (noun) || batá = ability to endure pain, hardship, etc. (noun)
pito    2    pito = whistle (device) (noun) || pitó = seven (num)
buhay   2    buhay = life (noun) || buháy = alive; living; mabuhay (adj)
aso     2    aso = dog (noun) || asó = smoke (noun)
```

`sala` has four (`sala`, `salà`, `salá`, `salâ`). `pala` has four (`pala`, `palà`, `palá`, `palâ`). `tubo` has four (`tubo`, `tubò`, `tubó`, `tubô`). `kita` has three (`kita`, `kità`, `kitá`).

## Lookup

```python
from diin.lexicon import lookup, is_ambiguous, mark_unambiguous

lookup("bata")          # one candidate per stressed spelling, glosses joined
is_ambiguous("bata")    # True
mark_unambiguous("Kumusta, bata.")
# marked: "Kumustá, bata."
# changed: Kumusta, → Kumustá,
# ambiguous: bata
```

Casing and punctuation stay. `KUMUSTA` becomes `KUMUSTÁ`. A word with one unaccented spelling (`ang`, `mesa`) is not rewritten. A word that is not in the lexicon is returned on `missing` and left as written.

Rows whose `source` starts with `native:` or `elder:` replace `wiktionary` rows for the same `word` and `marked`. Other spellings of that word stay, so one confirmed gloss does not delete a second stress.

## License

Dictionary text © Wiktionary contributors, extracted by Wiktextract (Tatu Ylonen, LREC 2022) and published at [kaikki.org](https://kaikki.org/dictionary/Tagalog/).

English Wiktionary's current rights statement is [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Contributions from before 7 June 2023 remain [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/), and this extract mixes both. kaikki.org also offers the data under the GFDL alongside CC BY-SA. This lexicon follows CC BY-SA.

Share-alike applies to redistribution. If you ship `diin.tsv`, a filtered copy, or a lexicon built from it, credit the Wiktionary contributors and Wiktextract, note the changes (stress rows, joined glosses, phrases dropped), and license the result under CC BY-SA. The short notice sits next to the file in [`data/lexicon/LICENSE`](../data/lexicon/LICENSE).

Wiktextract the program is MIT. That license covers the extractor, not the dictionary text.

## Rebuild

The JSONL is not in git (see `.gitignore`). A copy under `scratch/` is reused when it is already there.

```bash
python3 scripts/build_lexicon.py
python3 scripts/build_lexicon.py --input scratch/kaikki.org-dictionary-Tagalog.jsonl
```

Default output is `data/lexicon/diin.tsv` and `data/lexicon/homographs.tsv`. Cebuano, when wanted:

```bash
python3 scripts/build_lexicon.py --lang ceb
```

That URL is `https://kaikki.org/dictionary/Cebuano/kaikki.org-dictionary-Cebuano.jsonl`. Cebuano defaults to `data/lexicon/diin-ceb.tsv` and `data/lexicon/homographs-ceb.tsv`.

Rebuilding preserves `native:` and `elder:` entries in the existing lexicon. These replace Wiktionary rows for the same word and stressed spelling in both outputs.
