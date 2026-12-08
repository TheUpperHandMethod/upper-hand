"""Re-read a claim's pointer and match the expectation filed with the claim."""

from __future__ import annotations

import hashlib
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from upper_hand.ledger import (
    Claim,
    State,
    UserError,
    blank,
    load_state,
    record_verification,
    require_ledger,
)
from upper_hand.pointers import FilePointer, LedgerPointer, Pointer, UrlPointer, parse_pointer


@dataclass
class Hit:
    content: str
    start: int
    end: int


@dataclass
class EvidenceHit:
    content_sha256: str
    drift: dict


@dataclass
class EvidenceMiss:
    reason: str


@dataclass
class VerifyOutcome:
    ok: bool
    claim_id: str
    message: str
    event: dict | None = None
    self_verified: bool = False


def _sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _locate(text: str, expect: dict) -> Hit | None:
    kind = expect.get("kind")
    pattern = expect.get("pattern")
    if not isinstance(pattern, str) or pattern == "":
        raise ValueError("expectation pattern is empty")
    if kind == "substring":
        index = text.find(pattern)
        if index < 0:
            return None
        return Hit(pattern, index, index + len(pattern))
    if kind == "regex":
        try:
            compiled = re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"invalid regular expression: {exc}") from exc
        match = compiled.search(text)
        if match is None:
            return None
        return Hit(match.group(0), match.start(), match.end())
    raise ValueError("expectation kind is not substring or regex")


def _line_span(text: str, start: int, end: int) -> tuple[int, int]:
    if text == "":
        return (1, 1)
    start_line = text.count("\n", 0, start) + 1
    last = start if end <= start else end - 1
    end_line = text.count("\n", 0, last) + 1
    return start_line, end_line


def _file_lines(raw: bytes, display: str) -> list[str] | EvidenceMiss:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return EvidenceMiss(f"evidence file is not valid UTF-8: {display}")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _slice(lines: list[str], start: int, end: int) -> str:
    if start > len(lines):
        return ""
    clipped = min(end, len(lines))
    if clipped < start:
        return ""
    return "\n".join(lines[start - 1 : clipped])


def _check_file(pointer: FilePointer, expect: dict, root: Path) -> EvidenceHit | EvidenceMiss:
    path = Path(pointer.path)
    if not path.is_absolute():
        path = root / path
    if not path.exists():
        return EvidenceMiss(f"evidence file not found: {pointer.path}")
    if path.is_dir():
        return EvidenceMiss(f"evidence path is a directory: {pointer.path}")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return EvidenceMiss(f"evidence file could not be read: {pointer.path}: {exc}")
    lines = _file_lines(raw, pointer.path)
    if isinstance(lines, EvidenceMiss):
        return lines
    whole = "\n".join(lines)
    try:
        if pointer.start is not None and pointer.end is not None:
            ranged = _slice(lines, pointer.start, pointer.end)
            hit = _locate(ranged, expect)
            if hit is not None:
                local = _line_span(ranged, hit.start, hit.end)
                return EvidenceHit(
                    content_sha256=_sha256(hit.content),
                    drift={
                        "drifted": False,
                        "filed_at": {"start": pointer.start, "end": pointer.end},
                        "found_at": {
                            "start": pointer.start + local[0] - 1,
                            "end": pointer.start + local[1] - 1,
                        },
                    },
                )
            hit = _locate(whole, expect)
            if hit is None:
                return EvidenceMiss(f"expected content not found in {pointer.path}")
            found = _line_span(whole, hit.start, hit.end)
            return EvidenceHit(
                content_sha256=_sha256(hit.content),
                drift={
                    "drifted": True,
                    "filed_at": {"start": pointer.start, "end": pointer.end},
                    "found_at": {"start": found[0], "end": found[1]},
                },
            )
        hit = _locate(whole, expect)
    except ValueError as exc:
        return EvidenceMiss(str(exc))
    if hit is None:
        return EvidenceMiss(f"expected content not found in {pointer.path}")
    found = _line_span(whole, hit.start, hit.end)
    return EvidenceHit(
        content_sha256=_sha256(hit.content),
        drift={
            "drifted": False,
            "filed_at": None,
            "found_at": {"start": found[0], "end": found[1]},
        },
    )


def _check_ledger(
    pointer: LedgerPointer, claim: Claim, state: State
) -> EvidenceHit | EvidenceMiss:
    if claim.expect is None:
        return EvidenceMiss("claim has no expectation to match")
    chunks: list[str] = []
    for event, line in zip(state.events, state.lines):
        if not isinstance(event, dict):
            continue
        if event.get("subject") == claim.id or event.get("id") == claim.event_id:
            continue
        if event.get("id") == pointer.ref or event.get("subject") == pointer.ref:
            chunks.append(line)
    if not chunks:
        return EvidenceMiss(f"ledger entry not found: ledger:{pointer.ref}")
    try:
        hit = _locate("\n".join(chunks), claim.expect)
    except ValueError as exc:
        return EvidenceMiss(str(exc))
    if hit is None:
        return EvidenceMiss(
            f"expected content not found in ledger entry ledger:{pointer.ref}"
        )
    return EvidenceHit(
        content_sha256=_sha256(hit.content),
        drift={"drifted": False, "filed_at": None, "found_at": None},
    )


def _check_url(pointer: UrlPointer, expect: dict) -> EvidenceHit | EvidenceMiss:
    from upper_hand import __version__

    request = urllib.request.Request(
        pointer.url,
        headers={"User-Agent": f"upper-hand/{__version__}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            status = getattr(response, "status", None) or response.getcode()
            body = response.read()
    except urllib.error.HTTPError as exc:
        return EvidenceMiss(f"URL returned status {exc.code}: {pointer.url}")
    except Exception as exc:
        return EvidenceMiss(f"URL fetch failed: {exc}")
    if status != 200:
        return EvidenceMiss(f"URL returned status {status}: {pointer.url}")
    text = body.decode("utf-8", errors="replace")
    try:
        hit = _locate(text, expect)
    except ValueError as exc:
        return EvidenceMiss(str(exc))
    if hit is None:
        return EvidenceMiss(
            f"expected content not found in URL response body: {pointer.url}"
        )
    return EvidenceHit(
        content_sha256=_sha256(hit.content),
        drift={"drifted": False, "filed_at": None, "found_at": None},
    )


def check_evidence(claim: Claim, state: State, root: Path) -> EvidenceHit | EvidenceMiss:
    if claim.expect is None:
        return EvidenceMiss("claim has no expectation to match")
    try:
        pointer: Pointer = parse_pointer(claim.evidence)
    except ValueError as exc:
        return EvidenceMiss(str(exc))
    try:
        if isinstance(pointer, FilePointer):
            return _check_file(pointer, claim.expect, root)
        if isinstance(pointer, LedgerPointer):
            return _check_ledger(pointer, claim, state)
        if isinstance(pointer, UrlPointer):
            return _check_url(pointer, claim.expect)
    except ValueError as exc:
        return EvidenceMiss(str(exc))
    return EvidenceMiss("unsupported pointer")


def _failure(claim_id: str, message: str) -> VerifyOutcome:
    return VerifyOutcome(ok=False, claim_id=claim_id, message=message)


def perform_verify(
    directory: Path, claim_id: object, by: object, self_verify: bool
) -> VerifyOutcome:
    if blank(claim_id):
        raise UserError("incomplete verify; missing claim id", missing=["claim id"])
    if blank(by):
        raise UserError("incomplete verify; missing verifier", missing=["verifier"])
    verifier = str(by).strip()
    path = require_ledger(directory)
    state = load_state(path)
    identity = str(claim_id).strip()
    claim = state.claims.get(identity)
    if claim is None:
        raise UserError(f"no claim with id {identity}")
    if claim.verification is not None:
        raise UserError(f"claim {claim.id} is already {claim.label()}")
    if verifier == claim.actor and not self_verify:
        return _failure(
            claim.id,
            (
                f"verify refused: verifier {verifier!r} matches the claimant; "
                "pass --self-verify to record a SELF-VERIFIED landing\n"
                f"claim {claim.id} remains CLAIMED"
            ),
        )
    result = check_evidence(claim, state, path.parent)
    if isinstance(result, EvidenceMiss):
        return _failure(
            claim.id,
            f"verify failed: {result.reason}\nclaim {claim.id} remains CLAIMED",
        )
    if claim.expect is None:
        return _failure(
            claim.id,
            f"verify failed: claim has no expectation to match\nclaim {claim.id} remains CLAIMED",
        )
    marked = bool(self_verify and verifier == claim.actor)
    event = record_verification(
        directory,
        claim.id,
        verifier=verifier,
        self_verified=marked,
        pointer=claim.evidence,
        expect=claim.expect,
        content_sha256=result.content_sha256,
        drift=result.drift,
    )
    if marked:
        head = f"landed {claim.id} (SELF-VERIFIED by {verifier})"
    else:
        head = f"landed {claim.id} (verified by {verifier})"
    if result.drift.get("drifted"):
        filed = result.drift.get("filed_at") or {}
        found = result.drift.get("found_at") or {}
        head += (
            "; content matched outside the filed line range "
            f"(filed L{filed.get('start')}-L{filed.get('end')}, "
            f"found L{found.get('start')}-L{found.get('end')})"
        )
    return VerifyOutcome(
        ok=True,
        claim_id=claim.id,
        message=head,
        event=event,
        self_verified=marked,
    )
