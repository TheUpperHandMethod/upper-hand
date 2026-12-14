"""Append-only JSONL event ledger.

Each line is one event. State is derived by replaying the file. Lines are
never rewritten. The ``prev`` field of each line is the sha256 of the previous
line, so ``uh audit`` can see a hand edit that breaks the chain.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterator

LEDGER_NAME = "ledger.jsonl"
CALLS_NAME = "CALLS.md"
HEAD_NAME = "ledger.head"

KNOWN_TYPES = frozenset(
    {
        "ledger.init",
        "method.start_set",
        "call.registered",
        "claim.filed",
        "claim.verified",
        "call.graded",
        "ledger.imported",
    }
)

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_clock_override: datetime | None = None


class UserError(Exception):
    def __init__(self, message: str, *, missing: list[str] | None = None):
        super().__init__(message)
        self.missing = list(missing or [])


class DriftError(UserError):
    """The source changed an imported call in a way that is not a new grade."""


def tool_version() -> str:
    from upper_hand import __version__

    return __version__


def blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


@contextmanager
def frozen_clock(moment: datetime) -> Iterator[datetime]:
    """Pin event timestamps for the demo and tests.

    Ordinary commands leave this unset and use the system clock. There is no
    command-line switch to backdate an entry.
    """

    global _clock_override
    if moment.tzinfo is None:
        raise UserError("clock must be timezone-aware")
    previous = _clock_override
    pinned = moment.astimezone(timezone.utc).replace(microsecond=0)
    _clock_override = pinned
    try:
        yield pinned
    finally:
        _clock_override = previous


def utcnow() -> datetime:
    if _clock_override is not None:
        return _clock_override
    return datetime.now(timezone.utc).replace(microsecond=0)


def format_ts(moment: datetime) -> str:
    return (
        moment.astimezone(timezone.utc)
        .replace(microsecond=0)
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    )


def parse_ts(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("ts is not a string")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        raise ValueError("ts is missing a timezone")
    return parsed.astimezone(timezone.utc)


def parse_day(value: object) -> date:
    token = str(value).strip()
    if not _DATE.fullmatch(token):
        raise UserError(f"invalid date {token!r}; use YYYY-MM-DD")
    try:
        return date.fromisoformat(token)
    except ValueError as exc:
        raise UserError(f"invalid date {token!r}; use YYYY-MM-DD") from exc


def parse_confidence(value: object) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise UserError("confidence must be in (0, 1)")
    if isinstance(value, Decimal):
        number = value
    else:
        token = str(value).strip()
        try:
            number = Decimal(token)
        except InvalidOperation as exc:
            raise UserError("confidence must be in (0, 1)") from exc
    if not number.is_finite() or number <= 0 or number >= 1:
        raise UserError("confidence must be in (0, 1)")
    return number


def confidence_token(value: object) -> str:
    if isinstance(value, str):
        token = value.strip()
        parse_confidence(token)
        return token
    if isinstance(value, Decimal):
        parse_confidence(value)
        return format(value, "f")
    if isinstance(value, float):
        token = format(Decimal(str(value)), "f")
        parse_confidence(token)
        return token
    if isinstance(value, int):
        token = str(value)
        parse_confidence(token)
        return token
    raise UserError("confidence must be in (0, 1)")


def clean_actor(actor: object, default: str = "local") -> str:
    if blank(actor):
        return default
    return str(actor).strip()


def canonical(event: dict) -> str:
    return json.dumps(
        event, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )


def line_hash(line: str) -> str:
    return hashlib.sha256(line.encode("utf-8")).hexdigest()


def ledger_path(directory: Path | None = None) -> Path:
    return (directory or Path.cwd()) / LEDGER_NAME


def require_ledger(directory: Path | None = None) -> Path:
    path = ledger_path(directory)
    if not path.is_file():
        raise UserError("no ledger.jsonl in the current directory; run uh init")
    return path


def read_lines(path: Path) -> list[str]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UserError(f"ledger.jsonl is not valid UTF-8: {exc}") from exc
    if text == "":
        return []
    if text.endswith("\n"):
        text = text[:-1]
    return text.split("\n")


def chain_problems(lines: list[str]) -> list[str]:
    problems: list[str] = []
    expected_prev = ""
    for index, line in enumerate(lines, start=1):
        if line == "":
            problems.append(f"line {index}: empty line")
            expected_prev = line_hash(line)
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"line {index}: not valid JSON")
            expected_prev = line_hash(line)
            continue
        if not isinstance(event, dict):
            problems.append(f"line {index}: JSON value is not an object")
            expected_prev = line_hash(line)
            continue
        if event.get("prev") != expected_prev:
            problems.append(
                f"line {index}: hash chain break; prev does not match "
                "the sha256 of the previous line"
            )
        if event.get("seq") != index:
            problems.append(
                f"line {index}: seq is {event.get('seq')!r}, expected {index}"
            )
        expected_prev = line_hash(line)
    return problems


@dataclass(frozen=True)
class HeadAnchor:
    seq: int
    digest: str


def head_path(directory: Path) -> Path:
    return directory / HEAD_NAME


def read_head(directory: Path) -> tuple[HeadAnchor | None, str | None]:
    """Return ``(anchor, problem)``.

    ``problem`` is ``"missing"`` or ``"unreadable"`` when there is no usable
    anchor. A missing sidecar on an empty directory is not itself a flag;
    callers decide that from the ledger.
    """

    path = head_path(directory)
    if not path.exists():
        return None, "missing"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None, "unreadable"
    parts = text.strip().split()
    if len(parts) != 2 or not parts[0].isdigit() or _SHA256.fullmatch(parts[1]) is None:
        return None, "unreadable"
    seq = int(parts[0])
    if seq < 1:
        return None, "unreadable"
    return HeadAnchor(seq=seq, digest=parts[1]), None


def write_head(directory: Path, seq: int, digest: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    target = head_path(directory)
    temporary = directory / f".{HEAD_NAME}.{os.getpid()}.tmp"
    payload = f"{seq} {digest}\n"
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()


def head_flags(directory: Path, lines: list[str]) -> list[str]:
    anchor, problem = read_head(directory)
    if problem == "missing":
        if lines:
            return ["ledger.head is missing"]
        return []
    if problem == "unreadable" or anchor is None:
        return ["ledger.head is unreadable"]
    counted = "line" if len(lines) == 1 else "lines"
    if len(lines) < anchor.seq:
        return [
            f"ledger has {len(lines)} {counted} but ledger.head seq is {anchor.seq} (truncated)"
        ]
    if len(lines) > anchor.seq:
        return [
            f"ledger has {len(lines)} {counted} but ledger.head seq is {anchor.seq} (unanchored append)"
        ]
    digest = line_hash(lines[-1]) if lines else ""
    if digest != anchor.digest:
        return ["last line hash does not match ledger.head"]
    return []


@dataclass(frozen=True)
class PublishedHead:
    seq: int | None
    digest: str


def parse_published_head(raw: str) -> PublishedHead:
    text = raw.strip().lower()
    if _SHA256.fullmatch(text):
        return PublishedHead(seq=None, digest=text)
    if ":" in text:
        seq_text, digest = text.split(":", 1)
        if seq_text.isdigit() and int(seq_text) >= 1 and _SHA256.fullmatch(digest):
            return PublishedHead(seq=int(seq_text), digest=digest)
    raise UserError("--head must be seq:sha256 or a sha256 hex digest")


def published_head_status(
    lines: list[str], published: PublishedHead
) -> tuple[str | None, str | None, bool]:
    """Return ``(flag, note, bare)``.

    A ``seq:sha256`` value checks that line. A bare sha256 still checks only
    the latest line. ``bare`` is true for that older form.
    """

    if published.seq is None:
        actual = line_hash(lines[-1]) if lines else None
        if actual == published.digest:
            return None, "--head matches", True
        return "last line hash does not match --head", None, True
    if len(lines) < published.seq:
        return (
            f"rolled back or truncated before published head seq {published.seq}",
            None,
            False,
        )
    actual = line_hash(lines[published.seq - 1])
    if actual != published.digest:
        return f"published head hash does not match seq {published.seq}", None, False
    extra = len(lines) - published.seq
    if extra <= 0:
        note = f"--head matches at seq {published.seq}"
    else:
        unit = "line" if extra == 1 else "lines"
        note = f"--head matches at seq {published.seq} ({extra} {unit} appended since)"
    return None, note, False


def head_summary(directory: Path, lines: list[str]) -> str:
    if head_flags(directory, lines) or not lines:
        if not lines and not head_flags(directory, lines):
            return "Head: not set."
        return "Head: ledger.head does not match this ledger. Run `uh audit`."
    anchor, _problem = read_head(directory)
    if anchor is None:
        return "Head: ledger.head does not match this ledger. Run `uh audit`."
    return f"Head: `{anchor.seq}:{anchor.digest}`."


def append_position(path: Path) -> tuple[int, str]:
    """Return the next seq and the prev hash, after the chain and head checks."""

    if path.exists() and path.stat().st_size > 0:
        lines = read_lines(path)
        problems = chain_problems(lines)
        if problems:
            raise UserError(
                "ledger hash chain is broken; run uh audit before appending\n"
                + "\n".join(problems)
            )
        anchor_flags = head_flags(path.parent, lines)
        if anchor_flags:
            raise UserError(
                "ledger.head does not match the ledger; run uh audit before appending\n"
                + "\n".join(anchor_flags)
            )
        try:
            last = json.loads(lines[-1])
            seq = int(last["seq"]) + 1
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise UserError(
                "ledger.jsonl cannot be extended; the last line has no seq"
            ) from exc
        return seq, line_hash(lines[-1])
    return 1, ""


def append_events(
    path: Path,
    specs: list[dict],
    ts: datetime | None = None,
) -> list[dict]:
    """Append many events in one write.

    The chain and the head are checked once. Every event gets the same
    timestamp. The file is extended in a single write and fsync, and
    ``ledger.head`` is replaced once, for the last new line.
    """

    if not specs:
        raise UserError("nothing to append")
    moment = format_ts(ts or utcnow())
    seq, prev = append_position(path)
    built: list[dict] = []
    new_lines: list[str] = []
    for spec in specs:
        event = {
            "actor": spec["actor"],
            "data": spec["data"],
            "id": f"evt-{seq:04d}",
            "prev": prev,
            "seq": seq,
            "subject": spec["subject"],
            "ts": moment,
            "type": spec["type"],
            "v": 1,
        }
        line = canonical(event)
        if "\n" in line or "\r" in line:
            raise UserError("event does not fit on one line")
        new_lines.append(line)
        built.append(event)
        prev = line_hash(line)
        seq += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = "".join(line + "\n" for line in new_lines)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    write_head(path.parent, built[-1]["seq"], line_hash(new_lines[-1]))
    return built


def append_event(
    path: Path,
    *,
    type: str,
    actor: str,
    subject: str,
    data: dict,
    ts: datetime | None = None,
) -> dict:
    return append_events(
        path,
        [{"type": type, "actor": actor, "subject": subject, "data": data}],
        ts=ts,
    )[0]


@dataclass
class MethodStart:
    date: date
    ts: datetime
    event_id: str
    actor: str
    seq: int


@dataclass
class Grade:
    verdict: str
    evidence: str
    actor: str
    ts: datetime
    event_id: str
    import_batch: str | None = None
    evidence_missing: bool = False


@dataclass
class Verification:
    verifier: str
    self_verified: bool
    pointer: str
    expect: dict | None
    content_sha256: str
    drift: dict
    ts: datetime
    event_id: str


@dataclass
class Call:
    id: str
    text: str
    confidence: Decimal | None
    falsifier: str
    resolves: date | None
    counter: str
    premortem: str
    klass: str | None
    actor: str
    ts: datetime
    event_id: str
    problems: list[str]
    grade: Grade | None = None
    imported: bool = False
    source_date: date | None = None
    import_batch: str | None = None
    import_identity: str | None = None
    record_sha256: str | None = None
    registration_sha256: str | None = None
    legacy_problems: list[str] = field(default_factory=list)


@dataclass
class Claim:
    id: str
    text: str
    evidence: str
    expect: dict | None
    actor: str
    ts: datetime
    event_id: str
    problems: list[str]
    verification: Verification | None = None

    def label(self) -> str:
        if self.verification is None:
            return "CLAIMED"
        if self.verification.self_verified:
            return "LANDED (SELF-VERIFIED)"
        return "LANDED"


@dataclass
class State:
    path: Path
    lines: list[str]
    events: list[dict | None]
    calls: dict[str, Call] = field(default_factory=dict)
    claims: dict[str, Claim] = field(default_factory=dict)
    method_starts: list[MethodStart] = field(default_factory=list)
    structural: list[str] = field(default_factory=list)
    envelope: list[str] = field(default_factory=list)
    saw_init: bool = False
    imports: dict[str, dict] = field(default_factory=dict)


def _optional_str(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _honored_batch(state: State, data: dict) -> str | None:
    imported = data.get("imported")
    if not isinstance(imported, dict):
        return None
    batch = imported.get("batch")
    if isinstance(batch, str) and batch in state.imports:
        return batch
    return None


def _next_id(existing: dict[str, object], prefix: str) -> str:
    highest = 0
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
    for key in existing:
        match = pattern.fullmatch(key)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"{prefix}-{highest + 1}"


def _event_bits(event: dict) -> tuple[str, datetime] | None:
    event_id = event.get("id")
    if not isinstance(event_id, str) or event_id.strip() == "":
        event_id = "?"
    else:
        event_id = event_id.strip()
    try:
        moment = parse_ts(event.get("ts"))
    except (ValueError, TypeError):
        return None
    return event_id, moment


def _note_envelope(state: State, event: dict) -> str:
    event_id = event.get("id")
    if isinstance(event_id, str) and event_id.strip():
        return event_id.strip()
    return "?"


def _apply(state: State, event: dict) -> None:
    type_name = event.get("type")
    if isinstance(type_name, str) and type_name and type_name not in KNOWN_TYPES:
        return
    event_label = _note_envelope(state, event)
    if not isinstance(type_name, str) or type_name == "":
        state.envelope.append(f"{event_label} missing type")
        return
    if event.get("v") != 1:
        state.envelope.append(
            f"{event_label} has v={event.get('v')!r}; this tool reads v=1"
        )
    actor = event.get("actor")
    if not isinstance(actor, str) or actor.strip() == "":
        state.envelope.append(f"{event_label} missing actor")
        actor = ""
    else:
        actor = actor.strip()
    data = event.get("data")
    if not isinstance(data, dict):
        state.envelope.append(f"{event_label} data is not an object")
        return
    parsed = _event_bits(event)
    if parsed is None:
        state.envelope.append(f"{event_label} invalid ts")
        return
    event_id, moment = parsed
    if type_name == "ledger.init":
        if state.saw_init:
            state.structural.append(f"ledger.init repeated at {event_id}")
        state.saw_init = True
        return
    if type_name == "method.start_set":
        try:
            day = parse_day(data.get("date"))
        except UserError:
            state.envelope.append(f"{event_id} invalid method start date")
            return
        seq = event.get("seq")
        state.method_starts.append(
            MethodStart(
                date=day,
                ts=moment,
                event_id=event_id,
                actor=actor,
                seq=seq if isinstance(seq, int) else 0,
            )
        )
        return
    if type_name == "ledger.imported":
        state.imports[event_id] = data
        return
    if type_name == "call.registered":
        _apply_call(state, event, data, actor, moment, event_id)
        return
    if type_name == "claim.filed":
        _apply_claim(state, event, data, actor, moment, event_id)
        return
    if type_name == "call.graded":
        _apply_grade(state, event, data, actor, moment, event_id)
        return
    if type_name == "claim.verified":
        _apply_verification(state, event, data, actor, moment, event_id)


def _apply_call(
    state: State,
    event: dict,
    data: dict,
    actor: str,
    moment: datetime,
    event_id: str,
) -> None:
    subject = event.get("subject")
    if not isinstance(subject, str) or subject.strip() == "":
        state.envelope.append(f"{event_id} call.registered missing subject")
        return
    subject = subject.strip()
    if subject in state.calls:
        state.structural.append(
            f"{subject} registered again at {event_id}; the earlier registration stands"
        )
        return
    problems: list[str] = []
    text = data.get("text")
    if blank(text):
        problems.append("missing text")
        text_value = ""
    else:
        text_value = str(text).strip()
    confidence: Decimal | None = None
    if "confidence" not in data or blank(data.get("confidence")):
        problems.append("missing confidence")
    else:
        try:
            confidence = parse_confidence(data.get("confidence"))
        except UserError:
            problems.append("invalid confidence")
    falsifier = data.get("falsifier")
    if blank(falsifier):
        problems.append("missing falsifier")
        falsifier_value = ""
    else:
        falsifier_value = str(falsifier).strip()
    resolves: date | None = None
    if "resolves" not in data or blank(data.get("resolves")):
        problems.append("missing resolves")
    else:
        try:
            resolves = parse_day(data.get("resolves"))
        except UserError:
            problems.append("invalid resolves")
    counter = data.get("counter")
    if blank(counter):
        problems.append("missing counter")
        counter_value = ""
    else:
        counter_value = str(counter).strip()
    premortem = data.get("premortem")
    if blank(premortem):
        problems.append("missing premortem")
        premortem_value = ""
    else:
        premortem_value = str(premortem).strip()
    klass = data.get("class")
    klass_value = None if blank(klass) else str(klass).strip()
    batch = _honored_batch(state, data)
    imported_meta = data.get("imported") if isinstance(data.get("imported"), dict) else {}
    legacy_problems: list[str] = []
    if batch is not None:
        legacy_problems = problems
        problems = []
    source_date = None
    if batch is not None:
        raw_day = imported_meta.get("source_date")
        if isinstance(raw_day, str):
            try:
                source_date = parse_day(raw_day)
            except UserError:
                source_date = None
    state.calls[subject] = Call(
        id=subject,
        text=text_value,
        confidence=confidence,
        falsifier=falsifier_value,
        resolves=resolves,
        counter=counter_value,
        premortem=premortem_value,
        klass=klass_value,
        actor=actor,
        ts=moment,
        event_id=event_id,
        problems=problems,
        imported=batch is not None,
        source_date=source_date,
        import_batch=batch,
        import_identity=_optional_str(imported_meta.get("identity")) if batch else None,
        record_sha256=_optional_str(imported_meta.get("record_sha256")) if batch else None,
        registration_sha256=_optional_str(imported_meta.get("registration_sha256"))
        if batch
        else None,
        legacy_problems=legacy_problems,
    )


def _expectation(data: dict) -> tuple[dict | None, list[str]]:
    expect = data.get("expect")
    if not isinstance(expect, dict):
        return None, ["missing expect"]
    kind = expect.get("kind")
    pattern = expect.get("pattern")
    if kind not in ("substring", "regex") or not isinstance(pattern, str) or pattern == "":
        return None, ["invalid expect"]
    if kind == "regex":
        try:
            re.compile(pattern)
        except re.error:
            return None, ["invalid expect"]
    return {"kind": kind, "pattern": pattern}, []


def _apply_claim(
    state: State,
    event: dict,
    data: dict,
    actor: str,
    moment: datetime,
    event_id: str,
) -> None:
    from upper_hand.pointers import parse_pointer

    subject = event.get("subject")
    if not isinstance(subject, str) or subject.strip() == "":
        state.envelope.append(f"{event_id} claim.filed missing subject")
        return
    subject = subject.strip()
    if subject in state.claims:
        state.structural.append(
            f"{subject} filed again at {event_id}; the earlier claim stands"
        )
        return
    problems: list[str] = []
    text = data.get("text")
    if blank(text):
        problems.append("missing text")
        text_value = ""
    else:
        text_value = str(text).strip()
    evidence = data.get("evidence")
    if blank(evidence):
        problems.append("missing evidence")
        evidence_value = ""
    else:
        evidence_value = str(evidence).strip()
        try:
            parse_pointer(evidence_value)
        except ValueError:
            problems.append("invalid evidence pointer")
    expect, expect_problems = _expectation(data)
    problems.extend(expect_problems)
    state.claims[subject] = Claim(
        id=subject,
        text=text_value,
        evidence=evidence_value,
        expect=expect,
        actor=actor,
        ts=moment,
        event_id=event_id,
        problems=problems,
    )


def _apply_grade(
    state: State,
    event: dict,
    data: dict,
    actor: str,
    moment: datetime,
    event_id: str,
) -> None:
    subject = event.get("subject")
    subject_text = subject.strip() if isinstance(subject, str) else ""
    call = state.calls.get(subject_text)
    if call is None:
        shown = subject_text or "?"
        state.structural.append(f"{event_id} grades {shown}, which is not a registered call")
        return
    verdict = data.get("verdict")
    if verdict not in ("right", "wrong"):
        state.structural.append(f"{event_id} has a verdict that is not right or wrong")
        return
    if call.grade is not None:
        state.structural.append(
            f"{call.id} graded again at {event_id}; the earlier grade stands"
        )
        return
    evidence = data.get("evidence")
    if blank(evidence):
        state.envelope.append(f"{call.id} ({event_id}) incomplete grade; missing evidence")
        evidence_value = ""
    else:
        evidence_value = str(evidence).strip()
    batch = _honored_batch(state, data)
    imported_meta = data.get("imported") if isinstance(data.get("imported"), dict) else {}
    call.grade = Grade(
        verdict=verdict,
        evidence=evidence_value,
        actor=actor,
        ts=moment,
        event_id=event_id,
        import_batch=batch,
        evidence_missing=bool(imported_meta.get("evidence_missing")) if batch else False,
    )
    if batch is not None and call.imported:
        updated = _optional_str(imported_meta.get("record_sha256"))
        if updated:
            call.record_sha256 = updated
        updated_registration = _optional_str(imported_meta.get("registration_sha256"))
        if updated_registration:
            call.registration_sha256 = updated_registration


def _apply_verification(
    state: State,
    event: dict,
    data: dict,
    actor: str,
    moment: datetime,
    event_id: str,
) -> None:
    subject = event.get("subject")
    subject_text = subject.strip() if isinstance(subject, str) else ""
    claim = state.claims.get(subject_text)
    if claim is None:
        shown = subject_text or "?"
        state.structural.append(f"{event_id} verifies {shown}, which is not a filed claim")
        return
    if claim.verification is not None:
        state.structural.append(
            f"{claim.id} verified again at {event_id}; the earlier verification stands"
        )
        return
    verifier = data.get("verifier")
    if blank(verifier):
        verifier_value = actor
    else:
        verifier_value = str(verifier).strip()
    self_verified = bool(data.get("self_verified"))
    if self_verified and verifier_value != claim.actor:
        state.structural.append(
            f"{claim.id} verification {event_id} is marked self-verified "
            "but verifier and claimant differ"
        )
    if not self_verified and verifier_value == claim.actor and verifier_value != "":
        state.structural.append(
            f"{claim.id} verification {event_id} has verifier equal to the claimant "
            "and is not marked self-verified"
        )
    expect = data.get("expect")
    expect_value = expect if isinstance(expect, dict) else claim.expect
    sha = data.get("content_sha256")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        state.envelope.append(f"{claim.id} ({event_id}) incomplete verification; missing content sha256")
        sha_value = sha if isinstance(sha, str) else ""
    else:
        sha_value = sha
    drift = data.get("drift")
    if not isinstance(drift, dict):
        drift = {"drifted": False, "filed_at": None, "found_at": None}
    pointer = data.get("pointer")
    pointer_value = claim.evidence if blank(pointer) else str(pointer).strip()
    claim.verification = Verification(
        verifier=verifier_value,
        self_verified=self_verified,
        pointer=pointer_value,
        expect=expect_value if isinstance(expect_value, dict) else None,
        content_sha256=sha_value,
        drift=drift,
        ts=moment,
        event_id=event_id,
    )


def load_state(path: Path) -> State:
    if not path.is_file():
        raise UserError("no ledger.jsonl in the current directory; run uh init")
    lines = read_lines(path)
    state = State(path=path, lines=lines, events=[])
    for line in lines:
        if line == "":
            state.events.append(None)
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            state.events.append(None)
            continue
        if not isinstance(event, dict):
            state.events.append(None)
            continue
        state.events.append(event)
        _apply(state, event)
    return state


def init_ledger(
    directory: Path,
    *,
    actor: str = "local",
    method_start: str | None = None,
) -> list[dict]:
    path = directory / LEDGER_NAME
    if path.exists():
        raise UserError("a ledger already exists at ledger.jsonl")
    day: date | None = None
    if method_start is not None and str(method_start).strip() != "":
        day = parse_day(method_start)
    who = clean_actor(actor)
    created = [
        append_event(
            path,
            type="ledger.init",
            actor=who,
            subject="ledger",
            data={"tool": "upper-hand", "tool_version": tool_version()},
        )
    ]
    if day is not None:
        created.append(
            append_event(
                path,
                type="method.start_set",
                actor=who,
                subject="method",
                data={"date": day.isoformat()},
            )
        )
    return created


def set_method_start(directory: Path, day_text: str, *, actor: str = "local") -> dict:
    path = require_ledger(directory)
    if blank(day_text):
        raise UserError("incomplete method start; missing date", missing=["date"])
    day = parse_day(day_text)
    return append_event(
        path,
        type="method.start_set",
        actor=clean_actor(actor),
        subject="method",
        data={"date": day.isoformat()},
    )


def register_call(
    directory: Path,
    *,
    text: object,
    confidence: object,
    falsifier: object,
    resolves: object,
    counter: object,
    premortem: object,
    actor: object = None,
    klass: object = None,
) -> dict:
    path = require_ledger(directory)
    missing: list[str] = []
    if blank(text):
        missing.append("text")
    if blank(confidence):
        missing.append("confidence")
    if blank(falsifier):
        missing.append("falsifier")
    if blank(resolves):
        missing.append("resolves")
    if blank(counter):
        missing.append("counter")
    if blank(premortem):
        missing.append("premortem")
    parts: list[str] = []
    if missing:
        parts.append("incomplete registration; missing " + ", ".join(missing))
    if not blank(confidence):
        try:
            parse_confidence(confidence)
        except UserError as exc:
            parts.append(str(exc))
    day: date | None = None
    if not blank(resolves):
        try:
            day = parse_day(resolves)
        except UserError as exc:
            parts.append(str(exc).replace("invalid date", "invalid resolves date", 1))
    if parts:
        raise UserError("; ".join(parts), missing=missing)
    if day is None:
        raise UserError("invalid resolves date")
    data: dict = {
        "text": str(text).strip(),
        "confidence": confidence_token(confidence),
        "falsifier": str(falsifier).strip(),
        "resolves": day.isoformat(),
        "counter": str(counter).strip(),
        "premortem": str(premortem).strip(),
    }
    if not blank(klass):
        data["class"] = str(klass).strip()
    state = load_state(path)
    call_id = _next_id(state.calls, "call")
    return append_event(
        path,
        type="call.registered",
        actor=clean_actor(actor),
        subject=call_id,
        data=data,
    )


def file_claim(
    directory: Path,
    *,
    text: object,
    evidence: object,
    expect: object = None,
    expect_regex: object = None,
    actor: object = None,
) -> dict:
    from upper_hand.pointers import parse_pointer

    path = require_ledger(directory)
    missing: list[str] = []
    if blank(text):
        missing.append("text")
    if blank(evidence):
        missing.append("evidence")
    has_expect = not blank(expect)
    has_regex = not blank(expect_regex)
    if has_expect and has_regex:
        raise UserError("pass only one of --expect and --expect-regex")
    if not has_expect and not has_regex:
        missing.append("expect")
    if missing:
        raise UserError(
            "incomplete claim; missing " + ", ".join(missing), missing=missing
        )
    try:
        pointer = parse_pointer(str(evidence))
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    if has_regex:
        pattern = str(expect_regex).strip()
        try:
            re.compile(pattern)
        except re.error as exc:
            raise UserError(f"invalid regular expression: {exc}") from exc
        expectation = {"kind": "regex", "pattern": pattern}
    else:
        expectation = {"kind": "substring", "pattern": str(expect).strip()}
    state = load_state(path)
    claim_id = _next_id(state.claims, "claim")
    return append_event(
        path,
        type="claim.filed",
        actor=clean_actor(actor),
        subject=claim_id,
        data={
            "text": str(text).strip(),
            "evidence": pointer.raw,
            "expect": expectation,
        },
    )


def grade_call(
    directory: Path,
    call_id: object,
    verdict: object,
    evidence: object,
    *,
    actor: object = None,
) -> dict:
    path = require_ledger(directory)
    missing: list[str] = []
    if blank(call_id):
        missing.append("call id")
    if blank(verdict):
        missing.append("verdict")
    if blank(evidence):
        missing.append("evidence")
    if missing:
        raise UserError(
            "incomplete grade; missing " + ", ".join(missing), missing=missing
        )
    verdict_text = str(verdict).strip()
    if verdict_text not in ("right", "wrong"):
        raise UserError("verdict must be right or wrong")
    state = load_state(path)
    identity = str(call_id).strip()
    call = state.calls.get(identity)
    if call is None:
        raise UserError(f"no call with id {identity}")
    if call.grade is not None:
        raise UserError(f"call {call.id} is already graded")
    return append_event(
        path,
        type="call.graded",
        actor=clean_actor(actor),
        subject=call.id,
        data={"verdict": verdict_text, "evidence": str(evidence).strip()},
    )


def record_verification(
    directory: Path,
    claim_id: str,
    *,
    verifier: str,
    self_verified: bool,
    pointer: str,
    expect: dict,
    content_sha256: str,
    drift: dict,
) -> dict:
    path = require_ledger(directory)
    return append_event(
        path,
        type="claim.verified",
        actor=verifier,
        subject=claim_id,
        data={
            "verifier": verifier,
            "self_verified": bool(self_verified),
            "pointer": pointer,
            "expect": {"kind": expect["kind"], "pattern": expect["pattern"]},
            "content_sha256": content_sha256,
            "drift": json.loads(json.dumps(drift)),
        },
    )
