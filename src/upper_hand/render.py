"""Render CALLS.md from the ledger. The markdown file is a view, not the record."""

from __future__ import annotations

from pathlib import Path

from upper_hand.ledger import (
    CALLS_NAME,
    State,
    chain_problems,
    format_ts,
    head_summary,
    tool_version,
)
from upper_hand.score import render_scorecard


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _forward_line(state: State, call) -> str:
    if not state.method_starts:
        return "forward window: method start not set"
    cutoff = state.method_starts[-1].date
    if call.ts.date() > cutoff:
        return f"forward window: inside (registered after {cutoff.isoformat()})"
    return f"forward window: outside (registered on or before {cutoff.isoformat()})"


def _drift_line(drift: dict) -> str:
    if not drift.get("drifted"):
        return "drift: no"
    filed = drift.get("filed_at") or {}
    found = drift.get("found_at") or {}
    return (
        "drift: yes "
        f"(filed L{filed.get('start')}-L{filed.get('end')}, "
        f"found L{found.get('start')}-L{found.get('end')})"
    )


def render_text(state: State) -> str:
    count = len(state.lines)
    problems = chain_problems(state.lines)
    if problems:
        chain = "Hash chain: broken. Run `uh audit` for the lines that do not match."
    else:
        chain = f"Hash chain: ok ({count} events)."
    parts: list[str] = [
        "# Calls",
        "",
        (
            f"Rendered from `ledger.jsonl` by upper-hand {tool_version()}. "
            "This file is a view. The ledger is the record."
        ),
        "",
        "Regenerate it with `uh render`. Editing this file does not change the ledger.",
        "",
        chain,
        "",
        head_summary(state.path.parent, state.lines),
        "",
        "## Method start",
        "",
    ]
    if not state.method_starts:
        parts.append("Not set.")
    else:
        current = state.method_starts[-1]
        parts.append(
            f"In effect: {current.date.isoformat()}, set at {format_ts(current.ts)} "
            f"by {current.actor} ({current.event_id})."
        )
        for previous in reversed(state.method_starts[:-1]):
            parts.append(
                f"Previous: {previous.date.isoformat()}, set at {format_ts(previous.ts)} "
                f"by {previous.actor} ({previous.event_id})."
            )
    parts.extend(["", "## Scorecard", ""])
    indented = "\n".join(
        f"    {line}" if line else ""
        for line in render_scorecard(state).rstrip("\n").split("\n")
    )
    parts.extend([indented, "", "## Calls", ""])
    if not state.calls:
        parts.append("No calls.")
        parts.append("")
    for call in state.calls.values():
        if call.grade is None:
            heading = "registered"
        else:
            heading = f"graded {call.grade.verdict}"
        if call.imported:
            heading = f"{heading} (imported)"
        parts.append(f"### {call.id} — {heading}")
        parts.append("")
        parts.append(f"- text: {call.text}")
        if call.imported and call.source_date is not None:
            parts.append(f"- source date: {call.source_date.isoformat()}")
        if call.klass:
            class_label = call.klass
        elif call.imported:
            class_label = "<missing>"
        else:
            class_label = "(none)"
        parts.append(f"- class: {class_label}")
        parts.append(f"- actor: {call.actor}")
        confidence = "missing" if call.confidence is None else format(call.confidence, "f")
        parts.append(f"- confidence: {confidence}")
        parts.append(f"- falsifier: {call.falsifier}")
        resolves = "missing" if call.resolves is None else call.resolves.isoformat()
        parts.append(f"- resolves: {resolves}")
        parts.append(f"- counter-read: {call.counter}")
        parts.append(f"- pre-mortem: {call.premortem}")
        parts.append(f"- registered: {format_ts(call.ts)} ({call.event_id})")
        parts.append(f"- {_forward_line(state, call)}")
        if call.grade is None:
            parts.append("- grade: ungraded")
        else:
            parts.append(f"- grade: {call.grade.verdict}")
            parts.append(f"- grade evidence: {call.grade.evidence}")
            parts.append(
                f"- graded: {format_ts(call.grade.ts)} by {call.grade.actor} ({call.grade.event_id})"
            )
        if call.problems:
            parts.append("- incomplete: " + "; ".join(call.problems))
        parts.append("")
    parts.extend(["## Claims", ""])
    if not state.claims:
        parts.append("No claims.")
        parts.append("")
    for claim in state.claims.values():
        parts.append(f"### {claim.id} — {claim.label()}")
        parts.append("")
        parts.append(f"- text: {claim.text}")
        parts.append(f"- actor: {claim.actor}")
        parts.append(f"- filed: {format_ts(claim.ts)} ({claim.event_id})")
        parts.append(f"- evidence: {claim.evidence}")
        if claim.expect is None:
            parts.append("- expect: missing")
        else:
            parts.append(
                f"- expect ({claim.expect.get('kind')}): {claim.expect.get('pattern')}"
            )
        if claim.verification is None:
            parts.append("- verification: none")
        else:
            verification = claim.verification
            if verification.self_verified:
                parts.append("- label: SELF-VERIFIED")
            parts.append(
                f"- verified by: {verification.verifier} at {format_ts(verification.ts)} "
                f"({verification.event_id})"
            )
            parts.append(f"- content sha256: {verification.content_sha256}")
            parts.append(f"- {_drift_line(verification.drift)}")
        if claim.problems:
            parts.append("- incomplete: " + "; ".join(claim.problems))
        parts.append("")
    parts.extend(["## Events", ""])
    parts.append("| seq | id | type | ts | actor | subject |")
    parts.append("| --- | --- | --- | --- | --- | --- |")
    for event in state.events:
        if not isinstance(event, dict):
            parts.append("|  |  | unparseable |  |  |  |")
            continue
        parts.append(
            "| {seq} | {id} | {type} | {ts} | {actor} | {subject} |".format(
                seq=_cell(event.get("seq", "")),
                id=_cell(event.get("id", "")),
                type=_cell(event.get("type", "")),
                ts=_cell(event.get("ts", "")),
                actor=_cell(event.get("actor", "")),
                subject=_cell(event.get("subject", "")),
            )
        )
    parts.append("")
    return "\n".join(parts)


def write_calls(state: State) -> Path:
    destination = state.path.parent / CALLS_NAME
    destination.write_text(render_text(state), encoding="utf-8", newline="\n")
    return destination
