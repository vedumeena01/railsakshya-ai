"""Evidence reports for people: CSV for spreadsheets, HTML that prints cleanly to PDF."""

from __future__ import annotations

import csv
import io
from html import escape
from typing import Any

from . import contract as c

COLUMNS = ("job_id", "filename", "recorded_at", "transaction_id", "scenario", "gate", "train", "direction", "master_pn", "gate_pn", "interval_s", "outcome", "rule_id", "rule", "result",
           "explanation", "from_s", "to_s", "error_source", "rule_pack", "machine_or_reviewed", "data_origin")  # fmt: skip


def safe(value: Any) -> str:
    """A cell that starts like a formula would run when opened in a spreadsheet."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def csv_rows(a: c.Analysis) -> list[dict[str, Any]]:
    out = []
    versions = [("machine", a.transactions, a.rule_evaluations)] + ([("reviewed", a.reviewed.transactions, a.reviewed.rule_evaluations)] if a.reviewed else [])
    for label, transactions, rules in versions:
        for t in transactions:
            for r in (r for r in rules if r.transaction_id == t.transaction_id):
                at = r.timestamp_range
                out.append(dict(zip(COLUMNS, (a.job_id, a.recording.filename, a.recording.recorded_at, t.transaction_id, t.scenario, t.gate_id, t.train_number, t.direction, t.master_pn, t.gate_pn,
                                              t.observed_interval_sec, t.verdict, r.rule_id, r.rule_name, r.engine_result, r.explanation, at and at.start_sec, at and at.end_sec, r.error_source,
                                              r.configurable_rule_ref, label, a.data_origin), strict=True)))  # fmt: skip
        known = {t.transaction_id for t in transactions}
        for r in (r for r in rules if r.transaction_id not in known):
            at = r.timestamp_range
            out.append({"job_id": a.job_id, "filename": a.recording.filename, "recorded_at": a.recording.recorded_at, "transaction_id": r.transaction_id, "outcome": a.overall_verdict, "rule_id": r.rule_id, "rule": r.rule_name,
                        "result": r.engine_result, "explanation": r.explanation, "from_s": at and at.start_sec, "to_s": at and at.end_sec, "machine_or_reviewed": label, "data_origin": a.data_origin})  # fmt: skip
    return out


def to_csv(rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, COLUMNS, restval="", lineterminator="\r\n")
    w.writeheader()
    w.writerows({k: safe(v) for k, v in r.items()} for r in rows)
    return "\ufeff" + buf.getvalue()  # the mark makes Excel read Telugu and Hindi correctly


STYLE = """body{font:14px/1.45 'Segoe UI','Nirmala UI',sans-serif;color:#17212b;max-width:960px;margin:24px auto;padding:0 16px}
h1{font-size:22px;margin:0}h2{font-size:17px;margin:26px 0 8px;border-bottom:1px solid #c9d2da;padding-bottom:4px}
table{border-collapse:collapse;width:100%;margin:8px 0}th,td{border:1px solid #c9d2da;padding:5px 7px;text-align:left;vertical-align:top}th{background:#eef2f5}
.note{background:#fff6dd;border:1px solid #e3c875;padding:8px 10px;margin:12px 0}.COMPLIANT,.PASS{color:#146c43}.POTENTIAL_DEVIATION,.FAIL{color:#a61b1b}
.REVIEW_REQUIRED,.INSUFFICIENT_EVIDENCE{color:#8a5300}b.v{font-weight:600}small{color:#51606e}tr{break-inside:avoid}@media print{body{margin:0;max-width:none}}"""


def clock(s: float | None) -> str:
    return "" if s is None else f"{int(s // 60):02d}:{s % 60:04.1f}"


def _text(x: object) -> str:
    return escape("" if x is None else str(x))


def _table(head: list[str], rows: list[list[str]]) -> str:
    return "<table><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>" + "".join("<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>" for r in rows) + "</table>"


def _verdict(v: str) -> str:
    return f'<b class="v {v}">{v.replace("_", " ").title()}</b>'


def to_html(r: c.ReportExport) -> str:
    a, e = r.analysis, _text
    parts = [f"<!doctype html><html lang=en><meta charset=utf-8><title>RailSakshya evidence report {e(r.report_id)}</title><style>{STYLE}</style>",
             "<h1>RailSakshya AI evidence report</h1>", f"<small>{e(r.report_id)} generated {e(r.generated_at)}</small>",
             f'<p class=note><b>{"SYNTHETIC DEMONSTRATION DATA. " if a.data_origin == "SYNTHETIC_DEMO" else ""}</b>{e(r.disclaimer)}</p>',
             _table(["Recording", "SHA-256", "Station", "Recorded at", "Machine outcome", "After review", "Rule pack"],
                    [[e(a.recording.filename), f"<small>{e(a.recording.sha256)}</small>", e(a.recording.station_code), e(a.recording.recorded_at), _verdict(a.overall_verdict),
                      _verdict(a.reviewed.overall_verdict) if a.reviewed else "no correction", e(a.rule_pack_version)]])]  # fmt: skip
    versions = [("Machine result", a.transactions, a.rule_evaluations)] + ([("Result after human corrections", a.reviewed.transactions, a.reviewed.rule_evaluations)] if a.reviewed else [])
    for title, transactions, rules in versions:
        parts.append(f"<h2>{title}</h2>")
        for x in (x for x in rules if x.transaction_id == "UNLINKED"):
            parts.append(f"<p class=note>{clock(x.timestamp_range.start_sec) if x.timestamp_range else ''} {e(x.explanation)} {e(x.question.prompt) if x.question else ''}</p>")
        for t in transactions:
            window = f"{t.observed_interval_sec:.1f} s" if t.observed_interval_sec is not None else "not measured"
            parts.append(_table(["Gate", "Train", "Direction", "Scenario", "Master PN", "Gate PN", "PN interval", "Outcome"],
                                [[e(t.gate_id or "?"), e(t.train_number or "?"), e(t.direction), e(t.scenario.replace("_", " ").title()), e(t.master_pn or "?"), e(t.gate_pn or "?"), window, _verdict(t.verdict)]]))  # fmt: skip
            mine = [x for x in rules if x.transaction_id == t.transaction_id and x.status != "NOT_APPLICABLE"]
            parts.append(_table(["Rule", "Result", "Why", "Listen at"],
                                [[f"{e(x.rule_id)} {e(x.rule_name)}<br><small>{e(x.rule_source)}</small>", _verdict(x.status),
                                  e(x.explanation) + (f"<br><b>To settle:</b> {e(x.question.prompt)}" if x.question else ""),
                                  f"{clock(x.timestamp_range.start_sec)}-{clock(x.timestamp_range.end_sec)}" if x.timestamp_range else ""] for x in mine]))  # fmt: skip
    parts.append(
        "<h2>Transcript</h2>"
        + _table(
            ["Time", "Speaker", "Language", "Text as recognised"],
            [[f"{clock(s.start_sec)}-{clock(s.end_sec)}", e(s.speaker_role.replace("_", " ").title()), e(s.language), e(s.text_original) or "<i>not understood</i>"] for s in a.transcript_segments],
        )
    )
    if a.review_history:
        parts.append("<h2>Human review history</h2>" + _table(["When", "Reviewer", "Decision", "Comment", "Corrections"],
                     [[e(x.created_at), f"{e(x.reviewer_name)}<br><small>{e(x.reviewer_role)}</small>", e(x.decision), e(x.comment), "<br>".join(f"{e(y.field)}: {e(y.value)}" for y in x.answers)] for x in a.review_history]))  # fmt: skip
    p = a.model_provenance
    parts.append(f"<h2>Provenance</h2><p>Speech recognition: {e(p.asr_provider)} ({e(p.asr_model)}). Speakers: {e(p.diarization_model)}. Rules: {e(p.rule_engine)}. Analysed {e(p.analyzed_at)}."
                 + (f" Fallback used: {e(p.fallback_reason)}." if p.fallback_used else "") + f"</p><p><small>Audit log head: {e(r.audit_head)}</small></p></html>")  # fmt: skip
    return "\n".join(parts)
