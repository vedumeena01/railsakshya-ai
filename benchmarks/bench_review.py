"""How much work is left for a person, and does answering the questions lead to the right outcome?

    python benchmarks/bench_review.py            uses the recognition cache of bench_audio.py; writes results/review_<set>.json (not with --verbose)

A simulated reviewer hears perfectly (it reads the ground truth), takes the first open question, picks the
fitting answer, or types the passage when no offered answer fits. Real reviewers will be slower and sometimes wrong.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_engine.correlate import OPENERS
from ai_engine.metrics import wilson
from ai_engine.pipeline import Correction, analyse_segments, corrected, evaluate_events, overall
from ai_engine.rules import FIELD_NAMES as NAMES
from ai_engine.rules import SPOKEN_OF
from ai_engine.schema import DANGER, HEARD_AS_SHOWN, NO_DANGER, NOTHING_NEW, Act, Analysis, Question, Segment
from benchmarks.bench_audio import EPOCH, FOLDER, RECOGNITION_CODE, with_gates
from benchmarks.harness import packs
from datasets.scenarios import expected

LIMIT = 25  # answers after which the reviewer gives up
Clip = tuple[str, float, float]


class Reviewer:
    def __init__(self, entry: dict[str, Any]) -> None:
        self.single = len(entry["transactions"]) == 1
        self.typed: set[str] = set()
        self.turns = {c["file"][:-4]: c["turns"] for c in entry["calls"]}
        self.offsets = {c["file"][:-4]: float(c["offset_s"]) for c in entry["calls"]}

    def turn(self, recording: str, start: float, end: float) -> dict[str, Any] | None:
        best = max(self.turns[recording], key=lambda t: min(end, t["end"]) - max(start, t["start"]))
        return best if min(end, best["end"]) > max(start, best["start"]) else None

    def heard(self, a: Analysis, event_id: str) -> dict[str, Any] | None:
        recording = event_id.partition(".s")[0]
        text = next((e.text for e in a.events if e.id == event_id), None)
        if exact := next((t for t in self.turns[recording] if t["text"] == text), None):  # one of several messages typed for this passage
            return exact
        s = next((s for s in a.segments if s.id == event_id.rpartition(".e")[0]), None)
        return self.turn(recording, s.start, s.end) if s else self.turns[recording][0]

    def retype(self, a: Analysis, recording: str, start: float, end: float) -> tuple[str, Correction]:
        """Type everything said in the passage. If one turn was cut in two, all of it goes to the longer part and "-" to the other. One message per line."""
        mine = [s for s in a.segments if s.recording_id == recording]
        if not mine:  # the system found no speech in this call
            return "typed", Correction(target_id=recording, field="text", value="\n".join(t["text"] for t in self.turns[recording]) or "-")
        seg = max(mine, key=lambda s: min(end, s.end) - max(start, s.start))
        self.typed.add(seg.id)
        said = []
        for t in self.turns[recording]:
            if max(mine, key=lambda s: min(s.end, t["end"]) - max(s.start, t["start"])).id == seg.id:
                said.append(t["text"])
        return "typed", Correction(target_id=seg.id, field="text", value="\n".join(said) or "-")

    def answer(self, a: Analysis, q: Question, act_wanted: str | None = None) -> tuple[str, Correction]:
        turn = self.heard(a, q.event_id) if q.event_id else self.turn(q.recording_id, q.start, q.end)
        pick: dict[str, str] | None = None
        truth = turn["truth"] if turn else {}
        passage = next((s for s in a.segments if q.event_id and s.id == q.event_id.rpartition(".e")[0]), None)
        if passage and sum(min(passage.end, t["end"]) - max(passage.start, t["start"]) > 0.6 * (t["end"] - t["start"]) for t in self.turns[passage.recording_id]) > 1 and passage.id not in self.typed:
            self.typed.add(passage.id)  # two messages under one question: a person would type both
            return self.retype(a, q.recording_id, passage.start, passage.end)
        if q.field == "remark":  # none of the calls in these sets reports a danger, except the ones made for it
            return "chosen", Correction(**q.answers[DANGER if turn and turn["act"] == Act.OTHER else NO_DANGER])
        if q.field in ("gate", "train", "direction", "pn"):
            if q.field in truth:
                return "chosen" if truth[q.field] in q.answers else "value typed", Correction(target_id=q.event_id or "", field=q.field, value=truth[q.field])
            pick = q.answers.get("not said")
        elif q.field == "act":
            pick = next((v for v in q.answers.values() if turn and v["value"] == turn["act"]), None)
            if pick is None and (turn is None or (passage and passage.id in self.typed)):  # typing it did not help: say that it is something else
                pick = q.answers.get("no")
        elif q.field == "association":
            if "yes" in q.answers:
                opener = self.heard(a, q.answers["yes"]["value"])
                yes = self.single or all((opener or {"truth": {}})["truth"].get(k, truth[k]) == truth[k] for k in ("gate", "train") if k in truth)
                pick = q.answers["yes" if yes else "no"]
            else:  # options are named "train 12345, gate 27"
                fits = [v for name, v in q.answers.items() if all(f"{k} {truth[k]}" in name for k in ("gate", "train") if k in truth)]
                pick = fits[0] if len(fits) == 1 else None
        elif q.field == "speech" and turn is None:
            pick = q.answers.get("no")
        elif q.field == "interval":
            opener = next((self.heard(a, i) for t in a.transactions if q.event_id in t.event_ids for i in t.event_ids for e in a.events if e.id == i and e.act in OPENERS), None)
            gap = self.at(turn, "pn_start") - self.at(opener, "end") if opener and turn else None  # numbers are spoken last in an instruction
            pick = q.answers["inside" if gap is not None and 110 <= gap <= 130 else "outside"]
        elif q.field == "confirm" and q.answers["yes"]["value"] == HEARD_AS_SHOWN:
            wanted = [f"{NAMES[k]} {truth[k]}" for k in ("gate", "train", "direction", "pn") if k in truth]
            if turn and f"the {SPOKEN_OF[Act(turn['act'])]}: {', '.join(wanted) or 'no numbers'}." in q.prompt:
                pick = q.answers["yes"]
        elif q.field == "confirm":
            pick = q.answers["yes"]
        return ("chosen", Correction(**pick)) if pick else self.retype(a, q.recording_id, q.start, q.end)

    def explain(self, a: Analysis, s: Segment, event_id: str) -> tuple[str, Correction]:
        """A message nobody could place: type it, and if the words are still not known, say what kind of message it is."""
        if s.id not in self.typed:
            self.typed.add(s.id)
            return self.retype(a, s.recording_id, s.start, s.end)
        text = next(e.text for e in a.events if e.id == event_id)
        turn = next((t for t in self.turns[s.recording_id] if t["text"] == text), None) or self.turn(s.recording_id, s.start, s.end)
        rest = turn and any(e.id != event_id and e.id.rpartition(".e")[0] == s.id and e.act == turn["act"] and self.heard(a, e.id) is turn for e in a.events)  # the end of a message already placed
        if turn is None or rest:
            return "chosen", Correction(target_id=event_id, field="confirm", value=NOTHING_NEW)
        if turn["act"] == Act.OTHER:
            return "chosen", Correction(target_id=event_id, field="confirm", value=DANGER)
        return "chosen", Correction(target_id=event_id, field="act", value=turn["act"])

    def at(self, turn: dict[str, Any], edge: str) -> float:
        offset = next(o for r, o in self.offsets.items() if any(t is turn for t in self.turns[r]))
        return offset + float(turn[edge] if turn[edge] is not None else turn["start"])


def seconds(clips: list[Clip]) -> float:
    total = 0.0
    for rec in {c[0] for c in clips}:
        end = -1.0
        for _, s, e in sorted(c for c in clips if c[0] == rec):
            total, end = total + max(0.0, e - max(s, end)), max(end, e)
    return total


def review(entry: dict[str, Any], folder: Path, code: str) -> dict[str, Any]:
    recs, segs, heard = [], [], {}
    for c in entry["calls"]:
        info, s, h, _ = pickle.loads((folder / "recognition_cache" / f"{c['file'][:-4]}.{code}.pkl").read_bytes())  # our own output
        recs.append(info)
        segs += s
        heard |= h
    who, cfg, until = Reviewer(entry), with_gates(entry), EPOCH + entry["covered_until_s"]
    fixes: list[Correction] = []
    clips: list[Clip] = []
    how: Counter[str] = Counter()
    first = result = None
    asked: set[tuple[str, str, str]] = set()
    stuck = ""
    machine = analyse_segments(segs, recs, packs(), cfg, heard, until)
    for _ in range(LIMIT):
        found, loose = evaluate_events(machine.events, machine.segments, recs, packs(), cfg, until, fixes)  # as the product does after each answer
        events, now = corrected(machine.events, machine.segments, recs, fixes, cfg)
        a = machine.model_copy(update={"transactions": found, "unlinked_event_ids": loose, "events": events, "segments": now})
        result = overall(a.transactions, a.unlinked_event_ids).value
        first = first or result
        questions = [f.question for t in a.transactions if t.outcome.value != "COMPLIANT" for f in t.findings if f.question and f.result.value not in ("PASS", "NOT_APPLICABLE")]
        if result != "REVIEW_REQUIRED":
            break
        if questions:
            q = questions[0]
            clip, (kind, fix) = (q.recording_id, q.start, q.end), who.answer(a, q)
        elif a.unlinked_event_ids:
            s = next(s for s in a.segments if s.id == a.unlinked_event_ids[0].rpartition(".e")[0])
            clip, (kind, fix) = (s.recording_id, s.start, s.end), who.explain(a, s, a.unlinked_event_ids[0])
        else:
            stuck = "no question offered"
            break
        key = (fix.target_id, fix.field, fix.value)
        if key in asked:
            stuck = f"same question again: {q.prompt if questions else 'unexplained message'}"
            break
        asked.add(key)
        fixes.append(fix)
        clips.append(clip)
        how[kind] += 1
    audio = sum(r.quality.duration_s for r in recs if r.quality)
    return {"id": entry["id"], "kind": entry["kind"], "language": entry["language"], "snr_db": entry["snr_db"], "expected": expected(entry), "machine": first, "after_review": result,
            "answers": len(fixes), "how": dict(how), "listened_s": round(seconds(clips), 1), "audio_s": round(audio, 1), "stuck": stuck}  # fmt: skip


def table(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Only cases with one true outcome. The others are meant to stay with a person."""
    rows = [r for r in rows if r["expected"] != "REVIEW_REQUIRED"]
    asked = [r for r in rows if r["machine"] == "REVIEW_REQUIRED"]
    done = [r for r in asked if r["after_review"] != "REVIEW_REQUIRED"]
    right = sum(r["after_review"] == r["expected"] for r in done)
    return {
        "scenarios": len(rows), "settled_by_machine": len(rows) - len(asked), "sent_to_review": len(asked), "settled_after_answers": len(done), "settled_correctly_after_answers": right,
        "correct_95ci": [round(v, 3) for v in wilson(right, len(done))], "answers_median": statistics.median([r["answers"] for r in done]) if done else None,
        "answers_max": max((r["answers"] for r in done), default=None), "audio_heard_share": round(sum(r["listened_s"] for r in asked) / max(1, sum(r["audio_s"] for r in asked)), 3),
        "audio_heard_median_s": statistics.median([r["listened_s"] for r in done]) if done else None, "answers_by_type": dict(sum((Counter(r["how"]) for r in asked), Counter())),
    }  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--set", choices=tuple(FOLDER), default="final")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    folder = FOLDER[a.set]
    code = hashlib.sha256(b"".join((ROOT / "ai_engine" / f).read_bytes() for f in RECOGNITION_CODE)).hexdigest()[:12]
    rows = [review(e, folder, code) for e in json.loads((folder / "audio_manifest.json").read_text("utf-8"))["scenarios"]]
    doc = {"set": a.set, "synthetic": True, "reviewer": "simulated, perfect hearing", "all": table(rows),
           "by_snr_db": {str(k): table([r for r in rows if r["snr_db"] == k]) for k in sorted({r["snr_db"] for r in rows})},
           "by_language": {k: table([r for r in rows if r["language"] == k]) for k in sorted({r["language"] for r in rows})}, "rows": rows}  # fmt: skip
    if not a.verbose:
        (ROOT / "benchmarks" / "results" / f"review_{a.set}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", "utf-8")
    for name in ("all", "by_snr_db", "by_language"):
        print(name, json.dumps(doc[name]))
    if a.verbose:
        for r in rows:
            if r["stuck"] or (r["expected"] != "REVIEW_REQUIRED" and r["after_review"] != r["expected"]):
                print({k: v for k, v in r.items() if k not in ("audio_s", "how")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
