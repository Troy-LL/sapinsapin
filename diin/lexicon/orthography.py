"""Filipino tuldik helpers: bare keys, stress class, and mark transplant.

Tuldik on the canonical spelling:

- acute on the last vowel (pahilís): mabilis, final stress, no glottal (`pitó`)
- grave (paiwà): malumì, penultimate stress, final glottal (`batà`)
- circumflex (pakupyâ): maragsâ, final stress and final glottal (`tubô`)
- no mark: malumay, penultimate stress, no glottal (`bata`)

Grave and circumflex encode the class. They usually sit on the last vowel even
when the stress itself is penultimate (`batà` is /ˈbataʔ/). An acute on an
earlier vowel is an explicit non-final stress (loanwords such as `Kuwáit`).
"""

from __future__ import annotations

import re
import unicodedata

ACUTE = "\u0301"
GRAVE = "\u0300"
CIRCUMFLEX = "\u0302"
STRESS_MARKS = {ACUTE, GRAVE, CIRCUMFLEX}
HYPHEN_POINT = "\u2027"  # ‧ in Wiktionary hyphenations
VOWELS = set("aeiou")
# Diaeresis stays after stress marks are stripped (`bëckël`).
SYLLABLE_VOWELS = VOWELS | set("ëöü")
_APOSTROPHES = "'’ʼ"
_CLASS_ORDER = {"malumay": 0, "malumi": 1, "mabilis": 2, "maragsa": 3}

_TOKEN = re.compile(r"\s+|\S+")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def strip_stress(text: str) -> str:
    """Drop acute, grave, and circumflex. Keep ñ and other letters."""
    decomposed = unicodedata.normalize("NFD", text)
    kept = "".join(ch for ch in decomposed if ch not in STRESS_MARKS)
    return nfc(kept)


def bare_key(text: str) -> str:
    """Lookup key: lowercase, stress marks off, edge punctuation off."""
    text = strip_stress(text).lower().replace("’", "'").replace("ʼ", "'")
    start = 0
    end = len(text)
    while start < end and not text[start].isalpha() and text[start] not in "'":
        start += 1
    while end > start and not text[end - 1].isalpha():
        end -= 1
    return text[start:end].strip("'")


def clean_form(text: str) -> str:
    """Canonical spelling without surrounding punctuation, in NFC."""
    text = nfc(text).strip().replace("’", "'").replace("ʼ", "'")
    start = 0
    end = len(text)
    while start < end and not text[start].isalpha() and text[start] not in "'":
        start += 1
    while end > start and not text[end - 1].isalpha():
        end -= 1
    return text[start:end]


def _vowel_marks(marked: str) -> list[str | None]:
    """One entry per a/e/i/o/u: 'acute', 'grave', 'circumflex', or None."""
    decomposed = unicodedata.normalize("NFD", marked)
    found: list[str | None] = []
    index = 0
    chars = list(decomposed)
    while index < len(chars):
        ch = chars[index]
        if unicodedata.category(ch).startswith("M"):
            index += 1
            continue
        nxt = index + 1
        kind: str | None = None
        while nxt < len(chars) and unicodedata.category(chars[nxt]).startswith("M"):
            mark = chars[nxt]
            if mark == CIRCUMFLEX:
                kind = "circumflex"
            elif mark == GRAVE and kind != "circumflex":
                kind = "grave"
            elif mark == ACUTE and kind is None:
                kind = "acute"
            nxt += 1
        if ch.lower() in VOWELS:
            found.append(kind)
        index = nxt
    return found


def classify_marked(marked: str) -> tuple[str, int, str]:
    """Return `(stress, glottal, class)` for a written form.

    `stress` is `penult` or `final`. `glottal` is 0 or 1. `class` is
    `malumay`, `mabilis`, `malumi`, or `maragsa`.
    """
    marks = _vowel_marks(marked)
    if not marks:
        return "penult", 0, "malumay"
    kinds = [kind for kind in marks if kind]
    if "circumflex" in kinds:
        return "final", 1, "maragsa"
    if "grave" in kinds:
        stress = "final" if len(marks) <= 1 else "penult"
        return stress, 1, "malumi"
    if "acute" in kinds:
        index = max(i for i, kind in enumerate(marks) if kind == "acute")
        if index == len(marks) - 1:
            return "final", 0, "mabilis"
        return "penult", 0, "malumay"
    stress = "final" if len(marks) <= 1 else "penult"
    return stress, 0, "malumay"


def class_rank(stress_class: str) -> int:
    return _CLASS_ORDER.get(stress_class, 9)


def _latin_letter(ch: str) -> bool:
    return ch.isalpha() and "LATIN" in unicodedata.name(ch, "")


def syllables_from_parts(parts: list[str], bare: str) -> str:
    """Dot-separated syllables from Wiktionary hyphenation parts, or ""."""
    segments: list[str] = []
    for part in parts:
        for bit in str(part).split(HYPHEN_POINT):
            bit = strip_stress(bit).strip().strip(".").lower()
            if not bit:
                continue
            if any(ch.isdigit() for ch in bit):
                return ""
            if any(ch.isalpha() and not _latin_letter(ch) for ch in bit):
                return ""
            segments.append(bit)
    if not segments:
        return ""
    joined = "".join(ch for seg in segments for ch in seg if _latin_letter(ch))
    expected = "".join(ch for ch in bare.lower() if _latin_letter(ch))
    if joined != expected:
        return ""
    return ".".join(segments)


def naive_syllables(bare: str) -> str:
    """Onset-maximizing fallback when hyphenation is missing or mismatched."""
    letters = "".join(ch for ch in bare.lower() if ch.isalpha() or ch == "ñ")
    if not letters:
        return bare.lower()
    vowel_at = [i for i, ch in enumerate(letters) if ch in SYLLABLE_VOWELS]
    if not vowel_at:
        return letters
    parts: list[str] = []
    start = 0
    for nth, index in enumerate(vowel_at):
        if nth == len(vowel_at) - 1:
            parts.append(letters[start:])
            break
        parts.append(letters[start : index + 1])
        start = index + 1
    return ".".join(parts)


def join_vowelless(syllables: str) -> str:
    """Attach a piece with no vowel to the next syllable, or the previous one.

    Wiktionary sometimes splits `mga` as `m.ga` and `bay` as `ba.y`.
    """
    parts = [part for part in syllables.split(".") if part]
    if len(parts) < 2:
        return syllables
    index = 0
    while index < len(parts):
        if any(ch in SYLLABLE_VOWELS for ch in parts[index]):
            index += 1
            continue
        if index + 1 < len(parts):
            parts[index + 1] = parts[index] + parts[index + 1]
            del parts[index]
            continue
        if index > 0:
            parts[index - 1] = parts[index - 1] + parts[index]
            del parts[index]
            continue
        index += 1
    return ".".join(parts)


def syllable_string(bare: str, hyphenations: list[dict] | None) -> str:
    for item in hyphenations or []:
        parts = item.get("parts") or []
        if isinstance(parts, str):
            parts = [parts]
        rendered = syllables_from_parts(list(parts), bare)
        if rendered:
            return join_vowelless(rendered)
    return join_vowelless(naive_syllables(bare))


def _letter_stresses(marked: str) -> list[tuple[str, str]]:
    """`(base_lower, combining stress marks)` for each letter."""
    decomposed = unicodedata.normalize("NFD", marked)
    found: list[tuple[str, str]] = []
    index = 0
    chars = list(decomposed)
    while index < len(chars):
        ch = chars[index]
        if unicodedata.category(ch).startswith("M"):
            index += 1
            continue
        nxt = index + 1
        stresses: list[str] = []
        while nxt < len(chars) and unicodedata.category(chars[nxt]).startswith("M"):
            if chars[nxt] in STRESS_MARKS:
                stresses.append(chars[nxt])
            nxt += 1
        if unicodedata.category(ch).startswith("L"):
            found.append((ch.lower(), "".join(stresses)))
        index = nxt
    return found


def apply_stress(surface: str, marked: str) -> str:
    """Copy tuldik from `marked` onto `surface`, preserving surface case.

    Non-letters in `surface` (hyphens, apostrophes) stay put. If the letter
    sequences differ, fall back to recasing `marked` as a whole.
    """
    marked_letters = _letter_stresses(marked)
    decomposed = unicodedata.normalize("NFD", surface)
    chars = list(decomposed)
    surface_letters: list[str] = []
    index = 0
    while index < len(chars):
        ch = chars[index]
        if unicodedata.category(ch).startswith("M"):
            index += 1
            continue
        nxt = index + 1
        while nxt < len(chars) and unicodedata.category(chars[nxt]).startswith("M"):
            nxt += 1
        if unicodedata.category(ch).startswith("L"):
            surface_letters.append(ch)
        index = nxt
    if [ch.lower() for ch in surface_letters] != [base for base, _ in marked_letters]:
        return _recase(surface, marked)

    out: list[str] = []
    letter_index = 0
    index = 0
    while index < len(chars):
        ch = chars[index]
        if unicodedata.category(ch).startswith("M"):
            index += 1
            continue
        nxt = index + 1
        others: list[str] = []
        while nxt < len(chars) and unicodedata.category(chars[nxt]).startswith("M"):
            if chars[nxt] not in STRESS_MARKS:
                others.append(chars[nxt])
            nxt += 1
        out.append(ch)
        out.extend(others)
        if unicodedata.category(ch).startswith("L"):
            out.append(marked_letters[letter_index][1])
            letter_index += 1
        index = nxt
    return nfc("".join(out))


def _recase(surface: str, marked: str) -> str:
    letters = [ch for ch in surface if ch.isalpha()]
    if letters and all(ch.isupper() for ch in letters):
        return nfc(marked.upper())
    if letters and letters[0].isupper() and all(not ch.isupper() for ch in letters[1:]):
        lower = marked.lower()
        for index, ch in enumerate(lower):
            if ch.isalpha():
                return nfc(lower[:index] + ch.upper() + lower[index + 1 :])
    return nfc(marked.lower())


def split_edges(token: str) -> tuple[str, str, str]:
    """Split a whitespace token into prefix punctuation, core, suffix punctuation.

    Internal hyphens and apostrophes stay in the core (`mag-aaral`, `'yan`).
    """
    start = 0
    end = len(token)
    while start < end and not token[start].isalpha() and token[start] not in _APOSTROPHES:
        start += 1
    while end > start and not token[end - 1].isalpha():
        end -= 1
    core = token[start:end]
    if not any(ch.isalpha() for ch in core):
        return token, "", ""
    return token[:start], core, token[end:]


def tokenize(text: str) -> list[str]:
    """Whitespace and non-whitespace runs, so spacing survives a rebuild."""
    return _TOKEN.findall(text)
