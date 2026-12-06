"""Turn one Wiktextract (kaikki.org) JSON object into lexicon rows.

A row is one stressed spelling of one sense group. The sense group is the
Wiktextract entry (one headword, one part of speech, its glosses). Each
`forms` item tagged `canonical` is its own stressed spelling. When an entry
has no canonical form, the headword itself is the spelling (unmarked malumay).
"""

from __future__ import annotations

import unicodedata

from diin.lexicon.orthography import (
    bare_key,
    classify_marked,
    clean_form,
    nfc,
    syllable_string,
)


def _latin_letter(ch: str) -> bool:
    return ch.isalpha() and "LATIN" in unicodedata.name(ch, "")

SKIP_POS = {"character", "punct", "symbol", "punctuation"}
_IPA_VOWELS = set("aeiouɐɑɒɔəɛɪʊʉɨ")


def ipa_features(ipa: str) -> tuple[str | None, bool]:
    """`(stress, glottal)` from a Wiktionary IPA string.

    `stress` is `final`, `penult` (any non-final primary stress), or None.
    """
    body = ipa.strip().strip("/[]")
    glottal = "ʔ" in body
    vowel_index = -1
    stress_at: int | None = None
    pending = False
    for ch in body:
        if ch == "ˈ":
            pending = True
            continue
        if ch == "ˌ":
            pending = False
            continue
        if ch in _IPA_VOWELS:
            vowel_index += 1
            if pending:
                stress_at = vowel_index
                pending = False
    if stress_at is None or vowel_index < 0:
        return None, glottal
    if stress_at == vowel_index:
        return "final", glottal
    return "penult", glottal


def choose_ipa(sounds: list[dict] | None, stress: str, glottal: int) -> str:
    """Pick the IPA string that best matches the orthographic stress class."""
    best = ""
    best_score = -10**9
    for sound in sounds or []:
        ipa = str(sound.get("ipa") or "").strip()
        if not ipa:
            continue
        tags = sound.get("tags") or []
        position, has_glottal = ipa_features(ipa)
        score = 0
        if position == stress:
            score += 4
        elif position is not None:
            score -= 3
        if has_glottal == bool(glottal):
            score += 4
        else:
            score -= 3
        if ipa.startswith("/"):
            score += 1
        if any("Standard-Tagalog" in str(tag) or str(tag) == "Tagalog" for tag in tags):
            score += 1
        # Class match wins; a shorter string breaks ties.
        ranked = score * 1000 - len(ipa)
        if ranked > best_score:
            best_score = ranked
            best = ipa
    if len(best) > 80:
        best = best[:80]
    return best


def _gloss(entry: dict) -> str:
    pieces: list[str] = []
    for sense in entry.get("senses") or []:
        glosses = sense.get("glosses") or []
        if not glosses:
            continue
        text = " ".join(str(glosses[0]).split())
        if not text:
            continue
        if len(text) > 72:
            text = text[:69].rstrip() + "..."
        if text not in pieces:
            pieces.append(text)
        if len(pieces) >= 2:
            break
    return " | ".join(pieces)


def _canonical_forms(entry: dict) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for item in entry.get("forms") or []:
        tags = item.get("tags") or []
        if isinstance(tags, str):
            tags = [tags]
        if "canonical" not in tags:
            continue
        form = clean_form(str(item.get("form") or ""))
        if not form or " " in form or not any(ch.isalpha() for ch in form):
            continue
        key = nfc(form)
        if key not in seen:
            seen.add(key)
            found.append(key)
    return found


def rows_for_entry(entry: dict, *, lang: str = "tl") -> list[dict]:
    """Lexicon rows for one JSONL object. Empty when the entry is out of scope."""
    if str(entry.get("lang_code") or "") != lang:
        return []
    pos = str(entry.get("pos") or "").strip().lower()
    if pos in SKIP_POS:
        return []
    head = str(entry.get("word") or "").strip()
    if not head or any(ch.isspace() for ch in head):
        return []
    head_key = bare_key(head)
    if not head_key or not any(_latin_letter(ch) for ch in head_key):
        return []

    forms = _canonical_forms(entry)
    spellings: list[tuple[str, str]] = []
    if forms:
        for form in forms:
            key = bare_key(form)
            if not key:
                continue
            # Stress spelling of this headword, or a respelling whose letters differ
            # (`nya` canonical `niyá` is indexed under `niya`, not under `nya`).
            word = key if key != head_key else head_key
            spellings.append((word, form))
    else:
        form = clean_form(head)
        if form and bare_key(form) == head_key:
            spellings.append((head_key, nfc(form)))

    gloss = _gloss(entry)
    hyphenations = entry.get("hyphenations") or []
    sounds = entry.get("sounds") or []
    rows: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for word, marked in spellings:
        # A leading apostrophe (`'ng`, `'yan`) is a clitic spelling, not a second stress.
        marked = nfc(marked).lower().strip("'’ʼ")
        if not marked:
            continue
        identity = (word, marked)
        if identity in seen:
            continue
        seen.add(identity)
        stress, glottal, stress_class = classify_marked(marked)
        bare_for_syllables = bare_key(marked) or word
        rows.append(
            {
                "word": word,
                "marked": marked,
                "syllables": syllable_string(bare_for_syllables, hyphenations),
                "stress": stress,
                "glottal": str(glottal),
                "class": stress_class,
                "gloss": gloss,
                "lang": lang,
                "source": "wiktionary",
                "audio": "",
                "pos": pos,
                "ipa": choose_ipa(sounds, stress, glottal),
            }
        )
    return rows


def scout_counts(entry: dict) -> dict[str, object]:
    """Raw dump facts for the build report. Independent of lexicon filtering."""
    word = str(entry.get("word") or "")
    accented: list[str] = []
    for item in entry.get("forms") or []:
        tags = item.get("tags") or []
        if isinstance(tags, str):
            tags = [tags]
        if "canonical" not in tags:
            continue
        form = nfc(str(item.get("form") or ""))
        decomposed = unicodedata.normalize("NFD", form)
        if any(ch in "\u0300\u0301\u0302" for ch in decomposed):
            accented.append(form)
    has_ipa = any(str(sound.get("ipa") or "").strip() for sound in (entry.get("sounds") or []))
    has_hyphenation = bool(entry.get("hyphenations"))
    return {
        "word": word,
        "accented": accented,
        "has_ipa": has_ipa,
        "has_hyphenation": has_hyphenation,
    }
