"""One phonetic key for Telugu, Devanagari and Latin text.

Unicode lays out the Indic blocks in parallel, so a consonant sits at the same offset in
Telugu, Devanagari, Odia, Kannada... One table therefore covers them all. Vowel length,
aspiration and retroflexion are collapsed because recognisers spell them inconsistently
("నంబర్"/"నంబరు", "టూ"/"టుూ", "पाँच"/"पांच").
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

_CONSONANTS = {
    0x15: "k", 0x16: "k", 0x17: "g", 0x18: "g", 0x19: "n", 0x1A: "c", 0x1B: "c", 0x1C: "j", 0x1D: "j",
    0x1E: "n", 0x1F: "t", 0x20: "t", 0x21: "d", 0x22: "d", 0x23: "n", 0x24: "t", 0x25: "t", 0x26: "d",
    0x27: "d", 0x28: "n", 0x29: "n", 0x2A: "p", 0x2B: "p", 0x2C: "b", 0x2D: "b", 0x2E: "m", 0x2F: "y",
    0x30: "r", 0x31: "r", 0x32: "l", 0x33: "l", 0x34: "l", 0x35: "v", 0x36: "s", 0x37: "s", 0x38: "s", 0x39: "h",
}  # fmt: skip
_VOWELS = {
    0x05: "a", 0x06: "a", 0x07: "i", 0x08: "i", 0x09: "u", 0x0A: "u", 0x0B: "ru", 0x0D: "e", 0x0E: "e",
    0x0F: "e", 0x10: "ai", 0x11: "o", 0x12: "o", 0x13: "o", 0x14: "au",
}  # fmt: skip
_SIGNS = {
    0x3E: "a", 0x3F: "i", 0x40: "i", 0x41: "u", 0x42: "u", 0x43: "ru", 0x45: "e", 0x46: "e", 0x47: "e",
    0x48: "ai", 0x49: "o", 0x4A: "o", 0x4B: "o", 0x4C: "au",
}  # fmt: skip
_VIRAMA, _NUKTA = 0x4D, 0x3C


@lru_cache(maxsize=50_000)
def key(word: str) -> str:
    """Phonetic key of one word. Equal keys mean "the same word, spelled differently"."""
    out: list[str] = []
    pending = False  # a consonant still carrying its inherent vowel
    for ch in unicodedata.normalize("NFC", word.lower()):
        code = ord(ch)
        if 0x0900 <= code <= 0x0D7F:
            off = (code - 0x0900) % 0x80
            if off in _CONSONANTS:
                if pending:
                    out.append("a")
                out.append(_CONSONANTS[off])
                pending = True
                continue
            if off == _NUKTA:
                continue
            if off in _SIGNS:
                out.append(_SIGNS[off])
            elif off == _VIRAMA:
                pass
            else:
                if pending:
                    out.append("a")
                if off in _VOWELS:
                    out.append(_VOWELS[off])
                elif off in (0x01, 0x02):
                    out.append("n")
                elif off == 0x03:
                    out.append("h")
                elif 0x66 <= off <= 0x6F:
                    out.append(str(off - 0x66))
            pending = False
        else:
            if pending:
                out.append("a")
                pending = False
            if ch.isalnum():
                out.append(ch)
    # A trailing inherent vowel is silent in Hindi and unstable in recogniser output: drop it.
    return re.sub(r"(.)\1+", r"\1", "".join(out)) if not word.isdigit() else word


def tokens(text: str) -> list[str]:
    """Split text into words, dropping punctuation but keeping Indic marks."""
    return re.findall(r"[0-9A-Za-z\u0900-\u0D7F]+", unicodedata.normalize("NFC", text))


@lru_cache(maxsize=200_000)
def distance(a: str, b: str, limit: int = 2) -> int:
    """Levenshtein distance, returning limit + 1 as soon as it is exceeded."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        new = [i]
        for j, cb in enumerate(b, 1):
            new.append(min(row[j] + 1, new[-1] + 1, row[j - 1] + (ca != cb)))
        if min(new) > limit:
            return limit + 1
        row = new
    return row[-1]
