"""Fallback intent classifier for wording the phrase lexicon does not know.

Its answers are suggestions: an event it labels is marked uncertain, so it can never support
a deviation or a clean result on its own. Weights are plain arrays (no pickle), and the text
is reduced to phonetic keys with numbers masked, so the three languages share features.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer

from .numbers import find_numbers
from .phonetic import key, tokens
from .schema import Act

WEIGHTS = Path(__file__).parent / "data" / "intent.npz"
_VEC = HashingVectorizer(analyzer="char_wb", ngram_range=(2, 5), n_features=2**13, alternate_sign=False, lowercase=False)


def features(texts: list[str]):  # type: ignore[no-untyped-def]  # scipy sparse matrix
    return _VEC.transform([mask(t) for t in texts])


def mask(text: str) -> str:
    words = tokens(text)
    out = [key(w) for w in words]
    for span in reversed(find_numbers(words)):
        out[span.start : span.end] = ["0"]
    return " ".join(out)


@lru_cache(maxsize=1)
def _load() -> tuple[list[Act], np.ndarray, np.ndarray]:
    with np.load(WEIGHTS, allow_pickle=False) as z:
        return [Act(str(c)) for c in z["classes"]], z["coef"], z["intercept"]


def classify(text: str) -> tuple[Act, float]:
    classes, coef, intercept = _load()
    z = np.asarray(features([text]) @ coef.T).ravel() + intercept
    p = np.exp(z - z.max())
    p /= p.sum()
    i = int(p.argmax())
    return classes[i], float(p[i])
