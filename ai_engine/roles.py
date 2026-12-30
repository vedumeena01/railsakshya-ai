"""Decide who is the Station Master and who is the Gate Keeper from what each voice says.

Speaker numbering carries no meaning, and either party may ring first. If the wording does
not separate the voices clearly, the role stays UNKNOWN and the case goes to review.
"""
from __future__ import annotations

from collections import defaultdict

from .schema import ACT_ROLE, Act, Event, Role, Segment

MIN_LEAD = 1.0  # evidence lead needed to name a role


def _evidence(e: Event) -> tuple[Role, float]:
    role = ACT_ROLE.get(e.act, Role.UNKNOWN)
    return role, 1.0 if e.act_certain else 0.4


def assign_roles(segments: list[Segment], events: list[Event]) -> dict[str, tuple[Role, float]]:
    """Set segment and event roles in place; return {speaker: (role, lead)}."""
    votes: dict[str, dict[Role, float]] = defaultdict(lambda: defaultdict(float))
    seg_by_id = {s.id: s for s in segments}
    counted: set[tuple[str, Act]] = set()
    for e in events:
        if (e.segment_id, e.act) in counted:  # one utterance about two trains is one vote
            continue
        counted.add((e.segment_id, e.act))
        role, weight = _evidence(e)
        if role is not Role.UNKNOWN:
            votes[seg_by_id[e.segment_id].speaker][role] += weight
    speakers = list(dict.fromkeys(s.speaker for s in segments if s.speaker != "S?"))
    lead = {s: votes[s][Role.SM] - votes[s][Role.GK] for s in speakers}
    roles: dict[str, tuple[Role, float]] = {}
    for s in speakers:
        others = [lead[o] for o in speakers if o != s]
        # With two voices the contrast between them is evidence about both.
        score = lead[s] - others[0] if len(others) == 1 else lead[s]
        role = Role.SM if score >= MIN_LEAD else Role.GK if score <= -MIN_LEAD else Role.UNKNOWN
        roles[s] = (role, abs(score))
    if len(speakers) == 2:
        a, b = speakers
        if roles[a][0] is roles[b][0] and roles[a][0] is not Role.UNKNOWN:
            roles[a] = roles[b] = (Role.UNKNOWN, 0.0)
    for seg in segments:
        seg.role = roles.get(seg.speaker, (Role.UNKNOWN, 0.0))[0]
    for e in events:
        seg = seg_by_id[e.segment_id]
        spoken, implied = seg.role, ACT_ROLE.get(e.act, Role.UNKNOWN)
        if spoken is Role.UNKNOWN or implied is Role.UNKNOWN:
            e.role = implied if spoken is Role.UNKNOWN else spoken
            e.role_basis = "none" if e.role is Role.UNKNOWN else "wording" if spoken is Role.UNKNOWN else "speaker"
        elif spoken is implied:
            e.role, e.role_basis = spoken, "both"
        else:
            e.role, e.role_basis = Role.UNKNOWN, "conflict"
            e.notes.append(f"this voice was identified as {spoken.value}, but the wording is typical of {implied.value}")
        if "pn" in e.slots and e.pn_kind == "unknown" and e.role is not Role.UNKNOWN:
            e.pn_kind = "master" if e.role is Role.SM else "gate"
    return roles
