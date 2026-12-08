import json
from datetime import datetime, timezone
from pathlib import Path

from upper_hand.ledger import append_event, canonical, frozen_clock, ledger_path

from tests.conftest import invoke


def _complete_call(moment, resolves, text="A forecast."):
    with frozen_clock(moment):
        code, _out, err = invoke(
            [
                "call",
                text,
                "--confidence",
                "0.40",
                "--falsifier",
                "the stated outcome does not occur",
                "--resolves",
                resolves,
                "--counter",
                "a quieter reading of the same notes",
                "--premortem",
                "the writeup treats a draft as a finished result",
                "--actor",
                "inkwell",
            ]
        )
    assert code == 0, err


def test_audit_flags_an_overdue_ungraded_call(workspace):
    today = datetime(2026, 12, 8, tzinfo=timezone.utc)
    with frozen_clock(today):
        invoke(["init"])
        _complete_call(today, "2026-12-08", "Due today.")
        _complete_call(today, "2026-12-07", "Due yesterday.")
        code, out, err = invoke(["audit"])
    assert code == 1
    assert err == ""
    assert "call-2 resolves 2026-12-07" in out
    assert "call-1" not in out
    assert "hash chain:" in out
    assert "ok" in out


def test_audit_detects_a_tampered_line(workspace):
    invoke(["init"])
    today = datetime(2026, 12, 8, tzinfo=timezone.utc)
    _complete_call(today, "2099-01-01", "One.")
    _complete_call(today, "2099-01-02", "Two.")
    path = ledger_path()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["prev"] == ""
    assert json.loads(lines[1])["prev"]
    tampered = json.loads(lines[1])
    tampered["actor"] = "tampered"
    lines[1] = canonical(tampered)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code, out, _err = invoke(["audit"])
    assert code == 1
    assert "hash chain break" in out


def test_audit_flags_incomplete_imported_entries(workspace):
    with frozen_clock(datetime(2026, 12, 8, tzinfo=timezone.utc)):
        invoke(["init"])
        append_event(
            ledger_path(),
            type="call.registered",
            actor="inkwell",
            subject="call-9",
            data={
                "text": "Imported without a falsifier.",
                "confidence": "0.50",
                "resolves": "2099-01-01",
                "counter": "a counter-read",
                "premortem": "a pre-mortem",
            },
        )
        code, out, _err = invoke(["audit"])
    assert code == 1
    assert "call-9" in out
    assert "missing falsifier" in out
    assert "hash chain:\n  ok" in out


def test_audit_stale_boundary_and_clean_ledger(workspace):
    filed = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with frozen_clock(filed):
        invoke(["init"])
        code, _out, err = invoke(
            [
                "claim",
                "Wrote the fictional shelf list.",
                "--evidence",
                "notes/missing.txt",
                "--expect",
                "east wall",
                "--actor",
                "inkwell",
            ]
        )
    assert code == 0, err
    exactly = datetime(2026, 1, 15, tzinfo=timezone.utc)
    with frozen_clock(exactly):
        code, out, _err = invoke(["audit"])
    assert code == 0, out
    assert "audit: no flags" in out
    later = datetime(2026, 1, 15, 0, 0, 1, tzinfo=timezone.utc)
    with frozen_clock(later):
        code, out, _err = invoke(["audit"])
    assert code == 1
    assert "claim-1 filed 2026-01-01T00:00:00Z by inkwell" in out


def test_unknown_event_types_are_skipped(workspace):
    with frozen_clock(datetime(2026, 12, 8, tzinfo=timezone.utc)):
        invoke(["init"])
        append_event(
            ledger_path(),
            type="note.added",
            actor="inkwell",
            subject="note-1",
            data={"text": "a forward-compatible note"},
        )
        code, _out, err = invoke(
            [
                "call",
                "Still registered.",
                "--confidence",
                "0.40",
                "--falsifier",
                "the stated outcome does not occur",
                "--resolves",
                "2099-01-01",
                "--counter",
                "a quieter reading of the same notes",
                "--premortem",
                "the writeup treats a draft as a finished result",
            ]
        )
        assert code == 0, err
        code, out, _err = invoke(["audit"])
    assert code == 0, out
    from upper_hand.ledger import load_state

    state = load_state(ledger_path())
    assert "call-1" in state.calls
    assert state.calls["call-1"].text == "Still registered."
    assert any(event and event["type"] == "note.added" for event in state.events)


def test_unknown_event_type_warns_unless_strict(workspace):
    with frozen_clock(datetime(2026, 12, 8, tzinfo=timezone.utc)):
        invoke(["init"])
        append_event(
            ledger_path(),
            type="note.added",
            actor="inkwell",
            subject="note-1",
            data={"text": "a forward-compatible note"},
        )
        code, out, err = invoke(["audit"])
    assert err == ""
    assert code == 0
    assert "audit: no flags, 1 warning(s)" in out
    assert "warnings:\n  line 2: unknown event type note.added" in out
    from upper_hand.ledger import load_state

    state = load_state(ledger_path())
    assert state.calls == {}
    assert any(event and event.get("type") == "note.added" for event in state.events)
    code, out, err = invoke(["audit", "--strict"])
    assert err == ""
    assert code == 1
    assert "warnings:\n  line 2: unknown event type note.added" in out


def test_clean_future_ledger_exits_zero(workspace):
    moment = datetime(2026, 12, 8, tzinfo=timezone.utc)
    with frozen_clock(moment):
        invoke(["init", "--method-start", "2026-06-01"])
        _complete_call(moment, "2099-01-01")
        code, _out, err = invoke(
            [
                "claim",
                "Filed a recent claim.",
                "--evidence",
                "notes/later.txt",
                "--expect",
                "pending",
                "--actor",
                "inkwell",
            ]
        )
        assert code == 0, err
        code, out, err = invoke(["audit"])
    assert code == 0, out
    assert err == ""
    assert "audit: no flags" in out
