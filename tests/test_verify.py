import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from upper_hand.ledger import load_state

from tests.conftest import invoke


def _init_claim(evidence, expect="alpha token", regex=False, actor="inkwell"):
    invoke(["init"])
    flag = "--expect-regex" if regex else "--expect"
    code, _out, err = invoke(
        [
            "claim",
            "Finished the fictional batch.",
            "--evidence",
            evidence,
            flag,
            expect,
            "--actor",
            actor,
        ]
    )
    assert code == 0, err


def _lines():
    return Path("ledger.jsonl").read_text(encoding="utf-8").splitlines()


def test_claim_cannot_reach_landed_through_the_claim_path(workspace):
    _init_claim("notes/log.txt")
    state = load_state(Path("ledger.jsonl"))
    claim = state.claims["claim-1"]
    assert claim.label() == "CLAIMED"
    assert claim.verification is None
    types = [event["type"] for event in state.events if event]
    assert types == ["ledger.init", "claim.filed"]
    assert "claim.verified" not in types


def test_verify_fails_when_the_pointer_does_not_resolve(workspace):
    _init_claim("notes/log.txt#L1-L3")
    before = len(_lines())
    code, _out, err = invoke(["verify", "claim-1", "--by", "sable"])
    assert code == 1
    assert "evidence file not found: notes/log.txt" in err
    assert "remains CLAIMED" in err
    assert len(_lines()) == before
    assert load_state(Path("ledger.jsonl")).claims["claim-1"].label() == "CLAIMED"


def test_verify_fails_when_content_does_not_match_expect(workspace):
    _init_claim("notes/log.txt", expect="alpha token")
    Path("notes").mkdir()
    Path("notes/log.txt").write_text("beta token\n", encoding="utf-8")
    before = len(_lines())
    code, _out, err = invoke(["verify", "claim-1", "--by", "sable"])
    assert code == 1
    assert "expected content not found" in err
    assert "remains CLAIMED" in err
    assert len(_lines()) == before
    assert load_state(Path("ledger.jsonl")).claims["claim-1"].verification is None


def test_verify_passes_when_the_cited_lines_match(workspace):
    _init_claim("notes/log.txt#L2-L4", expect="alpha token")
    Path("notes").mkdir()
    Path("notes/log.txt").write_text(
        "header\nalpha token\nfooter\n", encoding="utf-8"
    )
    code, out, err = invoke(["verify", "claim-1", "--by", "sable"])
    assert code == 0, err
    assert "landed claim-1 (verified by sable)" in out
    assert "SELF-VERIFIED" not in out
    state = load_state(Path("ledger.jsonl"))
    claim = state.claims["claim-1"]
    assert claim.label() == "LANDED"
    assert claim.verification is not None
    assert claim.verification.drift["drifted"] is False
    digest = hashlib.sha256(b"alpha token").hexdigest()
    assert claim.verification.content_sha256 == digest
    assert "SELF-VERIFIED" not in Path("CALLS.md").read_text(encoding="utf-8")


def test_drift_is_recorded_when_the_match_moved(workspace):
    _init_claim("notes/log.txt#L1-L2", expect="alpha token")
    Path("notes").mkdir()
    Path("notes/log.txt").write_text(
        "one\ntwo\nalpha token\nfour\n", encoding="utf-8"
    )
    code, out, err = invoke(["verify", "claim-1", "--by", "sable"])
    assert code == 0, err
    assert "content matched outside the filed line range" in out
    assert "filed L1-L2" in out
    assert "found L3-L3" in out
    state = load_state(Path("ledger.jsonl"))
    drift = state.claims["claim-1"].verification.drift
    assert drift["drifted"] is True
    assert drift["filed_at"] == {"start": 1, "end": 2}
    assert drift["found_at"] == {"start": 3, "end": 3}
    assert state.claims["claim-1"].label() == "LANDED"


def test_verify_refuses_claimant_as_verifier_without_self_verify(workspace):
    _init_claim("notes/log.txt", actor="inkwell")
    Path("notes").mkdir()
    Path("notes/log.txt").write_text("alpha token\n", encoding="utf-8")
    before = len(_lines())
    code, _out, err = invoke(["verify", "claim-1", "--by", "inkwell"])
    assert code == 1
    assert "matches the claimant" in err
    assert "--self-verify" in err
    assert len(_lines()) == before
    assert load_state(Path("ledger.jsonl")).claims["claim-1"].label() == "CLAIMED"


def test_self_verified_landing_is_labeled(workspace):
    _init_claim("notes/log.txt", actor="inkwell")
    Path("notes").mkdir()
    Path("notes/log.txt").write_text("alpha token\n", encoding="utf-8")
    code, out, err = invoke(
        ["verify", "claim-1", "--by", "inkwell", "--self-verify"]
    )
    assert code == 0, err
    assert "landed claim-1 (SELF-VERIFIED by inkwell)" in out
    rendered = Path("CALLS.md").read_text(encoding="utf-8")
    assert "LANDED (SELF-VERIFIED)" in rendered
    assert "SELF-VERIFIED" in rendered
    state = load_state(Path("ledger.jsonl"))
    assert state.claims["claim-1"].label() == "LANDED (SELF-VERIFIED)"
    assert state.claims["claim-1"].verification.self_verified is True


def test_substring_is_case_sensitive_and_literal(workspace):
    invoke(["init"])
    Path("notes").mkdir()
    Path("notes/log.txt").write_text("Conflicts: 0\nabc\n", encoding="utf-8")
    code, _out, err = invoke(
        [
            "claim",
            "Checked the log.",
            "--evidence",
            "notes/log.txt",
            "--expect",
            "conflicts: 0",
            "--actor",
            "inkwell",
        ]
    )
    assert code == 0, err
    code, _out, err = invoke(["verify", "claim-1", "--by", "sable"])
    assert code == 1
    assert "expected content not found" in err
    code, _out, err = invoke(
        [
            "claim",
            "Checked the log again.",
            "--evidence",
            "notes/log.txt",
            "--expect",
            "a.c",
            "--actor",
            "inkwell",
        ]
    )
    assert code == 0, err
    code, _out, err = invoke(["verify", "claim-2", "--by", "sable"])
    assert code == 1
    assert load_state(Path("ledger.jsonl")).claims["claim-2"].label() == "CLAIMED"


def test_expect_regex_matches_and_invalid_regex_is_refused(workspace):
    invoke(["init"])
    Path("notes").mkdir()
    Path("notes/log.txt").write_text("abc\n", encoding="utf-8")
    code, _out, err = invoke(
        [
            "claim",
            "Checked the log.",
            "--evidence",
            "notes/log.txt",
            "--expect-regex",
            "(",
            "--actor",
            "inkwell",
        ]
    )
    assert code == 1
    assert "regular expression" in err
    code, _out, err = invoke(
        [
            "claim",
            "Checked the log.",
            "--evidence",
            "notes/log.txt",
            "--expect-regex",
            r"a.c",
            "--actor",
            "inkwell",
        ]
    )
    assert code == 0, err
    code, out, err = invoke(["verify", "claim-1", "--by", "sable"])
    assert code == 0, err
    assert "LANDED" in load_state(Path("ledger.jsonl")).claims["claim-1"].label()


def test_both_expect_flags_are_rejected(workspace):
    invoke(["init"])
    code, _out, err = invoke(
        [
            "claim",
            "Checked the log.",
            "--evidence",
            "notes/log.txt",
            "--expect",
            "alpha",
            "--expect-regex",
            "alpha",
        ]
    )
    assert code == 1
    assert "only one" in err
    assert len(_lines()) == 1


def test_unsupported_anchor_is_rejected(workspace):
    invoke(["init"])
    code, _out, err = invoke(
        ["claim", "Checked the log.", "--evidence", "notes/log.txt#section", "--expect", "alpha"]
    )
    assert code == 1
    assert "path#L12-L18" in err
    assert len(_lines()) == 1


def test_ledger_pointer_matches_another_entry_and_not_itself(workspace):
    invoke(["init"])
    code, _out, err = invoke(
        [
            "call",
            "A distinctive alpha-token-quill forecast.",
            "--confidence",
            "0.50",
            "--falsifier",
            "the token is absent",
            "--resolves",
            "2027-01-15",
            "--counter",
            "the token was a placeholder",
            "--premortem",
            "the token is copied from the claim",
            "--actor",
            "inkwell",
        ]
    )
    assert code == 0, err
    code, _out, err = invoke(
        [
            "claim",
            "The forecast was registered.",
            "--evidence",
            "ledger:call-1",
            "--expect",
            "alpha-token-quill",
            "--actor",
            "inkwell",
        ]
    )
    assert code == 0, err
    code, out, err = invoke(["verify", "claim-1", "--by", "sable"])
    assert code == 0, err
    assert "landed claim-1" in out
    code, _out, err = invoke(
        [
            "claim",
            "This claim cites itself and mentions alpha-token-quill.",
            "--evidence",
            "ledger:claim-2",
            "--expect",
            "alpha-token-quill",
            "--actor",
            "inkwell",
        ]
    )
    assert code == 0, err
    before = len(_lines())
    code, _out, err = invoke(["verify", "claim-2", "--by", "sable"])
    assert code == 1
    assert "ledger entry not found: ledger:claim-2" in err
    assert len(_lines()) == before


def test_second_verify_is_refused(workspace):
    _init_claim("notes/log.txt")
    Path("notes").mkdir()
    Path("notes/log.txt").write_text("alpha token\n", encoding="utf-8")
    assert invoke(["verify", "claim-1", "--by", "sable"])[0] == 0
    before = len(_lines())
    code, _out, err = invoke(["verify", "claim-1", "--by", "sable"])
    assert code == 1
    assert "already LANDED" in err
    assert len(_lines()) == before


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = self.server.body
        status = self.server.status_code
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        return


def _serve(body: bytes, status: int):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.body = body
    server.status_code = status
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/log"
    return server, url


def test_url_verify_matches_the_body_not_the_status(workspace):
    good, good_url = _serve(b"status: ok\nconflicts: 0\n", 200)
    try:
        _init_claim(good_url, expect="conflicts: 0")
        code, out, err = invoke(["verify", "claim-1", "--by", "sable"])
        assert code == 0, err
        assert "landed claim-1" in out
        assert (
            load_state(Path("ledger.jsonl")).claims["claim-1"].verification.content_sha256
            == hashlib.sha256(b"conflicts: 0").hexdigest()
        )
    finally:
        good.shutdown()
        good.server_close()

    bad, bad_url = _serve(b"status: ok\nconflicts: 2\n", 200)
    try:
        code, _out, err = invoke(
            [
                "claim",
                "The page shows a clean log.",
                "--evidence",
                bad_url,
                "--expect",
                "conflicts: 0",
                "--actor",
                "inkwell",
            ]
        )
        assert code == 0, err
        before = len(_lines())
        code, _out, err = invoke(["verify", "claim-2", "--by", "sable"])
        assert code == 1
        assert "response body" in err
        assert "remains CLAIMED" in err
        assert len(_lines()) == before
    finally:
        bad.shutdown()
        bad.server_close()

    missing, missing_url = _serve(b"gone\n", 404)
    try:
        code, _out, err = invoke(
            [
                "claim",
                "The page exists.",
                "--evidence",
                missing_url,
                "--expect",
                "gone",
                "--actor",
                "inkwell",
            ]
        )
        assert code == 0, err
        before = len(_lines())
        code, _out, err = invoke(["verify", "claim-3", "--by", "sable"])
        assert code == 1
        assert "404" in err
        assert len(_lines()) == before
        assert load_state(Path("ledger.jsonl")).claims["claim-3"].label() == "CLAIMED"
    finally:
        missing.shutdown()
        missing.server_close()


def test_json_drives_claim_verify_and_grade(workspace):
    invoke(["init"])
    code, out, err = invoke(
        ["call", "--json"],
        stdin=json.dumps(
            {
                "text": "The fictional shelf count holds.",
                "confidence": "0.60",
                "falsifier": "the count slips",
                "resolves": "2027-04-01",
                "counter": "a later count disagrees",
                "premortem": "the count includes empty drawers",
                "actor": "inkwell",
            }
        ),
    )
    assert code == 0, err
    assert json.loads(out)["id"] == "call-1"
    Path("notes").mkdir()
    Path("notes/log.txt").write_text("alpha token\n", encoding="utf-8")
    code, out, err = invoke(
        ["claim", "--json"],
        stdin=json.dumps(
            {
                "text": "Wrote the log.",
                "evidence": "notes/log.txt",
                "expect": "alpha token",
                "actor": "inkwell",
            }
        ),
    )
    assert code == 0, err
    assert json.loads(out)["state"] == "CLAIMED"
    code, out, err = invoke(
        ["verify", "--json"],
        stdin=json.dumps({"id": "claim-1", "by": "sable", "self_verify": False}),
    )
    assert code == 0, err
    assert json.loads(out)["state"] == "LANDED"
    code, out, err = invoke(
        ["grade", "--json"],
        stdin=json.dumps(
            {
                "id": "call-1",
                "verdict": "right",
                "evidence": "The count held.",
                "actor": "sable",
            }
        ),
    )
    assert code == 0, err
    body = json.loads(out)
    assert body["verdict"] == "right"
    assert "brier:" in body["scorecard"]


def test_verify_help_marks_the_url_check_as_the_network_operation(workspace):
    code, out, _err = invoke(["verify", "--help"])
    assert code == 0
    lowered = out.lower()
    assert "urllib" in lowered
    assert "network-touching" in lowered
    assert "body" in lowered
