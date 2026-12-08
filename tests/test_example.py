from datetime import datetime, timezone
from pathlib import Path

from upper_hand.audit import audit_directory
from upper_hand.ledger import chain_problems, frozen_clock, load_state
from upper_hand.render import render_text
from upper_hand.verify import EvidenceHit, EvidenceMiss, check_evidence

from tests.conftest import ROOT

EXAMPLE = ROOT / "examples" / "vellum-index"


def test_fictional_example_replays_and_its_render_matches():
    state = load_state(EXAMPLE / "ledger.jsonl")
    assert len(state.calls) == 12
    assert len(state.claims) == 2
    labels = sorted(claim.label() for claim in state.claims.values())
    assert labels == ["CLAIMED", "LANDED"]
    landed = next(claim for claim in state.claims.values() if claim.label() == "LANDED")
    claimed = next(claim for claim in state.claims.values() if claim.label() == "CLAIMED")
    assert landed.verification is not None
    assert landed.verification.self_verified is False
    assert chain_problems(state.lines) == []
    assert (EXAMPLE / "CALLS.md").read_text(encoding="utf-8") == render_text(state)
    hit = check_evidence(landed, state, EXAMPLE)
    assert isinstance(hit, EvidenceHit)
    assert hit.content_sha256 == landed.verification.content_sha256
    miss = check_evidence(claimed, state, EXAMPLE)
    assert isinstance(miss, EvidenceMiss)
    assert "not found" in miss.reason
    with frozen_clock(datetime(2026, 12, 8, tzinfo=timezone.utc)):
        report, code = audit_directory(EXAMPLE)
    assert code == 1
    assert "call-7 resolves 2026-11-15" in report
    assert "claim-1 filed 2026-09-15T15:00:00Z by inkwell" in report
    assert not (EXAMPLE / "notes" / "shelf-map.txt").exists()
    assert (EXAMPLE / "notes" / "import-log.txt").is_file()
