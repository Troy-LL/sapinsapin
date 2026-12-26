"""Local, native-reviewed Boses pronunciations. No corpus or model dependency."""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections import defaultdict
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

# Preserve separators as tokens: "puno na" does not match "puno, na" or
# "puno. Na". Treat reduplications/contractions as words, not substrings.
_LETTERS = r"[\w\u0300-\u036f]+"
_WORD = re.compile(rf"{_LETTERS}(?:[-‐‑'’]{_LETTERS})*")
_TOKEN = re.compile(rf"{_WORD.pattern}|[^\S\r\n]+|.", re.DOTALL)
_TULDIK = {"\u0300", "\u0301", "\u0302"}


def _key(value: str) -> str:
    return unicodedata.normalize("NFC", value).lower()


def contains_context(text: str, phrase: str) -> bool:
    """Whole-token, exact (including case) substring check for source provenance."""
    tokens, wanted = _TOKEN.findall(text), _TOKEN.findall(phrase)
    return bool(wanted) and any(tokens[i:i + len(wanted)] == wanted for i in range(len(tokens)))


def strip_tuldik(value: str) -> str:
    return unicodedata.normalize("NFC", "".join(
        c for c in unicodedata.normalize("NFD", value) if c not in _TULDIK
    ))


@dataclass(frozen=True)
class Review:
    word: str
    context: str
    meaning: str
    syllables: str  # dot-separated, in spoken order
    stressed_syllable: int  # one-based
    final_glottal_stop: bool
    rendering: str  # the single word actually checked with Boses
    reviewer: str
    source: dict  # provenance only; never used as evidence of pronunciation
    native_confirmed_meaning_context: bool
    native_confirmed_boses: bool

    def checked_context(self) -> tuple[tuple[str, ...], int]:
        if self.native_confirmed_meaning_context is not True or self.native_confirmed_boses is not True:
            raise ValueError("Both native meaning/context and Boses listening confirmations are required")
        for value in (self.word, self.context, self.meaning, self.syllables, self.rendering, self.reviewer):
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError("Review fields must be nonempty text without outside whitespace")
        if not isinstance(self.source, dict) or not self.source:
            raise ValueError("Record a source for the review")
        if type(self.final_glottal_stop) is not bool:
            raise ValueError("Explicitly mark the final glottal stop present or absent")
        word = _key(self.word)
        if not word.isalpha() or word != strip_tuldik(word):
            raise ValueError("Use an unmarked single target word")
        syllables = _key(self.syllables).split(".")
        if not all(s.isalpha() for s in syllables) or "".join(syllables) != word:
            raise ValueError("Dot-separated syllables must spell the target word")
        if type(self.stressed_syllable) is not int or not 1 <= self.stressed_syllable <= len(syllables):
            raise ValueError("The stressed syllable must index a syllable, starting at 1")
        # A listener can approve emphasis, syllable separators, a glottal cue
        # or no change. Never insert a new word or drop/change letters.
        letters = strip_tuldik(self.rendering).replace("-", "").removesuffix("'")
        if _key(letters) != word or not re.fullmatch(r"[^\W\d_]+(?:-[^\W\d_]+)*'?",
                                                     unicodedata.normalize("NFC", self.rendering)):
            raise ValueError("The Boses rendering must preserve the target word's letters")
        if len(self.context.splitlines()) != 1:
            raise ValueError("A context cannot span lines")
        tokens = tuple(map(_key, _TOKEN.findall(self.context)))
        if tokens.count(word) != 1 or not any(t != word and any(c.isalpha() for c in t) for t in tokens):
            raise ValueError("Use one occurrence of the target and at least one other context word")
        return tokens, tokens.index(word)


def add_review(dictionary: Path, review: Review) -> None:
    """Atomically append a review. Replaying the same review is a no-op."""
    review.checked_context()
    payload = json.dumps(asdict(review), ensure_ascii=False, sort_keys=True)
    dictionary.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(dictionary)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS reviewed (payload TEXT NOT NULL UNIQUE)")
        conn.execute("INSERT OR IGNORE INTO reviewed VALUES (?)", (payload,))


def reviews(dictionary: Path) -> list[Review]:
    if not dictionary.exists():
        return []
    with closing(sqlite3.connect(dictionary.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        # A first writer can have created the SQLite file without committing
        # its schema yet. Treat a still-empty database as an empty dictionary.
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1").fetchone():
            return []
        return [Review(**json.loads(row[0])) for row in conn.execute("SELECT payload FROM reviewed")]


def _render(review: Review, original: str, reviewed_spelling: str) -> str:
    rendered = unicodedata.normalize("NFC", review.rendering)
    base = strip_tuldik(rendered)
    if _key(base) == _key(review.word) and (
        base.islower() or base.istitle() or base == unicodedata.normalize("NFC", reviewed_spelling)
    ):
        # Diacritics alone: preserve the caller's case, even in mixed-case
        # text. An unaccented control is byte-for-byte unchanged.
        if rendered == base:
            return original
        return "".join(c.upper() if o.isupper() else c.lower()
                       for o, c in zip(unicodedata.normalize("NFC", original), rendered))
    # Hyphens and unusual capitalization may be meaningful to this voice.
    # Never invent a case-transformed version of a listener's acoustic cue.
    return rendered if original == reviewed_spelling else original


def _resolve(text: str, dictionary: Path):
    rules = defaultdict(list)
    for review in reviews(dictionary):
        phrase, target = review.checked_context()
        rules[phrase[0]].append((phrase, target, review, _TOKEN.findall(review.context)[target]))
    tokens = _TOKEN.findall(text)
    keys = tuple(map(_key, tokens))
    decisions = defaultdict(set)
    for i, key in enumerate(keys):
        for phrase, target, review, spelling in rules.get(key, ()):
            if keys[i:i + len(phrase)] == phrase:
                pos = i + target
                decisions[pos].add((_key(review.meaning), _key(review.syllables),
                                    review.stressed_syllable, review.final_glottal_stop,
                                    _render(review, tokens[pos], spelling)))
    # Never choose by insertion order or phrase length. A contradiction at
    # one position doesn't suppress independently reviewed words elsewhere.
    return tokens, {pos: next(iter(options)) for pos, options in decisions.items() if len(options) == 1}


def prepare(text: str, dictionary: Path) -> str:
    """Apply unambiguous, reviewed contexts; otherwise return the original text."""
    tokens, decisions = _resolve(text, dictionary)
    for pos, decision in decisions.items():
        tokens[pos] = decision[-1]
    return "".join(tokens)


def reading_for(text: str, target: str, dictionary: Path) -> str | None:
    """Lexical reading for the blind text test, independent of Boses respelling."""
    tokens, decisions = _resolve(text, dictionary)
    matches = [i for i, t in enumerate(tokens) if _key(t) == _key(target)]
    if len(matches) != 1 or matches[0] not in decisions:
        return None
    _, syllables, stressed, glottal, _ = decisions[matches[0]]
    parts = syllables.split(".")
    for index, syllable in enumerate(parts):
        marked = index == stressed - 1
        final_stop = index == len(parts) - 1 and glottal
        if not (marked or final_stop):
            continue
        vowels = list(re.finditer("[aeiou]", syllable))
        if len(vowels) != 1:
            return None  # a syllable without a unique vowel needs lexical annotation
        offset = vowels[0].end()
        accent = "\u0302" if marked and final_stop else "\u0300" if final_stop else "\u0301"
        parts[index] = syllable[:offset] + accent + syllable[offset:]
    return unicodedata.normalize("NFC", "".join(parts))
