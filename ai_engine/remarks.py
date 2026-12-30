"""What is left of a message once the protocol is taken out of it.

The rules judge gate, train, numbers and times. A call can have all of these in order and still
say that a lorry is on the track. So every word that no protocol phrase, number or everyday word
explains is kept and shown to a person. This is a net with holes: a danger expressed only in words
listed as everyday below, or that the recogniser did not write down, is not caught.

DEMONSTRATION VOCABULARY, like the lexicon. Words are matched by sound.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache

from . import lexicon
from .phonetic import distance, key, tokens

# Words that by themselves are a reason to listen, wherever they are said.
WARNING: dict[str, list[str]] = {
    "stop or wait": ["stop", "halt", "hold on the train", "wait", "ఆపండి", "ఆపాలి", "ఆపేయండి", "ఆగాలి", "ఆపమని", "रोको", "रोक", "रोकिए", "रोकना", "रोकें", "ठहरो"],
    "a denial": ["not", "no", "dont", "don", "cannot", "cant", "never", "unable", "without", "didnt", "isnt", "wont", "లేదు", "కాదు", "కాలేదు", "వద్దు", "లేకుండా", "రావట్లేదు", "కావట్లేదు", "అవ్వట్లేదు", "పంపవద్దు", "పంపకండి", "వేయలేదు", "మూసేయలేదు",
                 "మూయలేదు", "మూసివేయలేదు", "చేయలేదు", "नहीं", "मत", "बिना", "नही"],
    "only partly": ["half", "partly", "partially", "only", "one side", "other side", "almost", "సగం", "ఒక వైపు", "ఒకవైపు", "మరో వైపు", "కొంచెం", "आधा", "आधी", "एक तरफ", "दूसरी तरफ", "एक साइड", "थोड़ा", "सिर्फ"],
    "an open gate": ["open", "opened", "తెరిచి", "తెరిచాను", "తెరిచారు", "తెరుచుకుంది", "తీసి", "తీశాను", "खुला", "खुली", "खुल", "खोला", "खोल", "खोली"],
    "damage": ["broken", "broke", "break", "jam", "jammed", "stuck", "damage", "damaged", "failed", "failure", "fault", "faulty", "defect", "loose", "missing", "problem", "repair", "విరిగింది", "విరిగిపోయింది", "పాడైంది", "పాడైపోయింది", "చెడిపోయింది",
               "ఇరుక్కుంది", "ఇరుక్కుపోయింది", "ఆగిపోయింది", "జామ్", "సమస్య", "రిపేర్", "ఫెయిల్", "టूट", "टूट", "टूटा", "टूटी", "तोड़", "खराब", "फंस", "फंसा", "फंसी", "फंसे", "अटक", "अटका", "जाम", "दिक्कत", "समस्या"],
    "something on the track": ["lorry", "truck", "bus", "car", "auto", "tractor", "trolley", "vehicle", "bike", "cart", "cow", "buffalo", "cattle", "goat", "elephant", "animal", "man", "person", "people", "child", "tree", "stone", "obstruction", "on the track", "on the line",
                               "లారీ", "ట్రక్", "బస్సు", "కారు", "ఆటో", "ట్రాక్టర్", "వాహనం", "బైక్", "ఆవు", "గేదె", "గేదెలు", "పశువులు", "మేకలు", "మనిషి", "మనుషులు", "పిల్లలు", "చెట్టు", "రాయి", "పట్టాల మీద", "అడ్డంగా", "అడ్డు",
                               "लॉरी", "ट्रक", "बस", "ऑटो", "ट्रैक्टर", "वाहन", "बाइक", "गाय", "भैंस", "जानवर", "मवेशी", "आदमी", "लोग", "बच्चा", "बच्चे", "पेड़", "पत्थर", "पटरी पर", "लाइन पर", "बीच में"],
    "an accident or emergency": ["accident", "emergency", "danger", "dangerous", "fire", "smoke", "derailed", "fallen", "injured", "hit", "dead", "died", "blood", "ambulance", "police", "help", "ప్రమాదం", "యాక్సిడెంట్", "ఎమర్జెన్సీ", "మంట", "మంటలు", "పొగ", "పడిపోయాడు",
                                 "పడిపోయింది", "గాయం", "చనిపోయాడు", "అంబులెన్స్", "పోలీస్", "సహాయం", "हादसा", "दुर्घटना", "एक्सीडेंट", "इमरजेंसी", "खतरा", "आग", "धुआं", "गिर", "गिरा", "घायल", "मर", "एम्बुलेंस", "पुलिस", "मदद", "बचाओ"],
    "doubt": ["not sure", "maybe", "perhaps", "doubt", "think", "tomorrow", "yesterday", "later", "అనుకుంటున్నాను", "అనుమానం", "శायद", "शायद", "शक", "लगता"],
}  # fmt: skip

# Everyday words that say nothing about the gate.
EVERYDAY: dict[str, str] = {
    "te": """హలో సార్ సర్ మేడమ్ గారు అండి అన్న బాబు సరే ఓకే అవును ఆ ఊ నమస్కారం నమస్తే ధన్యవాదాలు థాంక్యూ బాగున్నారా నేను మేము మీరు మీ మా నా మన మాకు నాకు మీకు ఇది అది ఈ ఆ ఇక్కడ అక్కడ ఇప్పుడు ఇప్పుడే ఇంకా ఇక వెంటనే త్వరగా
        స్టేషన్ మాస్టర్ మాస్టారు గేట్‌మ్యాన్ గేట్మ్యాన్ మిత్ర కీపర్ నుంచి నుండి కి కు లో ను ని గా మీద వైపు కోసం కూడా మరియు కానీ అని అంటే వస్తోంది వస్తుంది వస్తున్నది రాబోతోంది ఉంది ఉన్నాను ఉన్నాం చెప్పండి చెబుతున్నాను వినండి వినిపిస్తోందా మాట్లాడుతున్నాను మాట్లాడండి
        చేయండి చేశాను చేసి చేయగలరు దయచేసి ఇవ్వండి తీసుకోండి ఇస్తున్నాను రాసుకోండి నోట్ నంబర్ నెంబర్ నంబరు ప్రైవేట్ ట్రైన్ గేట్ లైన్ అప్ డౌన్ మళ్ళీ ఒకసారి ఒక్క నిమిషం క్లియర్ పూర్తిగా మొత్తం ముందు సురక్షితంగా వివరాలు మెయిల్ ఎక్స్‌ప్రెస్ ఎక్స్ప్రెస్ ప్యాసింజర్ గూడ్స్ స్పెషల్ బండి రైలు వర్షం ఎక్కువగా సరిగ్గా గట్టిగా
        బయలుదేరబోతోంది అలాగే వేసి వేసే ఉందని తాళం చివరి పెట్టె దీపం""",
    "hi": """हेलो हैलो सर साहब जी मैडम भाई भैया ठीक है ओके हां हाँ अच्छा नमस्ते नमस्कार धन्यवाद शुक्रिया कैसे हैं मैं हम आप तुम मेरा मेरी मेरे हमारा आपका आपकी आपके यह ये वह वो इस उस यहां वहां अभी अब और भी तो ही को का की के से में पर ने तक लिए एक बार
        स्टेशन मास्टर गेटमैन गेटमित्र मित्र कीपर बोल रहा रहे रही हूं हूँ हो है हैं था थी थे गया गई गए कर करके करो कीजिए दीजिए दो दिया दी लीजिए लो लिया सुनिए सुनो बोलिए बोलो बताइए बताओ आवाज आ आने आई आया जा जाए कृपया तुरंत जल्दी फिर दोबारा मिनट रुकिए
        नंबर नम्बर संख्या प्राइवेट गाड़ी ट्रेन गेट लाइन अप डाउन वाली वाला पूरी पूरा तरह सुरक्षित विवरण नोट मेल एक्सप्रेस पैसेंजर मालगाड़ी स्पेशल पहली पहले पिछली देख देखा बारिश बहुत साफ जोर
        आएगी ताला लगा हुआ आखिरी डिब्बे बत्ती देखी चल चुकी हमारे""",
    "en": """hello hi sir madam ok okay yes ya yeah right good morning afternoon evening night thank thanks you i am we are my your our me us it its is was be been the a an this that there here now just at from to for of in on and also then with by has have had will shall can may please kindly
        station master gate gates gatekeeper gateman keeper mitra speaking calling listen hear say said tell again once more minute number numbers private train up down line side coming come leaving going running due expected ready given give giving take note noted down write written complete completely fully secured locked lock properly
        full particulars details express mail passenger goods special local cabin control loud loudly clear how earlier previous next first before seen see saw still raining heavily start shortly shut stays past went last lamp left go so""",
}  # fmt: skip


# Whole remarks that contain a warning word but are only about the telephone.
SMALL_TALK = ["one minute please hold on", "one minute hold on", "hold on", "one minute", "wait a minute", "please wait", "line is not clear", "line not clear", "not clear", "not audible", "can not hear", "no problem", "yes no",
              "ఒక్క నిమిషం ఆగండి", "లైన్ సరిగ్గా లేదు", "వినిపించడం లేదు", "एक मिनट रुकिए", "एक मिनट रुको", "लाइन साफ नहीं है", "सुनाई नहीं दे रहा", "आवाज नहीं आ रही"]  # fmt: skip


@lru_cache(maxsize=1)
def _everyday() -> frozenset[str]:
    return frozenset(key(w) for ws in EVERYDAY.values() for w in tokens(ws))


@lru_cache(maxsize=1)
def _warnings() -> tuple[tuple[str, int, tuple[str, ...]], ...]:
    """(kind, script, sounds of the words)."""
    return tuple((sort, _script(p), tuple(key(w) for w in tokens(p))) for sort, ps in WARNING.items() for p in ps)


def _script(word: str) -> int:
    """Across scripts a chance likeness is common: English "car" sounds like चार, four."""
    return ord(word[0]) >> 7


@lru_cache(maxsize=1)
def _small_talk() -> tuple[tuple[str, ...], ...]:
    return tuple(tuple(key(w) for w in tokens(p)) for p in SMALL_TALK)


@lru_cache(maxsize=1)
def _warning_words() -> frozenset[str]:
    return frozenset(p[0] for *_, p in _warnings() if len(p) == 1)


@lru_cache(maxsize=100_000)
def _near(a: str, b: str) -> bool:
    return a == b or (min(len(a), len(b)) >= 6 and distance(a, b, 1) <= 1)


@lru_cache(maxsize=100_000)
def _is_everyday(k: str) -> bool:
    """An everyday word, allowing one misheard sound unless that would make it a warning."""
    if len(k) <= 1 or k in _everyday():
        return True
    return not any(_near(k, w) for w in _warning_words()) and any(_near(k, w) for w in _everyday())


@dataclass
class Rest:
    """Words of one message that no protocol phrase, number or everyday word explains."""

    words: list[str]
    warning: str | None = None  # the kind of danger, when one of them is a warning word
    signs: list[str] = field(default_factory=list)  # the warning words themselves


def _warned(words: Sequence[str], keys: Sequence[str], explained: set[int]) -> dict[int, str]:
    """Position -> kind for every warning not said as part of a protocol phrase ("has not passed")."""
    out: dict[int, str] = {}
    for sort, script, phrase in _warnings():
        n = len(phrase)
        for i in range(len(keys) - n + 1):
            span = range(i, i + n)
            if n == 1 and len(phrase[0]) >= 5 and phrase[0] in keys[i] and _script(words[i]) == script and i not in explained and keys[i] not in _everyday():
                out.setdefault(i, sort)  # glued to its neighbour by the recogniser
                continue
            if _script(words[i]) == script and all(_near(keys[j], p) for j, p in zip(span, phrase, strict=True)) and not all(j in explained for j in span) and not (n == 1 and keys[i] != phrase[0] and keys[i] in _everyday()):
                for j in span:
                    out.setdefault(j, sort)
    return out


def _explained(keys: Sequence[str]) -> set[int]:
    done = {i for c in lexicon.CONCEPTS for s, e in lexicon.find(c, keys) for i in range(s, e)}
    for p in _small_talk():
        for i in range(len(keys) - len(p) + 1):
            if tuple(keys[i : i + len(p)]) == p:
                done |= set(range(i, i + len(p)))
    return done


# Two-word orders are safer to listen for than their short parts.
SOUND_ONLY = ["ట్రైన్ ఆపండి", "బండి ఆపండి", "ట్రైన్ పంపవద్దు", "గేట్ తెరిచి ఉంది", "गाड़ी रोको", "गाड़ी रोक दो", "गाड़ी रोकिए", "ट्रेन रोको", "गाड़ी मत भेजो", "गेट खुला है"]


@lru_cache(maxsize=1)
def spotting_list() -> tuple[tuple[str, str], ...]:
    """(kind, phrase) pairs long enough to be listened for directly in the audio, in Telugu and Hindi script."""
    pairs = [(sort, p) for sort, ps in WARNING.items() for p in ps if len(key("".join(p.split()))) >= 5 and p != "తీశాను"]  # which sounds like చేశాను, "I did"
    return tuple((s, p) for s, p in [*pairs, *(("stop or wait", p) for p in SOUND_ONLY)] if ord(p[0]) > 0x900)


def left_over(words: Sequence[str], written: Sequence[str] | None = None, numbers: Iterable[int] = (), sounds: Iterable[tuple[str, str]] = (), corrections: Iterable[int] = ()) -> Rest:
    """`words` as understood; `written` as the recogniser wrote them, if phrases were repaired from the
    sound; `numbers` = positions taken as part of a number (these can still be a warning: "gate number not");
    `sounds` = warnings from spotting_list() found in the audio itself; `corrections` = positions of a "no, ..."
    with which the speaker takes a value back."""
    keys = [key(w) for w in words]
    done = _explained(keys) | set(corrections)
    warned = _warned(words, keys, done)
    done |= set(numbers)
    rest = [w for i, w in enumerate(words) if i in warned or not (i in done or _is_everyday(keys[i]))]
    signs, sorts = [words[i] for i in sorted(warned)], [warned[i] for i in sorted(warned)]
    if written is not None and list(written) != list(words):
        # A repair must not remove a warning, unless the phrase put in its place contains the same sounds.
        before = [key(w) for w in written]
        for i, sort in _warned(written, before, _explained(before)).items():
            if not any(_near(before[i], k) for k in keys):
                rest.append(written[i])
                signs.append(written[i])
                sorts.append(sort)
    for sort, phrase in sounds:
        if not all(any(_near(key(p), k) for k in keys) for p in phrase.split()):  # otherwise the text has it, and was judged above
            rest.append(phrase)
            signs.append(phrase)
            sorts.append(sort)
    return Rest(rest, sorts[0] if sorts else None, signs)
