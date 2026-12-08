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


def _extend(date: str) -> None:
    code, _out, err = invoke(["method-start", date, "--actor", "inkwell"])
    assert code == 0, err


def test_head_prints_seq_and_hash(workspace):
    _future_ledger()
    lines = read_lines(Path("ledger.jsonl"))
    code, out, err = invoke(["head"])
    assert code == 0, err
    assert out.strip() == f"{len(lines)}:{line_hash(lines[-1])}"
    code, out, err = invoke(["audit", "--head", out.strip()])
    assert code == 0, err
    assert "audit: no flags\n" in out
    assert "head:\n  ok\n  --head matches at seq 2\n" in out
    assert "warnings:\n  none" in out


def test_published_head_allows_growth_and_catches_rollback(workspace):
    _future_ledger()
    _extend("2026-07-01")
    code, published, err = invoke(["head"])
    assert code == 0, err
    published = published.strip()
    assert published.startswith("3:")
    _extend("2026-08-01")
    _extend("2026-09-01")
    code, out, err = invoke(["audit", "--head", published])
    assert code == 0, err
    assert "audit: no flags\n" in out
    assert "--head matches at seq 3 (2 lines appended since)" in out
    five_code, five, five_err = invoke(["head"])
    assert five_code == 0, five_err
    lines = read_lines(Path("ledger.jsonl"))
    Path("ledger.jsonl").write_text("\n".join(lines[:3]) + "\n", encoding="utf-8")
    Path("ledger.head").write_text(f"3 {line_hash(lines[2])}\n", encoding="utf-8")
    code, out, err = invoke(["audit", "--head", five.strip()])
    assert code == 1
    assert err == ""
    assert "rolled back or truncated before published head seq 5" in out
    code, out, err = invoke(["audit", "--head", published])
    assert code == 0, err
    assert "--head matches at seq 3\n" in out


def test_published_head_mismatch_at_seq(workspace):
    _future_ledger()
    _extend("2026-07-01")
    code, out, err = invoke(["audit", "--head", "2:" + ("0" * 64)])
    assert code == 1
    assert err == ""
    assert "head:\n  published head hash does not match seq 2" in out
    assert "rolled back" not in out


def test_audit_checks_each_published_head(workspace):
    _future_ledger()
    _extend("2026-07-01")
    lines = read_lines(Path("ledger.jsonl"))
    early = f"1:{line_hash(lines[0])}"
    latest = f"3:{line_hash(lines[2])}"
    code, out, err = invoke(["audit", "--head", early, "--head", latest])
    assert code == 0, err
    assert "--head matches at seq 1 (2 lines appended since)" in out
    assert "--head matches at seq 3\n" in out
    code, out, err = invoke(["audit", "--head", early, "--head", "2:" + ("ab" * 32)])
    assert code == 1
    assert "--head matches at seq 1 (2 lines appended since)" in out
    assert "published head hash does not match seq 2" in out


def test_bare_head_hash_warns(workspace):
    _future_ledger()
    digest = line_hash(read_lines(Path("ledger.jsonl"))[-1])
    code, out, err = invoke(["audit", "--head", digest])
    assert code == 0, err
    assert "audit: no flags, 1 warning(s)" in out
    assert "head:\n  ok\n  --head matches\n" in out
    assert "warnings:\n  bare --head has no seq; use seq:hash from uh head" in out
    code, out, err = invoke(["audit", "--head", "0" * 64])
    assert code == 1
    assert err == ""
    assert "last line hash does not match --head" in out
    assert "bare --head has no seq; use seq:hash from uh head" in out
    code, _out, err = invoke(["audit", "--head", "not-a-hash"])
    assert code == 1
    assert "--head must be seq:sha256 or a sha256 hex digest" in err
