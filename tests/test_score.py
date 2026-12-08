import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from upper_hand.ledger import frozen_clock, load_state
from upper_hand.score import brier_pairs, render_scorecard

from tests.conftest import invoke


def _register(text, confidence, resolves, klass, moment):
    with frozen_clock(moment):
        code, _out, err = invoke(
            [
                "call",
                text,
                "--confidence",
                confidence,
                "--falsifier",
                "the stated outcome does not occur",
                "--resolves",
                resolves,
                "--counter",
                "a quieter reading of the same notes",
                "--premortem",
                "the writeup treats a draft as a finished result",
                "--class",
                klass,
                "--actor",
                "inkwell",
            ]
        )
    assert code == 0, err


def test_brier_math_on_a_known_set():
    score = brier_pairs(
        [(Decimal("0.80"), "right"), (Decimal("0.60"), "wrong")]
    )
    assert score == Decimal("0.20")
    demo = brier_pairs(
        [
            (Decimal("0.40"), "wrong"),
            (Decimal("0.80"), "right"),
            (Decimal("0.55"), "wrong"),
        ]
    )
    assert demo == Decimal("0.1675")


def test_forward_rate_excludes_calls_registered_on_or_before_the_cutoff(workspace):
    invoke(["init"])
    _register(
        "A pre-cutoff forecast.",
        "0.25",
        "2026-05-10",
        "old",
        datetime(2026, 5, 1, tzinfo=timezone.utc),
    )
    with frozen_clock(datetime(2026, 6, 1, tzinfo=timezone.utc)):
        code, _out, err = invoke(["method-start", "2026-06-01", "--actor", "inkwell"])
    assert code == 0, err
    _register(
        "A post-cutoff forecast.",
        "0.50",
        "2026-07-10",
        "new",
        datetime(2026, 7, 1, tzinfo=timezone.utc),
    )
    with frozen_clock(datetime(2026, 8, 1, tzinfo=timezone.utc)):
        invoke(
            [
                "grade",
                "call-1",
                "--verdict",
                "wrong",
                "--evidence",
                "It did not happen.",
                "--actor",
                "sable",
            ]
        )
        code, out, err = invoke(
            [
                "grade",
                "call-2",
                "--verdict",
                "right",
                "--evidence",
                "It happened.",
                "--actor",
                "sable",
            ]
        )
    assert code == 0, err
    assert "method start: 2026-06-01" in out
    assert "all-time rate: 0.500 (1/2)" in out
    assert "forward rate: 1.000 (1/1)" in out
    assert "graded calls outside the window: 1" in out
    assert "brier: 0.1563" in out
    assert "new: 1.000 (1/1)" in out
    assert "old: 0.000 (0/1)" in out
    state = load_state(Path("ledger.jsonl"))
    assert render_scorecard(state).count("method start: 2026-06-01") == 1


def test_method_start_change_appends_and_is_shown(workspace):
    invoke(["init"])
    code, out, err = invoke(["method-start", "2026-06-01"])
    assert code == 0, err
    earlier = Path("ledger.jsonl").read_text(encoding="utf-8").splitlines()
    code, out, err = invoke(["method-start", "2026-07-01", "--actor", "sable"])
    assert code == 0, err
    lines = Path("ledger.jsonl").read_text(encoding="utf-8").splitlines()
    assert lines[0] == earlier[0]
    assert lines[1] == earlier[1]
    assert json.loads(lines[1])["data"]["date"] == "2026-06-01"
    assert json.loads(lines[2])["data"]["date"] == "2026-07-01"
    rendered = Path("CALLS.md").read_text(encoding="utf-8")
    assert "method start: 2026-07-01" in rendered
    assert "previous: 2026-06-01" in rendered


def test_scorecard_text_and_json(workspace):
    invoke(["init"])
    _register(
        "A pre-cutoff forecast.",
        "0.25",
        "2026-05-10",
        "old",
        datetime(2026, 5, 1, tzinfo=timezone.utc),
    )
    with frozen_clock(datetime(2026, 6, 1, tzinfo=timezone.utc)):
        invoke(["method-start", "2026-06-01"])
    _register(
        "A post-cutoff forecast.",
        "0.50",
        "2026-07-10",
        "new",
        datetime(2026, 7, 1, tzinfo=timezone.utc),
    )
    with frozen_clock(datetime(2026, 8, 1, tzinfo=timezone.utc)):
        invoke(
            [
                "grade",
                "call-1",
                "--verdict",
                "wrong",
                "--evidence",
                "It did not happen.",
            ]
        )
        invoke(
            [
                "grade",
                "call-2",
                "--verdict",
                "right",
                "--evidence",
                "It happened.",
            ]
        )
        code, out, err = invoke(["scorecard"])
    assert code == 0, err
    assert out == render_scorecard(load_state(Path("ledger.jsonl")))
    assert "all-time rate: 0.500 (1/2)" in out
    assert "forward rate: 1.000 (1/1)" in out
    assert "brier: 0.1563" in out
    assert "new: 1.000 (1/1)" in out
    assert "old: 0.000 (0/1)" in out
    code, out, err = invoke(["scorecard", "--json"])
    assert code == 0, err
    body = json.loads(out)
    assert body["ok"] is True
    assert body["scorecard"] == render_scorecard(load_state(Path("ledger.jsonl")))


def test_second_grade_is_refused(workspace):
    invoke(["init"])
    _register(
        "A forecast.",
        "0.70",
        "2027-01-15",
        "schedule",
        datetime(2026, 12, 8, tzinfo=timezone.utc),
    )
    code, _out, err = invoke(
        ["grade", "call-1", "--verdict", "right", "--evidence", "It happened."]
    )
    assert code == 0, err
    before = Path("ledger.jsonl").read_text(encoding="utf-8")
    code, _out, err = invoke(
        ["grade", "call-1", "--verdict", "wrong", "--evidence", "A later note."]
    )
    assert code == 1
    assert "already graded" in err
    assert Path("ledger.jsonl").read_text(encoding="utf-8") == before
    assert load_state(Path("ledger.jsonl")).calls["call-1"].grade.verdict == "right"


def test_state_derivation_survives_a_reload(workspace):
    invoke(["init"])
    _register(
        "A forecast that survives a reload.",
        "0.70",
        "2027-01-15",
        "schedule",
        datetime(2026, 12, 8, tzinfo=timezone.utc),
    )
    invoke(
        [
            "grade",
            "call-1",
            "--verdict",
            "right",
            "--evidence",
            "It happened.",
            "--actor",
            "sable",
        ]
    )
    earlier = load_state(Path("ledger.jsonl"))
    second = load_state(Path("ledger.jsonl"))
    assert second.calls["call-1"].grade.verdict == "right"
    assert second.calls["call-1"].confidence == Decimal("0.70")
    assert second.calls["call-1"].text == earlier.calls["call-1"].text
    import os
    import subprocess
    import sys

    env = os.environ.copy()
    src = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import json; from pathlib import Path; "
                "from upper_hand.ledger import load_state; "
                "state = load_state(Path('ledger.jsonl')); "
                "call = state.calls['call-1']; "
                "print(json.dumps({'verdict': call.grade.verdict, "
                "'confidence': format(call.confidence, 'f')}))"
            ),
        ],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    body = json.loads(proc.stdout)
    assert body == {"verdict": "right", "confidence": "0.70"}
