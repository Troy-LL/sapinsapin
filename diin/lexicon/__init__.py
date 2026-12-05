"""Stress lexicon: bare word to tuldik candidates.

Load `data/lexicon/diin.tsv`. `lookup` returns one candidate per stressed
spelling (sense glosses joined). `mark_unambiguous` writes tuldik only when
that list has a single spelling and leaves homographs for the LLM step.

Columns follow `docs/training.md`, plus `pos` and `ipa`. Rows whose `source`
starts with `native:` or `elder:` replace `wiktionary` rows for the same
`word` and `marked`.
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from pathlib import Path

from diin.lexicon.orthography import (
    apply_stress,
    bare_key,
    class_rank,
    nfc,
    split_edges,
    tokenize,
)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "lexicon" / "diin.tsv"

COLUMNS = (
    "word",
    "marked",
    "syllables",
    "stress",
    "glottal",
    "class",
    "gloss",
    "lang",
    "source",
    "audio",
    "pos",
    "ipa",
)


def is_living(source: str) -> bool:
    lowered = source.strip().lower()
    return lowered.startswith("native:") or lowered.startswith("elder:")


@dataclass(frozen=True)
class Candidate:
    word: str
    marked: str
    syllables: str
    stress: str
    glottal: bool
    stress_class: str
    gloss: str
    lang: str
    source: str
    audio: str = ""
    pos: str = ""
    ipa: str = ""

    def as_dict(self) -> dict:
        data = asdict(self)
        data["class"] = data.pop("stress_class")
        data["glottal"] = self.glottal
        return data


@dataclass(frozen=True)
class Change:
    index: int
    surface: str
    marked: str
    word: str
    stress: str
    glottal: bool
    stress_class: str
    source: str
    gloss: str
    pos: str
    candidates: tuple[str, ...]

    def as_dict(self) -> dict:
        data = asdict(self)
        data["class"] = data.pop("stress_class")
        data["candidates"] = list(self.candidates)
        return data


@dataclass(frozen=True)
class Ambiguity:
    index: int
    surface: str
    word: str
    candidates: tuple[Candidate, ...]

    def as_dict(self) -> dict:
        return {
            "index": self.index,
            "surface": self.surface,
            "word": self.word,
            "candidates": [candidate.as_dict() for candidate in self.candidates],
        }


@dataclass(frozen=True)
class Missing:
    index: int
    surface: str
    word: str

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class MarkResult:
    text: str
    marked: str
    changed: tuple[Change, ...]
    ambiguous: tuple[Ambiguity, ...]
    missing: tuple[Missing, ...] = ()

    def as_dict(self) -> dict:
        return {
            "text": self.text,
            "marked": self.marked,
            "changed": [item.as_dict() for item in self.changed],
            "ambiguous": [item.as_dict() for item in self.ambiguous],
            "missing": [item.as_dict() for item in self.missing],
        }


def _merge_rows(rows: list[dict]) -> Candidate:
    glosses: list[str] = []
    parts_of_speech: list[str] = []
    sources: list[str] = []
    audio = ""
    ipa = ""
    for row in rows:
        for piece in str(row.get("gloss") or "").split("|"):
            text = piece.strip()
            if text and text not in glosses:
                glosses.append(text)
        pos = str(row.get("pos") or "").strip()
        if pos and pos not in parts_of_speech:
            parts_of_speech.append(pos)
        source = str(row.get("source") or "").strip()
        if source and source not in sources:
            sources.append(source)
        if not audio and str(row.get("audio") or "").strip():
            audio = str(row.get("audio")).strip()
        if not ipa and str(row.get("ipa") or "").strip():
            ipa = str(row.get("ipa")).strip()
    living = [source for source in sources if is_living(source)]
    primary = next((row for row in rows if is_living(str(row.get("source") or ""))), rows[0])
    gloss = " | ".join(glosses[:6])
    if len(gloss) > 240:
        gloss = gloss[:237].rstrip() + "..."
    glottal_raw = str(primary.get("glottal") or "0").strip().lower()
    return Candidate(
        word=str(primary.get("word") or ""),
        marked=nfc(str(primary.get("marked") or "")),
        syllables=str(primary.get("syllables") or ""),
        stress=str(primary.get("stress") or ""),
        glottal=glottal_raw in {"1", "true", "yes"},
        stress_class=str(primary.get("class") or primary.get("stress_class") or ""),
        gloss=gloss,
        lang=str(primary.get("lang") or ""),
        source=living[0] if living else (sources[0] if sources else ""),
        audio=audio,
        pos=", ".join(parts_of_speech),
        ipa=ipa,
    )


def _prepare(rows: list[dict]) -> dict[str, tuple[Candidate, ...]]:
    living_pairs = {
        (str(row.get("word") or ""), nfc(str(row.get("marked") or "")))
        for row in rows
        if is_living(str(row.get("source") or ""))
    }
    grouped: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        word = str(row.get("word") or "")
        marked = nfc(str(row.get("marked") or ""))
        if (word, marked) in living_pairs and not is_living(str(row.get("source") or "")):
            continue
        grouped.setdefault((word, marked), []).append(row)
    by_word: dict[str, list[Candidate]] = {}
    for items in grouped.values():
        candidate = _merge_rows(items)
        if not candidate.word or not candidate.marked:
            continue
        by_word.setdefault(candidate.word, []).append(candidate)
    prepared: dict[str, tuple[Candidate, ...]] = {}
    for word, candidates in by_word.items():
        ordered = tuple(sorted(candidates, key=lambda item: (class_rank(item.stress_class), item.marked, item.pos)))
        prepared[word] = ordered
    return prepared


class Lexicon:
    def __init__(self, by_word: dict[str, tuple[Candidate, ...]]):
        self._by_word = by_word

    @classmethod
    def load(cls, path: Path | str | None = None) -> Lexicon:
        source = Path(path) if path is not None else DEFAULT_PATH
        with source.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle, delimiter="\t"))
        return cls(_prepare(rows))

    @classmethod
    def from_rows(cls, rows: list[dict]) -> Lexicon:
        return cls(_prepare(rows))

    def __len__(self) -> int:
        return sum(len(items) for items in self._by_word.values())

    def lookup(self, word: str) -> list[Candidate]:
        key = bare_key(word)
        if not key:
            return []
        return list(self._by_word.get(key, ()))

    def is_ambiguous(self, word: str) -> bool:
        return len({item.marked for item in self.lookup(word)}) >= 2

    def mark_unambiguous(self, text: str) -> MarkResult:
        pieces = tokenize(text)
        changed: list[Change] = []
        ambiguous: list[Ambiguity] = []
        missing: list[Missing] = []
        rebuilt: list[str] = []
        index = 0
        for piece in pieces:
            if piece.isspace():
                rebuilt.append(piece)
                continue
            prefix, core, suffix = split_edges(piece)
            key = bare_key(core) if core else ""
            if not key:
                rebuilt.append(piece)
                index += 1
                continue
            candidates = self.lookup(key)
            forms = {item.marked for item in candidates}
            if not candidates:
                missing.append(Missing(index=index, surface=piece, word=key))
                rebuilt.append(piece)
            elif len(forms) >= 2:
                ambiguous.append(
                    Ambiguity(index=index, surface=piece, word=key, candidates=tuple(candidates))
                )
                rebuilt.append(piece)
            else:
                chosen = candidates[0]
                new_core = apply_stress(core, chosen.marked)
                rendered = nfc(prefix + new_core + suffix)
                rebuilt.append(rendered)
                if rendered != piece:
                    changed.append(
                        Change(
                            index=index,
                            surface=piece,
                            marked=rendered,
                            word=key,
                            stress=chosen.stress,
                            glottal=chosen.glottal,
                            stress_class=chosen.stress_class,
                            source=chosen.source,
                            gloss=chosen.gloss,
                            pos=chosen.pos,
                            candidates=tuple(item.marked for item in candidates),
                        )
                    )
            index += 1
        return MarkResult(
            text=text,
            marked="".join(rebuilt),
            changed=tuple(changed),
            ambiguous=tuple(ambiguous),
            missing=tuple(missing),
        )


_default: Lexicon | None = None


def load(path: Path | str | None = None) -> Lexicon:
    return Lexicon.load(path)


def default_lexicon() -> Lexicon:
    global _default
    if _default is None:
        _default = Lexicon.load()
    return _default


def lookup(word: str, lexicon: Lexicon | None = None) -> list[Candidate]:
    book = lexicon if lexicon is not None else default_lexicon()
    return book.lookup(word)


def is_ambiguous(word: str, lexicon: Lexicon | None = None) -> bool:
    book = lexicon if lexicon is not None else default_lexicon()
    return book.is_ambiguous(word)


def mark_unambiguous(text: str, lexicon: Lexicon | None = None) -> MarkResult:
    book = lexicon if lexicon is not None else default_lexicon()
    return book.mark_unambiguous(text)
