"""Tagalog/Taglish text normalization and a rule-based phonemizer.

The same functions feed training and the local CPU voice. Unmarked words get
the usual written default: stress on the penultimate vowel, no glottal stop.
Tuldik and a hyphenated capital syllable override that. This is orthography,
not a measured pronunciation of every word.
"""

from __future__ import annotations

import re
import unicodedata

# Id 0 is the batch pad. It is never emitted for real text.
PHONEMES: tuple[str, ...] = (
    "<pad>",
    "~",
    "a", "e", "i", "o", "u",
    "A", "E", "I", "O", "U",
    "q",
    "b", "k", "d", "g", "h", "l", "m", "n", "N", "p", "r", "s", "t", "w", "y",
    "f", "v", "z", "j", "S", "C",
)
PHONEME_ID = {phoneme: index for index, phoneme in enumerate(PHONEMES)}
assert len(PHONEME_ID) == len(PHONEMES)

_VOWELS = set("aeiou")
_STRESS_MARK = {"\u0301": "acute", "\u0300": "grave", "\u0302": "circumflex"}
_ONES = (
    "sero", "isa", "dalawa", "tatlo", "apat", "lima", "anim", "pito", "walo", "siyam",
)
_TEENS = (
    "sampu", "labing-isa", "labindalawa", "labintatlo", "labing-apat", "labinlima",
    "labing-anim", "labimpito", "labing-walo", "labinsiyam",
)
_TENS = (
    "", "", "dalawampu", "tatlumpu", "apatnapu", "limampu",
    "animnapu", "pitumpu", "walumpu", "siyamnapu",
)
_TOKEN = re.compile(
    r"[A-Za-zÀ-ÖØ-öø-ÿÑñ]+(?:[-'’][A-Za-zÀ-ÖØ-öø-ÿÑñ]+)*['’]?"
    r"|[.,!?;:…]+"
    r"|[^\s]",
    re.UNICODE,
)
_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(%)?(?![\w.])")


def _under_hundred(value: int) -> str:
    if value < 10:
        return _ONES[value]
    if value < 20:
        return _TEENS[value - 10]
    tens, ones = divmod(value, 10)
    if ones == 0:
        return _TENS[tens]
    return f"{_TENS[tens]}'t {_ONES[ones]}"


def _under_thousand(value: int) -> str:
    hundreds, rest = divmod(value, 100)
    parts = []
    if hundreds == 1:
        parts.append("isang daan")
    elif hundreds:
        parts.append(f"{_ONES[hundreds]}ng daan")
    if rest:
        parts.append(_under_hundred(rest))
    if hundreds and rest:
        return f"{parts[0]} at {parts[1]}"
    return " ".join(parts)


def cardinal(value: int) -> str:
    """Filipino cardinal for 0..999_999_999. Larger values are read as digits."""
    if value < 0:
        raise ValueError("cardinal() expects a non-negative integer")
    if value > 999_999_999:
        return " ".join(_ONES[int(digit)] for digit in str(value))
    if value == 0:
        return "sero"
    millions, rest = divmod(value, 1_000_000)
    thousands, below = divmod(rest, 1000)
    parts = []
    if millions == 1:
        parts.append("isang milyon")
    elif millions:
        parts.append(f"{_under_thousand(millions)}ng milyon")
    if thousands == 1:
        parts.append("isang libo")
    elif thousands:
        parts.append(f"{_under_thousand(thousands)}ng libo")
    if below:
        parts.append(_under_thousand(below))
    return " ".join(parts)


def _replace_number(match: re.Match[str]) -> str:
    raw, percent = match.group(1), match.group(2)
    if "," in raw:
        spoken = cardinal(int(raw.replace(",", "")))
    elif "." in raw:
        whole, frac = raw.split(".", 1)
        spoken = cardinal(int(whole or "0")) + " punto " + " ".join(_ONES[int(d)] for d in frac)
    else:
        spoken = cardinal(int(raw))
    return spoken + (" porsiyento" if percent else "")


def normalize_tagalog(text: str) -> str:
    """Expand numbers and elided 'y / 't. Keep tuldik and capital stress marks."""
    text = unicodedata.normalize("NFC", text).replace("’", "'")
    text = text.replace("—", ", ").replace("–", "-").replace("…", ".")
    text = _NUMBER.sub(_replace_number, text)
    text = re.sub(r"(?<=\w)'y\b", " ay", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<=\w)'t\b", "t", text, flags=re.IGNORECASE)
    return text


def _consonant_units(text: str) -> list[str]:
    units = []
    index = 0
    while index < len(text):
        pair = text[index:index + 2]
        if pair in ("ng", "ch", "sh"):
            units.append(pair)
            index += 2
        else:
            units.append(text[index])
            index += 1
    return units


def _syllabify(letters: str) -> list[str]:
    nuclei = [index for index, char in enumerate(letters) if char in _VOWELS]
    if not nuclei:
        return [letters] if letters else []
    syllables = []
    start = 0
    for position, nucleus in enumerate(nuclei):
        if position + 1 == len(nuclei):
            syllables.append(letters[start:])
            break
        between = letters[nucleus + 1:nuclei[position + 1]]
        units = _consonant_units(between)
        if len(units) <= 1:
            syllables.append(letters[start:nucleus + 1])
            start = nucleus + 1
        else:
            coda = sum(len(unit) for unit in units[:-1])
            syllables.append(letters[start:nucleus + 1 + coda])
            start = nucleus + 1 + coda
    return syllables


def _map_consonant(text: str, index: int) -> tuple[list[str], int]:
    pair = text[index:index + 2]
    if pair == "ng":
        return ["N"], 2
    if pair == "ch":
        return ["C"], 2
    if pair == "sh":
        return ["S"], 2
    char = text[index]
    nxt = text[index + 1] if index + 1 < len(text) else ""
    if char == "c":
        return (["s"] if nxt in "ei" else ["k"]), 1
    if char == "q":
        return ["k"], 1
    if char == "x":
        return ["k", "s"], 1
    if char == "ñ":
        return ["n", "y"], 1
    if char in "bcdfghjklmnpqrstvwyz":
        return [char if char != "j" else "j"], 1
    return [], 1


def _emit_syllable(syllable: str, *, stressed: bool, glottal: bool) -> list[str]:
    phonemes = []
    index = 0
    while index < len(syllable):
        char = syllable[index]
        if char in _VOWELS:
            phonemes.append(char.upper() if stressed else char)
            if glottal:
                phonemes.append("q")
            index += 1
            continue
        mapped, consumed = _map_consonant(syllable, index)
        phonemes.extend(mapped)
        index += consumed
    collapsed = []
    for phoneme in phonemes:
        if collapsed and phoneme == collapsed[-1] and phoneme not in _VOWELS and phoneme.lower() not in _VOWELS:
            continue
        collapsed.append(phoneme)
    return collapsed


def _letters_and_marks(token: str) -> tuple[str, list[str | None], bool]:
    glottal_apostrophe = token.endswith("'")
    decomposed = unicodedata.normalize("NFD", token.lower().rstrip("'"))
    letters: list[str] = []
    marks: list[str | None] = []
    for char in decomposed:
        if char in _STRESS_MARK:
            if marks:
                marks[-1] = _STRESS_MARK[char]
            continue
        if char == "\u0303" and letters and letters[-1] == "n":
            letters[-1] = "ñ"
            continue
        if char.isalpha() or char == "ñ":
            letters.append(char)
            marks.append(None)
    return "".join(letters), marks, glottal_apostrophe


def _word_phonemes(token: str) -> list[str]:
    parts = re.split(r"[-‐‑]", token)
    stress_respell = (
        len(parts) > 1
        and any(part.isalpha() and part.isupper() for part in parts)
        and any(part.isalpha() and not part.isupper() for part in parts)
    )
    if stress_respell:
        stress_at = next(index for index, part in enumerate(parts) if part.isalpha() and part.isupper())
        letters = "".join(part.lower() for part in parts if part.isalpha() or part.lower() == "ñ")
        syllables = _syllabify(letters)
        if not syllables:
            return []
        stress_at = min(stress_at, len(syllables) - 1)
        phonemes = []
        for index, syllable in enumerate(syllables):
            phonemes.extend(_emit_syllable(syllable, stressed=index == stress_at, glottal=False))
        return phonemes

    letters, marks, glottal_apostrophe = _letters_and_marks(token)
    syllables = _syllabify(letters)
    if not syllables:
        mapped, _ = _map_consonant(letters, 0) if letters else ([], 0)
        # A vowelless function word such as "ng".
        phonemes = []
        index = 0
        while index < len(letters):
            piece, consumed = _map_consonant(letters, index)
            phonemes.extend(piece)
            index += max(consumed, 1)
        return phonemes

    vowel_at = [index for index, char in enumerate(letters) if char in _VOWELS]
    syllable_of = {}
    cursor = 0
    for syllable_index, syllable in enumerate(syllables):
        count = sum(char in _VOWELS for char in syllable)
        for _ in range(count):
            syllable_of[vowel_at[cursor]] = syllable_index
            cursor += 1
    acute = [syllable_of[index] for index, mark in enumerate(marks)
             if mark in ("acute", "circumflex") and index in syllable_of]
    glottal_syllables = {syllable_of[index] for index, mark in enumerate(marks)
                         if mark in ("grave", "circumflex") and index in syllable_of}
    if glottal_apostrophe and vowel_at:
        glottal_syllables.add(syllable_of[vowel_at[-1]])
    if acute:
        stress_at = acute[-1]
    elif any(mark == "grave" for mark in marks) and vowel_at:
        grave_syllable = max(syllable_of[index] for index, mark in enumerate(marks) if mark == "grave")
        stress_at = max(0, grave_syllable - 1)
    else:
        stress_at = max(0, len(syllables) - 2) if len(syllables) > 1 else 0
    phonemes = []
    for index, syllable in enumerate(syllables):
        phonemes.extend(_emit_syllable(
            syllable, stressed=index == stress_at, glottal=index in glottal_syllables,
        ))
    return phonemes


def duration_weight(phoneme: str) -> float:
    if phoneme == "~":
        return 1.8
    if phoneme in "AEIOU":
        return 1.55
    if phoneme in "aeiou":
        return 1.25
    if phoneme == "q":
        return 0.55
    return 0.8


def phonemize(text: str) -> list[str]:
    """Phoneme symbols for one utterance, without the pad id."""
    normalized = normalize_tagalog(text).replace("\n", ". ")
    phonemes: list[str] = []
    for token in _TOKEN.findall(normalized):
        if token.isspace():
            continue
        if re.fullmatch(r"[.!?]+", token):
            phonemes.extend(("~", "~"))
        elif re.fullmatch(r"[,;:]+", token):
            phonemes.append("~")
        else:
            phonemes.extend(_word_phonemes(token))
    return [phoneme for phoneme in phonemes if phoneme in PHONEME_ID]


def phoneme_ids(text: str) -> list[int]:
    ids = [PHONEME_ID[phoneme] for phoneme in phonemize(text)]
    if not ids:
        raise ValueError("Nothing to speak after Tagalog text normalization.")
    return ids
