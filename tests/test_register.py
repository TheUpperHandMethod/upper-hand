import json
from pathlib import Path

from tests.conftest import invoke


def test_registration_refuses_each_missing_field(workspace):
    invoke(["init"])
    omitted = {
        "confidence": ["--confidence", "0.70"],
        "falsifier": ["--falsifier", "the stated outcome does not occur"],
        "resolves": ["--resolves", "2027-01-15"],
        "counter": ["--counter", "a quieter reading of the same notes"],
        "premortem": ["--premortem", "the writeup treats a draft as a finished result"],
    }
    for field, flag in omitted.items():
        args = ["call", "A forecast about the fictional card catalog."]
        for name, piece in omitted.items():
            if name != field:
                args.extend(piece)
        code, _out, err = invoke(args)
        assert code == 1
        assert field in err
        assert "missing" in err
    assert len(Path("ledger.jsonl").read_text().splitlines()) == 1


def test_registration_names_every_missing_field(workspace):
    invoke(["init"])
    code, _out, err = invoke(
        [
            "call",
            "A forecast about the fictional card catalog.",
            "--confidence",
            "0.70",
            "--falsifier",
            "the stated outcome does not occur",
            "--resolves",
            "2027-01-15",
        ]
    )
    assert code == 1
    assert "counter" in err
    assert "premortem" in err
    assert len(Path("ledger.jsonl").read_text().splitlines()) == 1


def test_registration_refuses_confidence_outside_unit_interval(workspace):
    invoke(["init"])
    for confidence in ("0", "0.0", "1", "1.0", "-0.1", "1.5", "nope"):
        code, _out, err = invoke(
            [
                "call",
                "A forecast.",
                "--confidence",
                confidence,
                "--falsifier",
                "the stated outcome does not occur",
                "--resolves",
                "2027-01-15",
                "--counter",
                "a quieter reading of the same notes",
                "--premortem",
                "the writeup treats a draft as a finished result",
            ]
        )
        assert code == 1, confidence
        assert "confidence" in err
        assert len(Path("ledger.jsonl").read_text().splitlines()) == 1


def test_complete_registration_is_stored(workspace):
    invoke(["init"])
    code, out, err = invoke(
        [
            "call",
            "The fictional catalog opens on the announced day.",
            "--confidence",
            "0.70",
            "--falsifier",
            "the stated outcome does not occur",
            "--resolves",
            "2027-01-15",
            "--counter",
            "a quieter reading of the same notes",
            "--premortem",
            "the writeup treats a draft as a finished result",
            "--class",
            "schedule",
            "--actor",
            "inkwell",
        ]
    )
    assert code == 0, err
    assert "registered call-1" in out
    event = json.loads(Path("ledger.jsonl").read_text().splitlines()[1])
    assert event["type"] == "call.registered"
    assert event["data"]["confidence"] == "0.70"
    assert event["data"]["class"] == "schedule"
    assert event["data"]["falsifier"]
    assert event["data"]["premortem"]
    assert event["actor"] == "inkwell"
    assert event["prev"]


def test_second_init_is_refused(workspace):
    invoke(["init"])
    code, _out, err = invoke(["init"])
    assert code == 1
    assert "already exists" in err
    assert len(Path("ledger.jsonl").read_text().splitlines()) == 1


def test_json_stdin_registers_and_flags_override(workspace):
    invoke(["init"])
    payload = json.dumps(
        {
            "text": "The fictional catalog opens on the announced day.",
            "confidence": "0.20",
            "falsifier": "the stated outcome does not occur",
            "resolves": "2027-01-15",
            "counter": "a quieter reading of the same notes",
            "premortem": "the writeup treats a draft as a finished result",
            "actor": "inkwell",
            "class": "schedule",
        }
    )
    code, out, err = invoke(
        ["call", "--json", "--confidence", "0.80"], stdin=payload
    )
    assert code == 0, err
    body = json.loads(out)
    assert body["ok"] is True
    assert body["id"] == "call-1"
    event = json.loads(Path("ledger.jsonl").read_text().splitlines()[1])
    assert event["data"]["confidence"] == "0.80"
    assert event["actor"] == "inkwell"
