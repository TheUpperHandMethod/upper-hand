import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from upper_hand.ledger import (
    append_event,
    canonical,
    chain_problems,
    frozen_clock,
    ledger_path,
    line_hash,
    load_state,
    read_lines,
)

from tests.conftest import ROOT, invoke

FIXTURE = ROOT / "tests" / "fixtures" / "legacy_scorecard_synthetic.json"
WHEN = datetime(2026, 12, 8, tzinfo=timezone.utc)


def _init():
    with frozen_clock(WHEN):
        code, _out, err = invoke(["init", "--method-start", "2026-06-01"])
    assert code == 0, err


def _import(extra=None, source=FIXTURE):
    args = ["import", str(source), "--actor", "import", "--accept-missing-evidence"]
    if extra:
        args.extend(extra)
    with frozen_clock(WHEN):
        return invoke(args)


def test_strict_errors_leave_the_ledger_unchanged(workspace, tmp_path):
    _init()
    before = Path("ledger.jsonl").read_bytes()
    with frozen_clock(WHEN):
        code, out, err = invoke(["import", str(FIXTURE), "--actor", "import"])
    assert code == 1
    assert "entries[6]: RIGHT/WRONG without outcome" in err
    assert "SYNTHETIC" not in err
    assert Path("ledger.jsonl").read_bytes() == before
    bad = {
        "ledger_created": "2026-06-01",
        "entries": [
            {"date": "06-01", "call": "SYNTHETIC bad date", "score": "TOO EARLY"},
            {"date": "2026-07-01", "call": "  ", "score": "TOO EARLY"},
            {"date": "2026-07-02", "call": "SYNTHETIC bad score", "score": "MAYBE"},
            {
                "date": "2026-07-03",
                "call": "SYNTHETIC bad probability",
                "score": "TOO EARLY",
                "probability": True,
            },
            {"date": "2026-07-04", "call": "SYNTHETIC dup", "score": "TOO EARLY"},
            {"date": "2026-07-04", "call": "SYNTHETIC dup", "score": "GRADED"},
            "not-an-object",
        ],
    }
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    before = Path("ledger.jsonl").read_bytes()
    with frozen_clock(WHEN):
        code, _out, err = invoke(["import", str(path), "--actor", "import"])
    assert code == 1
    for snippet in (
        "entries[0]: date is not ISO",
        "entries[1]: missing call",
        "entries[2]: unknown score",
        "entries[3]: bad probability",
        "entries[5]: duplicate identity",
        "entries[6]: record must be an object",
    ):
        assert snippet in err
    assert "SYNTHETIC" not in err
    assert Path("ledger.jsonl").read_bytes() == before


def test_pathological_source_values_are_user_errors(workspace, tmp_path):
    _init()
    before = Path("ledger.jsonl").read_bytes()

    path = tmp_path / "huge.json"
    path.write_text(
        '{"ledger_created":"2026-06-01","entries":[{"date":"2026-07-01",'
        '"call":"SYNTHETIC huge integer","score":"TOO EARLY",'
        '"base_rate_at_registration":' + ("9" * 5000) + "}]}",
        encoding="utf-8",
    )
    code, out, err = invoke(["import", str(path), "--actor", "import"])
    assert code == 1
    assert out == ""
    assert "Traceback" not in err
    assert "value cannot be stored" in err
    assert Path("ledger.jsonl").read_bytes() == before

    nested = '{"ledger_created":"2026-06-01","entries":[' + ("[" * 100000) + "1" + ("]" * 100000) + "]}"
    path.write_text(nested, encoding="utf-8")
    code, out, err = invoke(["import", str(path), "--actor", "import"])
    assert code == 1
    assert out == ""
    assert "Traceback" not in err
    assert "too deeply nested" in err
    assert Path("ledger.jsonl").read_bytes() == before

    surrogate = {
        "ledger_created": "2026-06-01",
        "entries": [
            {
                "date": "2026-07-01",
                "call": "SYNTHETIC " + chr(0xD800),
                "score": "TOO EARLY",
            }
        ],
    }
    path.write_text(json.dumps(surrogate), encoding="utf-8")
    code, out, err = invoke(["import", str(path), "--actor", "import"])
    assert code == 1
    assert out == ""
    assert "Traceback" not in err
    assert "entries[0]: string cannot be stored" in err
    assert Path("ledger.jsonl").read_bytes() == before


def _surrogate_record(**overrides):
    record = {
        "date": "2026-07-01",
        "call": "SYNTHETIC safe call text",
        "score": "TOO EARLY",
        "call_class": "wire",
        "probability": 0.5,
        "falsifier": "a falsifier",
        "counter_read": "a counter",
        "pre_mortem": "a pre-mortem",
        "outcome": "an outcome",
    }
    record.update(overrides)
    return record


def test_surrogate_in_any_string_is_rejected(workspace, tmp_path):
    _init()
    before = Path("ledger.jsonl").read_bytes()
    lone = "SYNTHETIC " + chr(0xD800)
    fields = {
        "falsifier": _surrogate_record(falsifier=lone),
        "counter_read": _surrogate_record(counter_read=lone),
        "pre_mortem": _surrogate_record(pre_mortem=lone),
        "call_class": _surrogate_record(call_class=lone),
        "outcome": _surrogate_record(score="RIGHT", outcome=lone),
        "nested legacy": _surrogate_record(source_tier={"note": {"text": lone}}),
    }
    path = tmp_path / "surrogate.json"
    for label, record in fields.items():
        path.write_text(
            json.dumps({"ledger_created": "2026-06-01", "entries": [record]}),
            encoding="utf-8",
        )
        code, out, err = invoke(["import", str(path), "--actor", "import"])
        assert code == 1, label
        assert out == "", label
        assert "Traceback" not in err, label
        assert "entries[0]: string cannot be stored" in err, label
        assert Path("ledger.jsonl").read_bytes() == before, label


def test_accept_mode_grades_without_outcome_text(workspace):
    _init()
    code, out, err = _import()
    assert code == 0, err
    assert "accepted" not in err
    state = load_state(ledger_path())
    batch = next(iter(state.imports.values()))
    assert batch["accepted_missing_evidence"] == 1
    assert batch["counts"]["registered"] == 14
    assert batch["counts"]["graded_wrong"] == 3
    missing = [
        call
        for call in state.calls.values()
        if call.grade is not None and call.grade.evidence_missing
    ]
    assert len(missing) == 1
    assert missing[0].grade.evidence == "(no outcome text in source)"
    assert "publish this head" in out


def test_import_event_records_the_source_and_markers(workspace):
    _init()
    code, _out, err = _import()
    assert code == 0, err
    raw = FIXTURE.read_bytes()
    state = load_state(ledger_path())
    event = next(
        item for item in state.events if item and item.get("type") == "ledger.imported"
    )
    data = event["data"]
    assert data["source_sha256"] == __import__("hashlib").sha256(raw).hexdigest()
    assert data["source_bytes"] == len(raw)
    assert data["source_name"] == FIXTURE.name
    assert data["lists"] == {"entries": 13, "calls": 1}
    assert data["entry_count"] == 14
    assert data["parent_import"] is None
    call = next(item for item in state.calls.values() if item.text.startswith("SYNTHETIC the east"))
    assert call.imported is True
    assert call.import_batch == event["id"]
    assert str(call.ts.date()) == "2026-12-08"
    assert call.source_date.isoformat() == "2026-07-01"
    assert call.confidence is not None
    assert format(call.confidence, "f") == "0.62"
    registered = next(
        item
        for item in state.events
        if item and item.get("type") == "call.registered" and item.get("subject") == call.id
    )
    marker = registered["data"]["imported"]
    assert marker["batch"] == event["id"]
    assert marker["source_list"] == "entries"
    assert marker["source_index"] == 0
    assert marker["legacy_score"] == "RIGHT"
    assert marker["reconstructed"] is False
    assert "counter_read" in registered["data"]["legacy"]
    assert "verdict" in registered["data"]["legacy"]
    assert "brier" not in registered["data"]
    word = next(item for item in state.calls.values() if "two hours" in item.text)
    assert word.confidence is None
    assert word.resolves is None
    early = next(item for item in state.calls.values() if "april pilot" in item.text)
    assert early.imported and early.source_date.isoformat() == "2026-04-02"
    reg = next(
        item
        for item in state.events
        if item and item.get("subject") == early.id and item.get("type") == "call.registered"
    )
    assert reg["data"]["imported"]["reconstructed"] is True
    assert reg["ts"].startswith("2026-12-08")


def test_same_file_reimport_is_a_noop(workspace):
    _init()
    assert _import()[0] == 0
    before = Path("ledger.jsonl").read_bytes()
    code, out, err = _import()
    assert code == 0, err
    assert "already imported" in out
    assert "nothing appended" in out
    assert Path("ledger.jsonl").read_bytes() == before


def test_reimport_refuses_a_tampered_ledger_or_stale_head(workspace):
    _init()
    assert _import()[0] == 0
    path = ledger_path()
    lines = read_lines(path)
    original = path.read_bytes()
    tampered = json.loads(lines[0])
    tampered["actor"] = "tampered"
    lines[0] = canonical(tampered)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code, out, err = _import()
    assert code == 1
    assert out == ""
    assert "already imported" not in err
    assert "hash chain" in err
    assert path.read_bytes() != original
    assert len(read_lines(path)) == len(lines)

    path.write_bytes(original)
    head = Path("ledger.head")
    seq, _digest = head.read_text(encoding="utf-8").split()
    head.write_text(f"{seq} {'cd' * 32}\n", encoding="utf-8")
    code, out, err = _import()
    assert code == 1
    assert out == ""
    assert "already imported" not in err
    assert "ledger.head" in err
    assert path.read_bytes() == original


def test_grown_file_imports_only_new_rows(workspace, tmp_path):
    _init()
    assert _import()[0] == 0
    before_calls = len(load_state(ledger_path()).calls)
    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    document["entries"].append(
        {
            "date": "2026-10-01",
            "call": "SYNTHETIC a newly added october row.",
            "verdict": "it is new",
            "score": "TOO EARLY",
            "call_class": "wire",
            "probability": 0.41,
            "resolution_date": "2099-10-01",
        }
    )
    grown = tmp_path / "grown.json"
    grown.write_text(json.dumps(document), encoding="utf-8")
    code, out, err = _import(source=grown)
    assert code == 0, err
    assert "registered 1" in out
    assert len(load_state(ledger_path()).calls) == before_calls + 1


def test_a_later_grade_is_appended(workspace, tmp_path):
    _init()
    original = {
        "ledger_created": "2026-06-01",
        "entries": [
            {
                "date": "2026-07-15",
                "call": "SYNTHETIC the later grade starts ungraded.",
                "verdict": "waiting",
                "score": "TOO EARLY",
                "call_class": "wire",
                "probability": 0.44,
                "falsifier": "the row stays open",
                "resolution_date": "2099-07-15",
                "strongest_counter_read": "it may stay early",
                "pre_mortem": "the date slips",
            }
        ],
    }
    path = tmp_path / "early.json"
    path.write_text(json.dumps(original), encoding="utf-8")
    assert invoke(["import", str(path), "--actor", "import"])[0] == 0
    graded = json.loads(path.read_text(encoding="utf-8"))
    graded["entries"][0]["score"] = "RIGHT"
    graded["entries"][0]["outcome"] = "the row resolved"
    path.write_text(json.dumps(graded), encoding="utf-8")
    before = len(read_lines(ledger_path()))
    code, out, err = invoke(["import", str(path), "--actor", "import"])
    assert code == 0, err
    assert "registered 0" in out
    assert "graded right 1" in out
    lines = read_lines(ledger_path())
    assert len(lines) == before + 2
    state = load_state(ledger_path())
    call = next(iter(state.calls.values()))
    assert call.grade is not None and call.grade.verdict == "right"
    assert call.record_sha256
    types = [json.loads(line)["type"] for line in lines[-2:]]
    assert types == ["ledger.imported", "call.graded"]


def test_drift_exits_2_and_writes_nothing(workspace, tmp_path):
    _init()
    document = {
        "ledger_created": "2026-06-01",
        "entries": [
            {
                "date": "2026-07-16",
                "call": "SYNTHETIC drift changes a falsifier.",
                "score": "TOO EARLY",
                "call_class": "book",
                "probability": 0.51,
                "falsifier": "original falsifier",
                "resolution_date": "2099-01-02",
                "counter_read": "a counter",
                "pre_mortem": "a pre-mortem",
            }
        ],
    }
    path = tmp_path / "drift.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    assert invoke(["import", str(path), "--actor", "import"])[0] == 0
    before = Path("ledger.jsonl").read_bytes()
    document["entries"][0]["falsifier"] = "a different falsifier"
    path.write_text(json.dumps(document), encoding="utf-8")
    code, out, err = invoke(["import", str(path), "--actor", "import"])
    assert code == 2
    assert out == ""
    assert "record changed" in err
    assert "SYNTHETIC" not in err
    assert Path("ledger.jsonl").read_bytes() == before


def test_head_corruption_after_import_is_flagged(workspace):
    _init()
    assert _import()[0] == 0
    head = Path("ledger.head")
    seq, _digest = head.read_text(encoding="utf-8").split()
    head.write_text(f"{seq} {'ab' * 32}\n", encoding="utf-8")
    code, out, _err = invoke(["audit"])
    assert code == 1
    assert "last line hash does not match ledger.head" in out


def test_forged_batch_is_treated_as_native(workspace):
    _init()
    append_event(
        ledger_path(),
        type="call.registered",
        actor="import",
        subject="call-9",
        data={
            "text": "SYNTHETIC forged batch",
            "imported": {"batch": "evt-9999", "source_date": "2026-07-01"},
        },
    )
    code, out, _err = invoke(["audit"])
    assert code == 1
    assert "orphan batch evt-9999 on call-9" in out
    incomplete = out.split("incomplete entries:")[1].split("conflicts:")[0]
    assert "call-9" in incomplete
    assert "imported (legacy):" not in out
    state = load_state(ledger_path())
    assert state.calls["call-9"].imported is False


def test_legacy_scorecard_uses_source_date_and_spares_native_brier(workspace):
    _init()
    with frozen_clock(datetime(2026, 7, 1, tzinfo=timezone.utc)):
        code, _out, err = invoke(
            [
                "call",
                "SYNTHETIC a native forecast.",
                "--confidence",
                "0.50",
                "--falsifier",
                "it does not happen",
                "--resolves",
                "2099-01-01",
                "--counter",
                "a counter",
                "--premortem",
                "a pre-mortem",
                "--class",
                "native",
                "--actor",
                "inkwell",
            ]
        )
    assert code == 0, err
    with frozen_clock(datetime(2026, 8, 1, tzinfo=timezone.utc)):
        assert invoke(
            [
                "grade",
                "call-1",
                "--verdict",
                "right",
                "--evidence",
                "it happened",
                "--actor",
                "sable",
            ]
        )[0] == 0
    assert _import()[0] == 0
    code, out, err = invoke(["scorecard"])
    assert code == 0, err
    native, legacy = out.split("imported (legacy):", 1)
    assert "brier: 0.2500" in native
    assert "all-time rate: 1.000 (1/1)" in native
    assert "forward rate: 1.000 (1/1)" in native
    assert "counts calls with source date after 2026-06-01" in legacy
    assert "forward rate: 0.500 (3/6)" in legacy
    assert "graded calls outside the window: 1" in legacy
    assert "brier: 0.0796" in legacy
    assert "book:" in legacy and "forward:" in legacy and "wire:" in legacy
    code, out, err = invoke(["scorecard", "--json"])
    body = json.loads(out)
    assert "imported (legacy):" in body["scorecard"]
    assert "counts calls with source date after 2026-06-01" in body["scorecard"]


def test_legacy_class_block_keeps_other_names_and_a_missing_class(workspace, tmp_path):
    _init()
    document = {
        "ledger_created": "2026-06-01",
        "entries": [
            {
                "date": "2026-07-01",
                "call": "SYNTHETIC an other-class row.",
                "score": "RIGHT",
                "call_class": "other",
                "probability": 0.7,
                "outcome": "it held",
                "resolution_date": "2099-01-01",
            },
            {
                "date": "2026-07-02",
                "call": "SYNTHETIC a row with no class.",
                "score": "WRONG",
                "probability": 0.3,
                "outcome": "it missed",
                "resolution_date": "2099-01-02",
            },
        ],
    }
    path = tmp_path / "classes.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    assert _import(source=path)[0] == 0
    _code, out, err = invoke(["scorecard"])
    assert err == ""
    legacy = out.split("imported (legacy):", 1)[1]
    assert "other: 1.000 (1/1)" in legacy
    assert "<missing>: 0.000 (0/1)" in legacy


def test_missing_class_label_does_not_collide(workspace, tmp_path):
    _init()
    document = {
        "ledger_created": "2026-06-01",
        "entries": [
            {
                "date": "2026-07-01",
                "call": "SYNTHETIC a class named none.",
                "score": "RIGHT",
                "call_class": "(none)",
                "probability": 0.7,
                "outcome": "it held",
                "resolution_date": "2099-01-01",
            },
            {
                "date": "2026-07-02",
                "call": "SYNTHETIC a row with no class at all.",
                "score": "WRONG",
                "probability": 0.3,
                "outcome": "it missed",
                "resolution_date": "2099-01-02",
            },
        ],
    }
    path = tmp_path / "none.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    assert _import(source=path)[0] == 0
    legacy = invoke(["scorecard"])[1].split("imported (legacy):", 1)[1]
    assert "(none): 1.000 (1/1)" in legacy
    assert "<missing>: 0.000 (0/1)" in legacy
    before = Path("ledger.jsonl").read_bytes()
    reserved = {
        "ledger_created": "2026-06-01",
        "entries": [
            {
                "date": "2026-07-03",
                "call": "SYNTHETIC a reserved class name.",
                "score": "TOO EARLY",
                "call_class": "<missing>",
            }
        ],
    }
    path.write_text(json.dumps(reserved), encoding="utf-8")
    code, out, err = invoke(["import", str(path), "--actor", "import"])
    assert code == 1
    assert out == ""
    assert "entries[0]: call_class is reserved" in err
    assert Path("ledger.jsonl").read_bytes() == before


def test_audit_is_clean_until_a_batch_count_is_wrong(workspace):
    _init()
    assert _import()[0] == 0
    code, out, err = invoke(["audit"])
    assert code == 0, out
    assert err == ""
    assert "imported (legacy):" in out
    assert "incomplete entries:\n  none" in out
    path = ledger_path()
    lines = read_lines(path)
    event = json.loads(lines[2])
    assert event["type"] == "ledger.imported"
    event["data"]["counts"]["registered"] = 99
    lines[2] = canonical(event)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code, out, _err = invoke(["audit"])
    assert code == 1
    assert "batch count mismatch" in out
    assert chain_problems(read_lines(path))


def test_published_head_detects_rollback_after_import(workspace):
    _init()
    code, out, err = _import()
    assert code == 0, err
    published = [line for line in out.splitlines() if line.startswith("head ")][0].split()[1]
    lines = read_lines(ledger_path())
    Path("ledger.jsonl").write_text(lines[0] + "\n", encoding="utf-8")
    Path("ledger.head").write_text(f"1 {line_hash(lines[0])}\n", encoding="utf-8")
    code, out, err = invoke(["audit", "--head", published])
    assert code == 1
    assert err == ""
    assert "rolled back or truncated before published head seq" in out


def test_import_refuses_a_git_work_tree(tmp_path, monkeypatch):
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not available")
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run([git, "init"], cwd=repo, check=True, capture_output=True)
    monkeypatch.chdir(repo)
    code, _out, err = invoke(
        ["import", str(FIXTURE), "--actor", "import", "--accept-missing-evidence"]
    )
    assert code == 1
    assert "git work tree" in err
    assert not (repo / "ledger.jsonl").exists()
    assert not (ROOT / "ledger.jsonl").exists()
    with frozen_clock(WHEN):
        assert invoke(["init"])[0] == 0
        code, out, err = invoke(
            [
                "import",
                str(FIXTURE),
                "--actor",
                "import",
                "--accept-missing-evidence",
                "--allow-in-repo",
            ]
        )
    assert code == 0, err
    assert "imported import-1" in out
    assert (repo / "ledger.jsonl").is_file()


def test_import_guard_does_not_need_git_on_path(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setenv("PATH", "/nonexistent")
    code, _out, err = invoke(
        ["import", str(FIXTURE), "--actor", "import", "--accept-missing-evidence"]
    )
    assert code == 1
    assert "git work tree" in err
    assert not (repo / "ledger.jsonl").exists()
    gitfile = tmp_path / "linked"
    gitfile.mkdir()
    (gitfile / ".git").write_text("gitdir: /somewhere\n", encoding="utf-8")
    monkeypatch.chdir(gitfile)
    code, _out, err = invoke(["import", str(FIXTURE), "--actor", "import"])
    assert code == 1
    assert "git work tree" in err


def test_render_labels_imported_calls(workspace):
    _init()
    assert _import()[0] == 0
    text = Path("CALLS.md").read_text(encoding="utf-8")
    assert "(imported)" in text
    assert "source date: 2026-07-01" in text


def test_native_audit_matches_v0_1_1(workspace):
    code, _out, err = invoke(["init"])
    assert code == 0, err
    code, out, err = invoke(["audit"])
    assert code == 0
    assert err == ""
    assert out == (
        "audit: no flags\n"
        "hash chain:\n"
        "  ok\n"
        "head:\n"
        "  ok\n"
        "stale CLAIMED claims (older than 14 days):\n"
        "  none\n"
        "overdue ungraded calls:\n"
        "  none\n"
        "incomplete entries:\n"
        "  none\n"
        "warnings:\n"
        "  none\n"
    )


def test_repo_has_no_calls_scorecard_outside_fixtures():
    found = [
        path
        for path in ROOT.rglob("calls_scorecard.json")
        if "tests/fixtures" not in path.as_posix()
    ]
    assert found == []
    for path in ROOT.rglob("*.json"):
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith("tests/fixtures/"):
            continue
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        assert not (
            isinstance(obj, dict) and "ledger_created" in obj and "entries" in obj
        ), rel


def test_scorecard_fixtures_use_synthetic_call_text():
    seen = 0
    for path in sorted((ROOT / "tests" / "fixtures").glob("*.json")):
        obj = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(obj, dict) or "ledger_created" not in obj or "entries" not in obj:
            continue
        for list_name in ("entries", "calls"):
            for record in obj.get(list_name) or []:
                if isinstance(record, dict) and isinstance(record.get("call"), str):
                    assert record["call"].startswith("SYNTHETIC"), path.name
                    seen += 1
    assert seen >= 14
