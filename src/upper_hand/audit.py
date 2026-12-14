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
    conflicts = list(state.structural)
    conflicts.extend(_import_flags(state))
    legacy = [
        f"{call.id} ({call.event_id}) " + ", ".join(call.legacy_problems)
        for call in state.calls.values()
        if call.imported and call.legacy_problems
    ]
    return {
        "chain": chain,
        "stale": stale,
        "overdue": overdue,
        "incomplete": incomplete,
        "conflicts": conflicts,
        "legacy": legacy,
    }


def _import_flags(state: State) -> list[str]:
    imports: dict[str, dict] = {}
    order: list[str] = []
    for event in state.events:
        if isinstance(event, dict) and event.get("type") == "ledger.imported":
            event_id = event.get("id")
            if isinstance(event_id, str):
                data = event.get("data") if isinstance(event.get("data"), dict) else {}
                imports[event_id] = data
                order.append(event_id)
    registered: dict[str, int] = {key: 0 for key in imports}
    graded_right: dict[str, int] = {key: 0 for key in imports}
    graded_wrong: dict[str, int] = {key: 0 for key in imports}
    orphans: list[str] = []
    for event in state.events:
        if not isinstance(event, dict):
            continue
        if event.get("type") not in {"call.registered", "call.graded"}:
            continue
        data = event.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("imported"), dict):
            continue
        batch = data["imported"].get("batch")
        subject = event.get("subject") or event.get("id")
        if not isinstance(batch, str) or batch not in imports:
            orphans.append(f"orphan batch {batch} on {subject}")
            continue
        if event.get("type") == "call.registered":
            registered[batch] += 1
        elif data.get("verdict") == "right":
            graded_right[batch] += 1
        elif data.get("verdict") == "wrong":
            graded_wrong[batch] += 1
    flags = list(orphans)
    for batch_id in order:
        data = imports[batch_id]
        counts = data.get("counts") if isinstance(data.get("counts"), dict) else {}
        expected = (
            counts.get("registered"),
            counts.get("graded_right"),
            counts.get("graded_wrong"),
        )
        actual = (registered[batch_id], graded_right[batch_id], graded_wrong[batch_id])
        if expected != actual:
            flags.append(
                f"{batch_id} batch count mismatch; "
                f"recorded registered {expected[0]}, graded right {expected[1]}, "
                f"graded wrong {expected[2]}; "
                f"events registered {actual[0]}, graded right {actual[1]}, "
                f"graded wrong {actual[2]}"
            )
    return flags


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
    show_legacy: bool = False,
) -> str:
    count = sum(
        len(flags[key])
        for key in ("chain", "head", "stale", "overdue", "incomplete", "conflicts")
    )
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
    if show_legacy:
        lines.append("imported (legacy):")
        if flags.get("legacy"):
            lines.extend(f"  {item}" for item in flags["legacy"])
        else:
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
    show_legacy = bool(state.imports) or any(call.imported for call in state.calls.values())
    text = render_audit(
        flags,
        stale_days,
        head_notes=notes,
        warnings=warnings,
        show_legacy=show_legacy,
    )
    count = sum(
        len(flags[key])
        for key in ("chain", "head", "stale", "overdue", "incomplete", "conflicts")
    )
    code = 1 if count else 0
    if strict and warnings:
        code = 1
    return text, code
