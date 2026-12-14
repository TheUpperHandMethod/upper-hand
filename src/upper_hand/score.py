"""Rates and Brier score for graded calls."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from upper_hand.ledger import Call, State, format_ts


def brier_pairs(pairs: list[tuple[Decimal, str]]) -> Decimal:
    if not pairs:
        raise ValueError("brier_pairs requires at least one graded call")
    total = Decimal(0)
    for confidence, verdict in pairs:
        outcome = Decimal(1) if verdict == "right" else Decimal(0)
        total += (confidence - outcome) ** 2
    return total / Decimal(len(pairs))


def brier_score(calls: list[Call]) -> Decimal | None:
    usable = [
        call
        for call in calls
        if call.grade is not None and call.confidence is not None
    ]
    if not usable:
        return None
    return brier_pairs(
        [(call.confidence, call.grade.verdict) for call in usable if call.grade]
    )


def format_rate(right: int, total: int) -> str:
    if total == 0:
        return "n/a (0 graded)"
    rate = (Decimal(right) / Decimal(total)).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP
    )
    return f"{rate} ({right}/{total})"


def format_brier(value: Decimal | None) -> str:
    if value is None:
        return "n/a"
    quantized = value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return format(quantized, "f")


def _native_calls(state: State) -> list[Call]:
    return [call for call in state.calls.values() if not call.imported]


def render_scorecard(state: State) -> str:
    lines: list[str] = []
    if not state.method_starts:
        lines.append("method start: not set")
    else:
        current = state.method_starts[-1]
        lines.append(f"method start: {current.date.isoformat()}")
        lines.append(
            f"  set at {format_ts(current.ts)} by {current.actor} ({current.event_id})"
        )
        for previous in reversed(state.method_starts[:-1]):
            lines.append(
                f"  previous: {previous.date.isoformat()} set at "
                f"{format_ts(previous.ts)} by {previous.actor} ({previous.event_id})"
            )
    native = _native_calls(state)
    graded = [
        call for call in native if call.grade is not None and call.confidence is not None
    ]
    ungraded = [call for call in native if call.grade is None]
    right = sum(1 for call in graded if call.grade and call.grade.verdict == "right")
    lines.append(f"graded: {len(graded)}")
    lines.append(f"ungraded: {len(ungraded)}")
    lines.append(f"all-time rate: {format_rate(right, len(graded))}")
    if not state.method_starts:
        lines.append("forward rate: n/a (method start not set)")
    else:
        cutoff = state.method_starts[-1].date
        window = [call for call in graded if call.ts.date() > cutoff]
        outside = len(graded) - len(window)
        if not window:
            lines.append("forward rate: n/a (0 graded in window)")
        else:
            window_right = sum(
                1 for call in window if call.grade and call.grade.verdict == "right"
            )
            lines.append(f"forward rate: {format_rate(window_right, len(window))}")
        lines.append(f"  counts calls registered after {cutoff.isoformat()}")
        lines.append(f"  graded calls outside the window: {outside}")
    lines.append(f"brier: {format_brier(brier_score(graded))}")
    lines.append("by class:")
    if not graded:
        lines.append("  (no graded calls)")
    else:
        groups: dict[str, list[Call]] = {}
        for call in graded:
            key = call.klass or "(none)"
            groups.setdefault(key, []).append(call)
        for key in sorted(groups, key=lambda name: (name == "(none)", name)):
            items = groups[key]
            class_right = sum(
                1 for call in items if call.grade and call.grade.verdict == "right"
            )
            lines.append(f"  {key}: {format_rate(class_right, len(items))}")
    imported = [call for call in state.calls.values() if call.imported]
    if imported:
        lines.extend(_legacy_block(state, imported))
    return "\n".join(lines) + "\n"


def _legacy_block(state: State, imported: list[Call]) -> list[str]:
    graded = [call for call in imported if call.grade is not None]
    ungraded = [call for call in imported if call.grade is None]
    right = sum(1 for call in graded if call.grade and call.grade.verdict == "right")
    lines = [
        "imported (legacy):",
        f"  graded: {len(graded)}",
        f"  ungraded: {len(ungraded)}",
        f"  all-time rate: {format_rate(right, len(graded))}",
    ]
    if not state.method_starts:
        lines.append("  forward rate: n/a (method start not set)")
    else:
        cutoff = state.method_starts[-1].date
        window = [
            call
            for call in graded
            if call.source_date is not None and call.source_date > cutoff
        ]
        outside = len(graded) - len(window)
        if not window:
            lines.append("  forward rate: n/a (0 graded in window)")
        else:
            window_right = sum(
                1 for call in window if call.grade and call.grade.verdict == "right"
            )
            lines.append(f"  forward rate: {format_rate(window_right, len(window))}")
        lines.append(f"    counts calls with source date after {cutoff.isoformat()}")
        lines.append(f"    graded calls outside the window: {outside}")
    numeric = [call for call in graded if call.confidence is not None]
    lines.append(f"  brier: {format_brier(brier_score(numeric))}")
    lines.append("    over graded calls with a numeric probability")
    lines.append("  by class:")
    grouped: dict[str, list[Call]] = {}
    for call in imported:
        grouped.setdefault(call.klass if call.klass else "<missing>", []).append(call)
    for name in sorted(grouped, key=lambda label: (label == "<missing>", label)):
        items = [call for call in grouped[name] if call.grade is not None]
        class_right = sum(
            1 for call in items if call.grade and call.grade.verdict == "right"
        )
        lines.append(f"    {name}: {format_rate(class_right, len(items))}")
    return lines
