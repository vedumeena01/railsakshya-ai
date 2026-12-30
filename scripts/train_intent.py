"""Train the fallback intent classifier on the "dev" phrase templates only.

"held" templates are never read here, which keeps the held-out measurement honest.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sklearn.linear_model import LogisticRegression

from ai_engine.intent import WEIGHTS, features
from ai_engine.numbers import spoken_forms
from ai_engine.schema import Act
from datasets.phrasebank import CHATTER, DEV, DIRECTION


def main() -> None:
    rng = random.Random(0)
    texts, labels = [], []
    for lang, acts in DEV.items():
        for act, phrases in acts.items():
            for phrase in phrases:
                for _ in range(20):
                    fill = {k: rng.choice(spoken_forms(str(rng.randrange(10 ** (n - 1), 10**n)), lang)) for k, n in (("gate", 2), ("train", 5), ("pn", 2))}
                    words = phrase.format(dir=rng.choice(list(DIRECTION[lang].values())), **fill).split()
                    # Drop a word now and then so no single word carries the whole decision.
                    texts.append(" ".join(w for w in words if rng.random() > 0.12))
                    labels.append(act.value)
        for remark in CHATTER[lang]:
            for _ in range(20):
                texts.append(" ".join(w for w in remark.split() if rng.random() > 0.12))
                labels.append(Act.OTHER.value)
    model = LogisticRegression(C=20, max_iter=400).fit(features(texts), labels)
    np.savez_compressed(WEIGHTS, classes=np.array(model.classes_, dtype="U32"), coef=model.coef_.astype(np.float32), intercept=model.intercept_.astype(np.float32))
    print(f"trained on {len(texts)} sentences, {len(model.classes_)} classes, {WEIGHTS.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
