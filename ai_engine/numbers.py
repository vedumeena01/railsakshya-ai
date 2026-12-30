"""Spoken numbers in Telugu, Hindi and English, in native or borrowed script.

The parser never picks silently between readings. "twenty seven" in a digit string can be
27 or 20-7, and a word one letter away from two different numbers is ambiguous; both come
back as alternatives and the caller decides, or asks a person.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import product

from .lexicon import CONCEPTS
from .phonetic import distance, key, tokens

_TE_UNITS = ["సున్నా", "ఒకటి", "రెండు", "మూడు", "నాలుగు", "ఐదు", "ఆరు", "ఏడు", "ఎనిమిది", "తొమ్మిది"]
_TE_TEENS = ["పది", "పదకొండు", "పన్నెండు", "పదమూడు", "పద్నాలుగు", "పదిహేను", "పదహారు", "పదిహేడు", "పద్దెనిమిది", "పందొమ్మిది"]
_TE_TENS = ["ఇరవై", "ముప్పై", "నలభై", "యాభై", "అరవై", "డెబ్బై", "ఎనభై", "తొంభై"]
_HI = ["शून्य", "एक", "दो", "तीन", "चार", "पांच", "छह", "सात", "आठ", "नौ", "दस", "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह", "अठारह", "उन्नीस", "बीस", "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस", "छब्बीस", "सत्ताईस", "अट्ठाईस", "उनतीस", "तीस", "इकतीस", "बत्तीस", "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस", "चालीस", "इकतालीस", "बयालीस", "तैंतालीस", "चौवालीस", "पैंतालीस", "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास", "पचास", "इक्यावन", "बावन", "तिरपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन", "उनसठ", "साठ", "इकसठ", "बासठ", "तिरसठ", "चौंसठ", "पैंसठ", "छियासठ", "सड़सठ", "अड़सठ", "उनहत्तर", "सत्तर", "इकहत्तर", "बहत्तर", "तिहत्तर", "चौहत्तर", "पचहत्तर", "छिहत्तर", "सतहत्तर", "अठहत्तर", "उनासी", "अस्सी", "इक्यासी", "बयासी", "तिरासी", "चौरासी", "पचासी", "छियासी", "सत्तासी", "अट्ठासी", "नवासी", "नब्बे", "इक्यानवे", "बानवे", "तिरानवे", "चौरानवे", "पचानवे", "छियानवे", "सत्तानवे", "अट्ठानवे", "निन्यानवे"]
_EN_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_EN_TEENS = ["ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_EN_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
# English number words as Telugu and Hindi recognisers write them.
_TE_EN_UNITS = ["జీరో", "వన్", "టూ", "త్రీ", "ఫోర్", "ఫైవ్", "సిక్స్", "సెవెన్", "ఎయిట్", "నైన్"]
_TE_EN_TEENS = ["టెన్", "ఎలెవెన్", "ట్వెల్వ్", "థర్టీన్", "ఫోర్టీన్", "ఫిఫ్టీన్", "సిక్స్టీన్", "సెవెంటీన్", "ఎయిటీన్", "నైంటీన్"]
_TE_EN_TENS = ["ట్వంటీ", "థర్టీ", "ఫార్టీ", "ఫిఫ్టీ", "సిక్స్టీ", "సెవెంటీ", "ఎయిటీ", "నైంటీ"]
_HI_EN_UNITS = ["जीरो", "वन", "टू", "थ्री", "फोर", "फाइव", "सिक्स", "सेवन", "एट", "नाइन"]
_HI_EN_TEENS = ["टेन", "इलेवन", "ट्वेल्व", "थर्टीन", "फोर्टीन", "फिफ्टीन", "सिक्सटीन", "सेवेंटीन", "एटीन", "नाइनटीन"]
_HI_EN_TENS = ["ट्वेंटी", "थर्टी", "फोर्टी", "फिफ्टी", "सिक्सटी", "सेवेंटी", "एटी", "नाइंटी"]

_VARIANTS = {
    "పదునాలుగు": 14, "పదినాలుగు": 14, "పదారు": 16, "పంతొమ్మిది": 19, "ఫోర్టీ": 40, "ఓ": 0,
    "छः": 6, "छे": 6, "छ": 6, "पाँच": 5, "पन्द्रह": 15, "चवालीस": 44, "चौंवालीस": 44, "छयालीस": 46, "ट्वंटी": 20,
    "सेवन्टी": 70, "नाइन्टी": 90, "नाईन": 9, "एट्टी": 80, "oh": 0, "fourty": 40,
}  # fmt: skip
_MULTIPLIERS = {
    "వంద": 100, "వందల": 100, "వందలు": 100, "నూట": 100, "వెయ్యి": 1000, "వేల": 1000, "వేలు": 1000, "హండ్రెడ్": 100, "థౌజండ్": 1000,
    "सौ": 100, "हजार": 1000, "हंड्रेड": 100, "थाउजेंड": 1000, "hundred": 100, "thousand": 1000,
}  # fmt: skip
_REPEATS = {"డబుల్": 2, "ట్రిపుల్": 3, "डबल": 2, "ट्रिपल": 3, "double": 2, "triple": 3}


Atom = tuple[str, int | str]


def _build() -> tuple[dict[str, tuple[Atom, ...]], dict[str, Atom]]:
    """Sound-key table (multi-valued: सात 7 and साठ 60 sound alike) and exact-spelling table."""
    table: dict[str, tuple[Atom, ...]] = {}
    spelled: dict[str, Atom] = {}

    def put(word: str, atom: Atom) -> None:
        spelled.setdefault(word, atom)
        table[key(word)] = tuple(dict.fromkeys((*table.get(key(word), ()), atom)))

    def add(words: Sequence[str], first: int, step: int = 1) -> None:
        for i, w in enumerate(words):
            put(w, ("num", first + i * step))

    add(_HI, 0)
    for units, teens, tens in (
        (_TE_UNITS, _TE_TEENS, _TE_TENS),
        (_EN_UNITS, _EN_TEENS, _EN_TENS),
        (_TE_EN_UNITS, _TE_EN_TEENS, _TE_EN_TENS),
        (_HI_EN_UNITS, _HI_EN_TEENS, _HI_EN_TENS),
    ):
        add(units, 0)
        add(teens, 10)
        add(tens, 20, 10)
    for w, v in _VARIANTS.items():
        put(w, ("num", v))
    for w, v in _MULTIPLIERS.items():
        put(w, ("mult", v))
    for w, v in _REPEATS.items():
        put(w, ("rep", v))
    return table, spelled


LEXICON, _SPELLED = _build()
_LONG_KEYS = [k for k, atoms in LEXICON.items() if len(k) >= 5 and atoms[0][0] == "num"]
# Railway vocabulary is never "nearly a number": बंद (closed) is one sound from వంద (hundred).
_NOT_NUMBERS = {key(w) for phrases in CONCEPTS.values() for p in phrases for w in tokens(p)}


@lru_cache(maxsize=50_000)
def lookup(word: str) -> tuple[Atom, ...] | None:
    """Possible meanings of one word, the exact spelling first, or None if not a number."""
    if word.isdigit():
        return (("lit", word),)
    atoms = LEXICON.get(key(word))
    if atoms is None:
        return None
    first = _SPELLED.get(word.lower())
    return atoms if first is None else tuple(dict.fromkeys((first, *atoms)))


@lru_cache(maxsize=50_000)
def split_joined(word: str) -> tuple[tuple[Atom, ...], ...]:
    """Recogniser glued words together: accept only a split made entirely of number words."""
    k = key(word)
    if len(k) < 5 or k.isdigit():
        return ()
    best: list[list[tuple[Atom, ...]]] = [[()], *([] for _ in k)]
    for end in range(2, len(k) + 1):
        ways = [
            (*head, atom)
            for start in range(max(0, end - 12), end - 1)
            for head in best[start]
            for atom in LEXICON.get(k[start:end], ())
        ]
        shortest = min(map(len, ways), default=0)
        best[end] = [w for w in ways if len(w) == shortest][:8]
    return tuple(w for w in best[-1] if len(w) >= 2)


@lru_cache(maxsize=50_000)
def fuzzy(word: str) -> tuple[Atom, ...]:
    """Number words one phonetic edit away. Several hits mean the word is ambiguous."""
    k = key(word)
    if len(k) < 5 or k in _NOT_NUMBERS:
        return ()
    return tuple(dict.fromkeys(a for c in _LONG_KEYS if distance(k, c, 1) == 1 for a in LEXICON[c]))


@dataclass(frozen=True)
class NumberSpan:
    start: int  # word index, inclusive
    end: int  # word index, exclusive
    readings: tuple[str, ...]  # digit strings, most literal first
    exact: bool  # False when any word needed fuzzy matching
    strain: tuple[int, ...] = ()  # how far each reading departs from the plain one (0 = plain)

    def fitting(self, fits: Callable[[str], bool]) -> list[str]:
        """Readings of the right shape, keeping only the least strained ones."""
        ok = [(s, r) for r, s in zip(self.readings, self.strain, strict=True) if fits(r)]
        least = min((s for s, _ in ok), default=0)
        return [r for s, r in ok if s == least]


def _readings(atoms: Sequence[Atom]) -> list[tuple[str, int]]:
    """Digit strings for a run of number words, each with the number of tens split from units.

    "twenty seven" is 27 (strain 0) or, inside a digit string, 20 then 7 (strain 1).
    ("lit", "05") keeps its zero.
    """
    if any(kind == "mult" for kind, _ in atoms):
        total = current = 0
        for kind, v in atoms:
            if kind == "mult":
                v = int(v)
                current = max(current, 1) * v
                if v == 1000:
                    total, current = total + current, 0
            elif kind == "num" or (kind == "lit" and int(v) < 1000):
                v = int(v)
                # Below a multiplier the pieces add up: "seven hundred" + "twenty" + "one".
                if (current and current % 100 == 0) or (current % 10 == 0 and v < 10) or not current:
                    current += v
                else:
                    return []
            else:
                return []
        return [(str(total + current), 0)]
    groups: list[list[tuple[str, int]]] = []
    i = 0
    while i < len(atoms):
        kind, v = atoms[i]
        after = int(atoms[i + 1][1]) if i + 1 < len(atoms) and atoms[i + 1][0] == "num" else -1
        if kind == "rep":
            if 0 <= after < 10:
                groups.append([(str(after) * int(v), 0)])
                i += 2
                continue
            return []
        if kind == "num" and int(v) in range(20, 91, 10) and 1 <= after <= 9:
            groups.append([(str(int(v) + after), 0), (f"{v}{after}", 1)])
            i += 2
            continue
        groups.append([(str(v), 0)])
        i += 1
    return [("".join(t for t, _ in p), sum(n for _, n in p)) for p in product(*groups)][:16]


def _options(word: str) -> tuple[list[tuple[tuple[Atom, ...], int]], bool] | None:
    """Meanings of one word as (atoms, strain), and whether the match was exact."""
    hit = lookup(word)
    if hit:
        plain = word.isdigit() or word.lower() in _SPELLED
        # An exact spelling is taken at its word; its sound-alikes are possible but strained.
        return [((a,), int(plain and i > 0)) for i, a in enumerate(hit)], True
    joined = split_joined(word)
    if joined:
        return [(j, 0) for j in joined], True
    near = fuzzy(word)
    return ([((a,), 0) for a in near], False) if near else None


def is_number(word: str) -> bool:
    return _options(word) is not None


def find_numbers(words: Sequence[str]) -> list[NumberSpan]:
    """Locate number runs. A fuzzy match counts only beside an exact number, or alone."""
    options = [_options(w) if w else None for w in words]
    spans: list[NumberSpan] = []
    i = 0
    while i < len(words):
        j = i
        while j < len(words) and options[j] is not None:
            j += 1
        run = [o for o in options[i:j] if o is not None]
        if run and (len(run) == 1 or any(exact for _, exact in run)):
            found: dict[str, int] = {}
            for combo in product(*(alts for alts, _ in run)):
                extra = sum(n for _, n in combo)
                for digits, strain in _readings([a for atoms, _ in combo for a in atoms]):
                    found[digits] = min(found.get(digits, 99), strain + extra)
                if len(found) > 64:
                    break
            if found:
                ranked = sorted(found.items(), key=lambda kv: kv[1])
                spans.append(NumberSpan(i, j, tuple(d for d, _ in ranked), all(e for _, e in run), tuple(n for _, n in ranked)))
        i = max(j, i + 1)
    return spans


def digit_forms(language: str) -> list[tuple[str, str]]:
    """Every way of saying each single digit."""
    return [(str(d), f) for d in range(10) for f in spoken_forms(str(d), language)]


# A gate may be numbered 12A. The letter is written as the recogniser spells its name.
LETTERS = {"te": {"A": "ఎ", "B": "బి", "C": "సి", "D": "డి", "E": "ఇ"}, "hi": {"A": "ए", "B": "बी", "C": "सी", "D": "डी", "E": "ई"}}
_LETTER_OF = {name: letter for names in LETTERS.values() for letter, name in names.items() if letter != "E"} | {"ఏ": "A", "బీ": "B", "సీ": "C", "డీ": "D"} | {c.lower(): c for c in "ABCDE"}


def letter(word: str) -> str:
    """The gate letter this word names, or nothing. ఈ and ई are left out: they also mean "this"."""
    return _LETTER_OF.get(word.lower(), "")


def bare(gate: str) -> str:
    return gate.rstrip("ABCDE")


def spoken_forms(digits: str, language: str) -> list[str]:
    """Ways a speaker might say `digits`; used to score alternatives against the audio."""
    if digits and digits[-1].isalpha():
        name = LETTERS.get(language, {}).get(digits[-1], digits[-1].lower())
        return [f"{form} {name}" for form in spoken_forms(digits[:-1], language)]
    native: list[str]
    if language == "te":
        native, units, teens, tens = _TE_UNITS, _TE_EN_UNITS, _TE_EN_TEENS, _TE_EN_TENS
    elif language == "hi":
        native, units, teens, tens = _HI[:10], _HI_EN_UNITS, _HI_EN_TEENS, _HI_EN_TENS
    else:
        native, units, teens, tens = _EN_UNITS, _EN_UNITS, _EN_TEENS, _EN_TENS
    forms = [" ".join(native[int(d)] for d in digits), " ".join(units[int(d)] for d in digits)]
    if len(digits) == 2 and digits[0] != "0":
        n = int(digits)
        forms.append(teens[n - 10] if n < 20 else tens[n // 10 - 2] + (f" {units[n % 10]}" if n % 10 else ""))
        if language == "hi":
            forms.append(_HI[n])
        elif language == "te":
            forms.append(_TE_TEENS[n - 10] if n < 20 else _TE_TENS[n // 10 - 2] + (f" {_TE_UNITS[n % 10]}" if n % 10 else ""))
    return list(dict.fromkeys(forms))
