"""Light text tweaks before SpeechT5 (tokenizer keeps commas)."""

import re

_STRESS_SPELL = re.compile(r"^[A-Za-záéíóúñÁÉÍÓÚÑ]*-[A-ZÁÉÍÓÚÑ]{2,}")


def stress_comma_after_first_word(text: str) -> str:
    """Insert a short pause after a hyphen+CAPS respelled first word (pi-TO, bu-HAY)."""
    words = (text or "").split()
    if not words:
        return text
    first = words[0].rstrip(",.")
    if _STRESS_SPELL.match(first):
        words[0] = first + ","
    return " ".join(words)