"""File-level checks the write gate cannot see."""

from __future__ import annotations

from datetime import timedelta, timezone
from pathlib import Path

from upper_hand.ledger import (
    State,
    chain_problems,
    format_ts,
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


def render_audit(
    flags: dict[str, list[str]],
    stale_days: int,
    *,
    head_notes: list[str] | None = None,
) -> str:
    count = sum(len(group) for group in flags.values())
    lines = ["audit: no flags" if count == 0 else f"audit: {count} flag(s)"]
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
    return "\n".join(lines) + "\n"


def audit_directory(
    directory: Path,
    *,
    stale_days: int = DEFAULT_STALE_DAYS,
    published_head: str | None = None,
) -> tuple[str, int]:
    path = require_ledger(directory)
    state = load_state(path)
    flags = collect_flags(state, now=utcnow(), stale_days=stale_days)
    flags["head"] = head_flags(path.parent, state.lines)
    notes: list[str] = []
    if published_head is not None:
        flag, note = published_head_status(state.lines, published_head)
        if flag:
            flags["head"].append(flag)
        if note:
            notes.append(note)
    text = render_audit(flags, stale_days, head_notes=notes)
    count = sum(len(group) for group in flags.values())
    return text, (1 if count else 0)
