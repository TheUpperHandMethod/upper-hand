"""File-level checks the write gate cannot see."""

from __future__ import annotations

import json
from datetime import timedelta, timezone
from pathlib import Path

from upper_hand.ledger import (
    KNOWN_TYPES,
    State,
    chain_problems,
    format_ts,
    PublishedHead,
    head_flags,
    load_state,
    published_head_status,
    require_ledger,
    utcnow,
)

DEFAULT_STALE_DAYS = 14


def collect_flags(state: State, *, now, stale_days: int) -> dict[str, list[str]]:
    chain = chain_problems(state.lines)
    stale: list[str] = []
    horizon = timedelta(days=stale_days)
    for claim in state.claims.values():
        if claim.verification is None and now - claim.ts > horizon:
            stale.append(f"{claim.id} filed {format_ts(claim.ts)} by {claim.actor}")
    today = now.astimezone(timezone.utc).date()
    overdue: list[str] = []
    for call in state.calls.values():
        if call.grade is None and call.resolves is not None and call.resolves < today:
            overdue.append(f"{call.id} resolves {call.resolves.isoformat()}")
    incomplete: list[str] = []
    for call in state.calls.values():
        if call.problems:
            incomplete.append(
                f"{call.id} ({call.event_id}) incomplete registration; "
                + "; ".join(call.problems)
            )
    for claim in state.claims.values():
        if claim.problems:
            incomplete.append(
                f"{claim.id} ({claim.event_id}) incomplete claim; "
                + "; ".join(claim.problems)
            )
    incomplete.extend(state.envelope)
    return {
        "chain": chain,
        "stale": stale,
        "overdue": overdue,
        "incomplete": incomplete,
        "conflicts": list(state.structural),
    }


def unknown_warnings(lines: list[str]) -> list[str]:
    warnings: list[str] = []
    for index, line in enumerate(lines, start=1):
        if line == "":
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        type_name = event.get("type")
        if isinstance(type_name, str) and type_name and type_name not in KNOWN_TYPES:
            warnings.append(f"line {index}: unknown event type {type_name}")
    return warnings


def render_audit(
    flags: dict[str, list[str]],
    stale_days: int,
    *,
    head_notes: list[str] | None = None,
    warnings: list[str] | None = None,
) -> str:
    count = sum(len(group) for group in flags.values())
    noted = list(warnings or [])
    if count == 0 and not noted:
        summary = "audit: no flags"
    elif count == 0:
        summary = f"audit: no flags, {len(noted)} warning(s)"
    elif noted:
        summary = f"audit: {count} flag(s), {len(noted)} warning(s)"
    else:
        summary = f"audit: {count} flag(s)"
    lines = [summary]
    lines.append("hash chain:")
    lines.extend(f"  {item}" for item in flags["chain"])
    if not flags["chain"]:
        lines.append("  ok")
    lines.append("head:")
    if flags["head"]:
        lines.extend(f"  {item}" for item in flags["head"])
    else:
        lines.append("  ok")
    for note in head_notes or []:
        lines.append(f"  {note}")
    lines.append(f"stale CLAIMED claims (older than {stale_days} days):")
    lines.extend(f"  {item}" for item in flags["stale"])
    if not flags["stale"]:
        lines.append("  none")
    lines.append("overdue ungraded calls:")
    lines.extend(f"  {item}" for item in flags["overdue"])
    if not flags["overdue"]:
        lines.append("  none")
    lines.append("incomplete entries:")
    lines.extend(f"  {item}" for item in flags["incomplete"])
    if not flags["incomplete"]:
        lines.append("  none")
    if flags["conflicts"]:
        lines.append("conflicts:")
        lines.extend(f"  {item}" for item in flags["conflicts"])
    lines.append("warnings:")
    if noted:
        lines.extend(f"  {item}" for item in noted)
    else:
        lines.append("  none")
    return "\n".join(lines) + "\n"


def audit_directory(
    directory: Path,
    *,
    stale_days: int = DEFAULT_STALE_DAYS,
    published_heads: list[PublishedHead] | None = None,
    strict: bool = False,
) -> tuple[str, int]:
    path = require_ledger(directory)
    state = load_state(path)
    flags = collect_flags(state, now=utcnow(), stale_days=stale_days)
    flags["head"] = head_flags(path.parent, state.lines)
    notes: list[str] = []
    bare = False
    for published in published_heads or []:
        flag, note, is_bare = published_head_status(state.lines, published)
        if flag:
            flags["head"].append(flag)
        if note:
            notes.append(note)
        bare = bare or is_bare
    warnings = unknown_warnings(state.lines)
    if bare:
        warnings.append("bare --head has no seq; use seq:hash from uh head")
    text = render_audit(flags, stale_days, head_notes=notes, warnings=warnings)
    count = sum(len(group) for group in flags.values())
    code = 1 if count else 0
    if strict and warnings:
        code = 1
    return text, code
