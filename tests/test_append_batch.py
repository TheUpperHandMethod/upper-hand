import json
from pathlib import Path

from upper_hand.ledger import (
    append_events,
    chain_problems,
    ledger_path,
    line_hash,
    read_head,
    read_lines,
)

from tests.conftest import invoke


def test_append_events_shares_one_timestamp_and_one_head(workspace):
    invoke(["init"])
    path = ledger_path()
    before = len(read_lines(path))
    events = append_events(
        path,
        [
            {
                "type": "method.start_set",
                "actor": "local",
                "subject": "method",
                "data": {"date": "2026-06-01"},
            },
            {
                "type": "method.start_set",
                "actor": "local",
                "subject": "method",
                "data": {"date": "2026-07-01"},
            },
        ],
    )
    assert events[0]["ts"] == events[1]["ts"]
    assert events[1]["prev"] == line_hash(canonical_line(events[0]))
    lines = read_lines(path)
    assert len(lines) == before + 2
    assert chain_problems(lines) == []
    assert json.loads(lines[-1])["prev"] == line_hash(lines[-2])
    anchor, problem = read_head(path.parent)
    assert problem is None
    assert anchor is not None
    assert anchor.seq == len(lines)
    assert anchor.digest == line_hash(lines[-1])


def test_append_events_writes_nothing_when_the_chain_is_broken(workspace):
    invoke(["init"])
    path = ledger_path()
    append_events(
        path,
        [
            {
                "type": "method.start_set",
                "actor": "local",
                "subject": "method",
                "data": {"date": "2026-06-01"},
            }
        ],
    )
    lines = read_lines(path)
    tampered = json.loads(lines[0])
    tampered["actor"] = "tampered"
    from upper_hand.ledger import canonical

    lines[0] = canonical(tampered)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    before = path.read_bytes()
    try:
        append_events(
            path,
            [
                {
                    "type": "method.start_set",
                    "actor": "local",
                    "subject": "method",
                    "data": {"date": "2026-06-01"},
                }
            ],
        )
        raised = False
    except Exception:
        raised = True
    assert raised
    assert path.read_bytes() == before


def canonical_line(event: dict) -> str:
    from upper_hand.ledger import canonical

    return canonical(event)
