"""Phrases that signal each railway concept, in Telugu, Hindi and English.

DEMONSTRATION VOCABULARY. Written for synthetic data; approved phraseology must come from
the Railway Safety Department. Add a phrase in any supported script and it is matched by
sound, so spelling variants need no separate entries.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Sequence
from functools import lru_cache

from .phonetic import distance, key, tokens

CONCEPTS: dict[str, list[str]] = {
    # --- what a number refers to -------------------------------------------------------
    "GATE": ["గేట్ నంబర్", "గేట్", "ఎల్ సి", "ఎల్సీ", "लेवल क्रॉसिंग", "गेट नंबर", "गेट संख्या", "गेट", "एल सी", "gate number", "gate", "level crossing", "l c", "గేటు నంబర్", "గేటు", "फाटक नंबर", "फाटक", "एल सी गेट", "barrier", "lc gate", "lc"],
    "TRAIN": ["ట్రైన్ నంబర్", "ట్రైన్", "బండి నంబర్", "బండి", "రైలు నంబర్", "రైలు", "ट्रेन नंबर", "ट्रेन", "गाड़ी नंबर", "गाड़ी संख्या", "गाड़ी", "train number", "train"],
    "PN": ["ప్రైవేట్ నంబర్", "పి ఎన్", "పీఎన్", "प्राइवेट नंबर", "प्राइवेट नम्बर", "निजी नंबर", "पी एन", "पीएन", "private number", "p n"],
    "UP": ["అప్ లైన్", "అప్", "अप लाइन", "अप", "up line", "up"],
    "DN": ["డౌన్ లైన్", "డౌన్", "डाउन लाइन", "डाउन", "down line", "down", "dn"],
    # --- what is being said ------------------------------------------------------------
    "CLOSE_DO": ["మూసివేయండి", "మూసేయండి", "మూయండి", "క్లోజ్ చేయండి", "बंद कर दीजिए", "बंद कर दो", "बंद कीजिए", "बंद करो", "बंद करें", "close the gate", "close gate", "close your gate", "please close", "close to gate", "గేటు వేయండి", "గేట్ వేయండి", "వేసేయండి", "బంద్ చేయండి", "फाटक लगा दीजिए", "फाटक लगा दो", "गेट लगा दीजिए", "गेट लगा दो", "लगा दीजिए", "फाटक लगाओ", "गेट लगाओ", "बंद करिए", "बंद कर लीजिए", "बंद कर लो", "shut the gate", "shut gate", "shut your gate", "please shut", "close the gates", "close the barrier", "shut the barrier", "lower the barrier"],
    "CLOSED_DONE": ["మూసేశాను", "మూసివేశాను", "మూసి ఉంది", "క్లోజ్ చేశాను", "క్లోజ్ అయింది", "बंद कर दिया", "बंद कर दी", "बंद है", "बंद हो गया", "gate is closed", "gate closed", "closed and locked", "have closed", "closed and secured", "గేటు వేశాను", "గేట్ వేశాను", "వేసేశాను", "తాళం వేశాను", "లాక్ చేశాను", "గేటు వేసి ఉంది", "గేట్ వేసి ఉంది", "బంద్ చేశాను", "మూసేసి ఉంది", "लगा दिया", "ताला लगा दिया", "फाटक लगा दिया", "गेट लगा दिया", "बंद कर लिया", "बंद कर चुका", "बंद हो चुका", "लॉक कर दिया", "gate is shut", "gate shut", "gates are closed", "barrier is closed", "barrier closed", "barrier is shut", "have shut", "shut and locked", "gate is locked"],
    "CLOSED_ASK": ["మూసి ఉందా", "క్లోజ్ అయిందా", "మూసి ఉందో లేదో చెప్పండి", "बंद है क्या", "बंद है ना", "बंद होने की पुष्टि", "is the gate closed", "confirm gate is closed", "confirm the gate is closed", "confirm gate closed", "వేసి ఉందా", "వేసి ఉందని చెప్పండి", "మూసేశారా", "మూశారా", "వేశారా", "క్లోజ్ చేశారా", "लगा हुआ है ना", "लगा है ना", "लगा है क्या", "बंद कर दिया क्या", "बंद हो गया क्या", "is gate closed", "is the gate shut", "tell me the gate is shut", "confirm the gate is shut"],
    "OPEN_ASK": ["తెరవవచ్చా", "తెరవమంటారా", "ఓపెన్ చేయవచ్చా", "ఓపెన్ చేయమంటారా", "खोल सकते हैं", "खोल सकता हूं", "खोलने की अनुमति", "खोल दूं", "may i open", "can i open", "permission to open", "request to open", "తీయమంటారా", "తీయవచ్చా", "తీయాలా", "తెరవాలా", "खोलूं", "खोलना है क्या", "shall i open", "should i open", "shall i lift the barrier", "may i lift the barrier", "can i lift the barrier"],
    "OPEN_PERMIT": ["తెరవండి", "తెరవవచ్చు", "ఓపెన్ చేయండి", "ఓపెన్ చేయవచ్చు", "खोल दीजिए", "खोल दो", "खोल सकते हो", "खोल लीजिए", "you may open", "you can open", "open the gate", "permitted to open", "గేటు తీయండి", "తీయండి", "తీయవచ్చు", "తీసేయండి", "खोलिए", "खोलो", "खोल लो", "lift the barrier", "open your gate"],
    "NOT_PASSED": ["ఇంకా వెళ్ళలేదు", "ఇంకా దాటలేదు", "ఇంకా పోలేదు", "ఇంకా రాలేదు", "अभी तक नहीं निकली", "अभी नहीं निकली", "अभी तक नहीं गई", "पास नहीं हुई", "has not passed", "has not past", "not yet passed", "not yet past", "has not cleared", "not passed yet", "ఇంకా పాస్ కాలేదు", "పాస్ కాలేదు", "गुजरी नहीं", "नहीं गुजरी", "नहीं निकली", "अभी नहीं गई", "still to go past", "still to pass", "yet to pass", "has not gone", "not crossed yet"],
    "PASSED": ["వెళ్ళిపోయింది", "దాటింది", "దాటిపోయింది", "పాస్ అయింది", "टेल लैंप", "निकल गई", "निकल चुकी", "पास हो गई", "టెయిల్ ల్యాంప్", "టెయిల్ బోర్డ్", "has passed", "has past", "passed complete", "tail lamp", "tail board", "పాస్ అయిపోయింది", "దీపం కనిపించింది", "गुजर गई", "गुजर चुकी", "टेल लाइट", "went past", "passed completely", "passed fully", "has crossed", "last vehicle"],
    "DEPARTED": ["బయలుదేరింది", "స్టేషన్ దాటింది", "స్టేషన్ నుంచి వెళ్ళింది", "रवाना हो गई", "रवाना हुई", "छूट गई", "छूट चुकी", "स्टेशन से निकली", "has departed", "departed from", "has left the station", "passed the station", "స్టేషన్ వదిలింది", "బయలుదేరిపోయింది", "स्टेशन से चल चुकी", "चल चुकी", "चल पड़ी", "left our station", "left the station", "just left"],
    "CANCELLED": ["రద్దు అయింది", "రద్దు", "క్యాన్సిల్ అయింది", "క్యాన్సిల్", "रद्द हो गई", "रद्द", "कैंसिल", "cancelled", "canceled", "రద్దు చేశారు", "రద్దయింది", "రావడం లేదు", "निरस्त", "नहीं आएगी", "not running"],
    "NOTED": ["రాసుకున్నాను", "నోట్ చేసుకున్నాను", "అర్థమైంది", "विवरण नोट", "नोट कर लिया", "नोट किया", "लिख लिया", "समझ गया", "noted", "notice", "understood", "copied", "repeat back", "written down", "wrote down"],
    "YOURS": ["మీ ప్రైవేట్", "మీరు ఇచ్చిన", "आपका प्राइवेट", "आपका", "your private", "your p n"],
    "MINE": ["నా ప్రైవేట్", "मेरा प्राइवेट", "मेरा", "my private", "my p n"],
    "CORRECTION": ["కాదు కాదు", "తప్పు", "సారీ", "క్షమించండి", "नहीं नहीं", "गलत", "सुधार", "सॉरी", "माफ कीजिए", "correction", "sorry", "no no"],
}  # fmt: skip


@lru_cache(maxsize=1)
def _phrases() -> dict[str, list[tuple[str, ...]]]:
    return {c: sorted({tuple(key(w) for w in tokens(p)) for p in ps}, key=lambda t: -len("".join(t))) for c, ps in CONCEPTS.items()}


@lru_cache(maxsize=1)
def _vocabulary() -> tuple[frozenset[str], frozenset[str]]:
    phrases = [p for ps in _phrases().values() for p in ps]
    return frozenset(w for p in phrases for w in p), frozenset("".join(p) for p in phrases if len("".join(p)) >= 6)


def _same(a: str, b: str) -> bool:
    return a == b or (min(len(a), len(b)) >= 5 and distance(a, b, 1) <= 1)


@lru_cache(maxsize=100_000)
def _word_matches(k: str) -> frozenset[str]:
    """A word we know is only itself: తెరవవచ్చా (may I open?) is never a misspelt తెరవవచ్చు (you may)."""
    words = _vocabulary()[0]
    return frozenset({k}) if k in words else frozenset(w for w in words if _same(w, k))


@lru_cache(maxsize=100_000)
def _joined_matches(k: str, known_words: bool) -> frozenset[str]:
    """`known_words`: every part is already vocabulary, so only an exact join may count."""
    joins = _vocabulary()[1]
    if k in joins:
        return frozenset({k})
    return frozenset() if known_words else frozenset(j for j in joins if _same(j, k))


Hit = tuple[int, int]  # word span [start, end)


def find(concept: str, keys: Sequence[str]) -> list[Hit]:
    """Where a concept occurs. Also matches a phrase the recogniser glued into fewer words."""
    return list(_find(concept, tuple(keys)))


@lru_cache(maxsize=20_000)
def _find(concept: str, keys: tuple[str, ...]) -> tuple[Hit, ...]:
    hits: list[Hit] = []
    near = [_word_matches(k) for k in keys]
    for phrase in _phrases()[concept]:
        n, joined = len(phrase), "".join(phrase)
        for i in range(len(keys)):
            end = 0
            if i + n <= len(keys) and all(p in near[i + j] for j, p in enumerate(phrase)):
                end = i + n
            elif len(joined) >= 6:
                for m in range(1, n + 2):  # different word breaks, same sounds
                    part = keys[i : i + m]
                    if m != n and len(part) == m and joined in _joined_matches("".join(part), all(k in _vocabulary()[0] for k in part)):
                        end = i + m
                        break
            if end and not any(i < e and s < end for s, e in hits):
                hits.append((i, end))
    return tuple(sorted(hits))


def known(word: str) -> bool:
    """The word, or something one sound away from it, is railway vocabulary."""
    return bool(_word_matches(key(word)))


_GLUED = ["నంబర్", "నెంబర్", "ప్రైవేట్", "ట్రైన్", "గేట్", "సార్", "नंबर", "प्राइवेट", "गाड़ी", "गेट", "सर", "number", "private", "gate", "sir", "ser"]  # Whisper writes "Sergate" for "sir, gate"


def unglue(word: str, meaningful: Callable[[str], bool]) -> tuple[str, str] | None:
    """Split "నంబర్డెబ్బై" into "నంబర్" + "డెబ్బై". Only when both halves mean something."""
    if lettered := re.fullmatch(r"(\d{1,3})([A-Ea-e])", word):  # gate 12A
        return lettered[1], lettered[2]
    if glued := re.fullmatch(r"(\d+)([^\W\d]{2,})|([^\W\d]{2,})(\d+)", word):  # "47Listen", "gate47"
        return (glued[1], glued[2]) if glued[1] else (glued[3], glued[4])
    if known(word) or meaningful(word):
        return None
    heads = {key(w) for w in _GLUED}
    for i in range(len(word) - 2, 1, -1):
        rest = word[i:]
        if unicodedata.category(rest[0]).startswith("M"):
            continue  # would cut a syllable in half
        if key(word[:i]) in heads and (known(rest) or meaningful(rest)):
            return word[:i], rest
    return None


@lru_cache(maxsize=1)
def spotting_list() -> tuple[tuple[str, str], ...]:
    """(concept, phrase) pairs worth listening for directly in the audio."""
    return tuple((c, p) for c, ps in CONCEPTS.items() if c != "CORRECTION" for p in ps if len(key(p.replace(" ", ""))) >= 3)


# Spoken between two values, these take the first one back. Anywhere else "no" means no.
TAKE_BACK = frozenset(key(w) for w in ("no", "నో", "కాదు", "नो", "नहीं", "मतलब"))

NUMBER_WORDS = frozenset(key(w) for w in ("నంబర్", "నెంబర్", "नंबर", "संख्या", "number"))

OPPOSITES = [("OPEN_ASK", "OPEN_PERMIT"), ("CLOSED_ASK", "CLOSED_DONE"), ("CLOSE_DO", "CLOSED_DONE"), ("NOT_PASSED", "PASSED"), ("NOTED", "CLOSED_DONE")]


def torn(keys: Sequence[str]) -> bool:
    """The same words could be either of two opposite messages, so neither may be asserted."""
    return any(set(find(a, keys)) & set(find(b, keys)) for a, b in OPPOSITES)
