import json
from datetime import datetime, timezone
from pathlib import Path

from upper_hand.ledger import canonical, line_hash, read_lines

from tests.conftest import invoke


def _future_ledger():
    moment = datetime(2026, 12, 8, tzinfo=timezone.utc)
    from upper_hand.ledger import frozen_clock

    with frozen_clock(moment):
        assert invoke(["init"])[0] == 0
        code, _out, err = invoke(
            [
                "call",
                "A forecast that stays open.",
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
                "--actor",
                "inkwell",
            ]
        )
    assert code == 0, err


def _rewrite(lines: list[str]) -> None:
    Path("ledger.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_audit_flags_an_edited_last_line(workspace):
    _future_ledger()
    lines = read_lines(Path("ledger.jsonl"))
    tampered = json.loads(lines[-1])
    tampered["actor"] = "tampered"
    lines[-1] = canonical(tampered)
    _rewrite(lines)
    code, out, err = invoke(["audit"])
    assert err == ""
    assert code == 1
    assert "audit: 1 flag(s)" in out
    assert "hash chain:\n  ok" in out
    assert "head:\n  last line hash does not match ledger.head" in out


def test_audit_flags_a_deleted_last_line(workspace):
    _future_ledger()
    lines = read_lines(Path("ledger.jsonl"))
    assert len(lines) == 2
    _rewrite(lines[:-1])
    code, out, _err = invoke(["audit"])
    assert code == 1
    assert "head:\n  ledger has 1 line but ledger.head seq is 2 (truncated)" in out


def test_audit_flags_an_unanchored_append(workspace):
    _future_ledger()
    lines = read_lines(Path("ledger.jsonl"))
    seq = len(lines) + 1
    extra = canonical(
        {
            "actor": "inkwell",
            "data": {"date": "2026-08-01"},
            "id": f"evt-{seq:04d}",
            "prev": line_hash(lines[-1]),
            "seq": seq,
            "subject": "method",
            "ts": "2026-12-08T18:00:00Z",
            "type": "method.start_set",
            "v": 1,
        }
    )
    with Path("ledger.jsonl").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(extra + "\n")
    code, out, _err = invoke(["audit"])
    assert code == 1
    assert "head:\n  ledger has 3 lines but ledger.head seq is 2 (unanchored append)" in out
    assert "hash chain:\n  ok" in out


def test_audit_flags_a_missing_anchor(workspace):
    _future_ledger()
    Path("ledger.head").unlink()
    code, out, _err = invoke(["audit"])
    assert code == 1
    assert "head:\n  ledger.head is missing" in out


def test_head_command_and_external_hash(workspace):
    _future_ledger()
    code, out, err = invoke(["head"])
    assert code == 0, err
    digest = out.strip()
    assert digest == line_hash(read_lines(Path("ledger.jsonl"))[-1])
    code, out, err = invoke(["audit", "--head", digest])
    assert code == 0, err
    assert "audit: no flags" in out
    assert "head:\n  ok\n  --head matches" in out
    code, out, err = invoke(["audit", "--head", "0" * 64])
    assert code == 1
    assert err == ""
    assert "audit: 1 flag(s)" in out
    assert "head:\n  last line hash does not match --head" in out
    code, _out, err = invoke(["audit", "--head", "not-a-hash"])
    assert code == 1
    assert "--head must be a sha256 hex digest" in err
