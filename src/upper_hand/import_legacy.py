"""Import a calls-scorecard-v1 JSON file into the append-only ledger.

Source records are synthetic in this repository. Call text from a real
ledger does not belong here. Timestamps on the new events are the import
time, not the source dates.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from upper_hand.ledger import (
    DriftError,
    UserError,
    append_events,
    append_position,
    blank,
    canonical,
    line_hash,
    load_state,
    parse_day,
    require_ledger,
    utcnow,
)

FORMAT = "calls-scorecard-v1"
MAPPING_VERSION = 1
MISSING_EVIDENCE = "(no outcome text in source)"
MISSING_CLASS = "<missing>"
SCORES = {"RIGHT", "WRONG", "TOO EARLY", "GRADED"}
GRADE_SCORES = {"RIGHT": "right", "WRONG": "wrong"}
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class Prepared:
    list_name: str
    index: int
    source_date: str
    text: str
    identity: str
    record_sha256: str
    registration_sha256: str
    confidence: str | None
    falsifier: str
    resolves: str | None
    counter: str
    premortem: str
    klass: str | None
    legacy: dict
    legacy_score: str | None
    grade: str | None
    evidence: str | None
    evidence_missing: bool
    reconstructed: bool


@dataclass
class Plan:
    fresh: list[Prepared] = field(default_factory=list)
    grades: list[tuple[Prepared, str]] = field(default_factory=list)
    skipped: int = 0
    drifts: list[str] = field(default_factory=list)
    absent: int = 0


def inside_git_work_tree(path: Path) -> bool:
    """True when `path` is inside a git work tree.

    A `.git` directory or a `.git` gitfile counts. This does not run `git`,
    so a missing `git` executable does not let the guard fail open.
    """

    current = path.resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        marker = candidate / ".git"
        if marker.is_dir() or marker.is_file():
            return True
    return False


def json_ready(value: object) -> object:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {str(key): json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_ready(item) for item in value]
    if isinstance(value, bool) or value is None or isinstance(value, (str, int)):
        return value
    if isinstance(value, float):
        return format(Decimal(str(value)), "f")
    return str(value)


def _sha_record(record: dict) -> str:
    return line_hash(canonical(json_ready(record)))


def _registration_sha(record: dict) -> str:
    stripped = {key: value for key, value in record.items() if key not in {"score", "outcome"}}
    return _sha_record(stripped)


def _where(list_name: str, index: int) -> str:
    return f"{list_name}[{index}]"


def _string_cannot_be_stored(value: object) -> bool:
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return True
        return False
    if isinstance(value, dict):
        return any(
            _string_cannot_be_stored(key) or _string_cannot_be_stored(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_string_cannot_be_stored(item) for item in value)
    return False


def _probability(value: object) -> tuple[str | None, str | None]:
    if value is None:
        return None, None
    if isinstance(value, bool) or isinstance(value, int) or not isinstance(value, Decimal):
        return None, "bad probability"
    if not value.is_finite() or value <= 0 or value >= 1:
        return None, "bad probability"
    return format(value, "f"), None


def _prepare_record(
    record: object,
    list_name: str,
    index: int,
    ledger_created: date,
    *,
    accept_missing_evidence: bool,
) -> tuple[Prepared | None, str | None]:
    where = _where(list_name, index)
    if not isinstance(record, dict):
        return None, f"{where}: record must be an object"
    if _string_cannot_be_stored(record):
        return None, f"{where}: string cannot be stored"
    day_raw = record.get("date")
    if not isinstance(day_raw, str) or _DATE.fullmatch(day_raw.strip()) is None:
        return None, f"{where}: date is not ISO"
    try:
        source_day = parse_day(day_raw.strip())
    except UserError:
        return None, f"{where}: date is not ISO"
    source_date = source_day.isoformat()
    call = record.get("call")
    if not isinstance(call, str) or call.strip() == "":
        return None, f"{where}: missing call"
    text = call.strip()
    if "score" in record and record.get("score") is not None:
        score = record.get("score")
        if not isinstance(score, str) or score not in SCORES:
            return None, f"{where}: unknown score"
        legacy_score: str | None = score
    else:
        legacy_score = None
    confidence, probability_error = _probability(record.get("probability"))
    if probability_error:
        return None, f"{where}: {probability_error}"
    resolves = None
    if "resolution_date" in record and record.get("resolution_date") not in (None, ""):
        raw_resolves = record.get("resolution_date")
        if isinstance(raw_resolves, str) and _DATE.fullmatch(raw_resolves.strip()) is not None:
            try:
                resolves = parse_day(raw_resolves.strip()).isoformat()
            except UserError:
                resolves = None
    falsifier = record.get("falsifier")
    falsifier_text = falsifier.strip() if isinstance(falsifier, str) else ""
    premortem = record.get("pre_mortem")
    premortem_text = premortem.strip() if isinstance(premortem, str) else ""
    strongest = record.get("strongest_counter_read")
    counter_read = record.get("counter_read")
    if isinstance(strongest, str) and strongest.strip():
        counter = strongest.strip()
        used_counter = "strongest_counter_read"
    elif isinstance(counter_read, str) and counter_read.strip():
        counter = counter_read.strip()
        used_counter = "counter_read"
    else:
        counter = ""
        used_counter = ""
    call_class = record.get("call_class")
    klass = call_class.strip() if isinstance(call_class, str) and call_class.strip() else None
    if klass == MISSING_CLASS:
        return None, f"{where}: call_class is reserved"
    grade = GRADE_SCORES.get(legacy_score) if legacy_score else None
    outcome = record.get("outcome")
    outcome_text = outcome.strip() if isinstance(outcome, str) else ""
    evidence_missing = False
    evidence = None
    if grade is not None:
        if outcome_text:
            evidence = outcome_text
        elif accept_missing_evidence:
            evidence = MISSING_EVIDENCE
            evidence_missing = True
        else:
            return None, f"{where}: RIGHT/WRONG without outcome"
    mapped = {"call", "date", "call_class", "score"}
    if confidence is not None:
        mapped.add("probability")
    if falsifier_text:
        mapped.add("falsifier")
    if resolves is not None:
        mapped.add("resolution_date")
    if used_counter:
        mapped.add(used_counter)
    if premortem_text:
        mapped.add("pre_mortem")
    if evidence is not None and not evidence_missing:
        mapped.add("outcome")
    legacy = json_ready({key: value for key, value in record.items() if key not in mapped})
    if not isinstance(legacy, dict):
        legacy = {}
    try:
        identity = hashlib.sha256(f"{source_date}\n{text}".encode("utf-8")).hexdigest()
    except UnicodeEncodeError:
        return None, f"{where}: call text cannot be stored"
    try:
        record_hash = _sha_record(record)
        registration_hash = _registration_sha(record)
    except (ValueError, OverflowError, RecursionError, UnicodeEncodeError):
        return None, f"{where}: value cannot be stored"
    return (
        Prepared(
            list_name=list_name,
            index=index,
            source_date=source_date,
            text=text,
            identity=identity,
            record_sha256=record_hash,
            registration_sha256=registration_hash,
            confidence=confidence,
            falsifier=falsifier_text,
            resolves=resolves,
            counter=counter,
            premortem=premortem_text,
            klass=klass,
            legacy=legacy,
            legacy_score=legacy_score,
            grade=grade,
            evidence=evidence,
            evidence_missing=evidence_missing,
            reconstructed=source_day < ledger_created,
        ),
        None,
    )


def load_source(path: Path) -> tuple[bytes, str, date, list[tuple[str, int, dict]]]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise UserError(f"source: cannot read file ({exc})") from exc
    digest = hashlib.sha256(raw).hexdigest()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UserError("source: not valid UTF-8") from exc
    try:
        obj = json.loads(text, parse_float=Decimal)
    except json.JSONDecodeError as exc:
        raise UserError("source: not valid JSON") from exc
    except RecursionError as exc:
        raise UserError("source: JSON is too deeply nested") from exc
    except ValueError as exc:
        raise UserError("source: value cannot be stored") from exc
    if not isinstance(obj, dict) or "ledger_created" not in obj or "entries" not in obj:
        raise UserError("source: not a calls-scorecard-v1 object")
    try:
        created = parse_day(obj.get("ledger_created"))
    except UserError as exc:
        raise UserError("source: ledger_created is not ISO") from exc
    entries = obj.get("entries")
    calls = obj.get("calls", [])
    if not isinstance(entries, list):
        raise UserError("source: entries must be a list")
    if not isinstance(calls, list):
        raise UserError("source: calls must be a list")
    rows: list[tuple[str, int, dict]] = []
    for index, record in enumerate(entries):
        rows.append(("entries", index, record))
    for index, record in enumerate(calls):
        rows.append(("calls", index, record))
    return raw, digest, created, rows


def prepare_rows(
    rows: list[tuple[str, int, dict]],
    ledger_created: date,
    *,
    accept_missing_evidence: bool,
) -> list[Prepared]:
    prepared: list[Prepared] = []
    errors: list[str] = []
    seen: dict[str, str] = {}
    for list_name, index, record in rows:
        item, error = _prepare_record(
            record,
            list_name,
            index,
            ledger_created,
            accept_missing_evidence=accept_missing_evidence,
        )
        if error:
            errors.append(error)
            continue
        assert item is not None
        prior = seen.get(item.identity)
        if prior is not None:
            errors.append(f"{_where(list_name, index)}: duplicate identity")
            continue
        seen[item.identity] = _where(list_name, index)
        prepared.append(item)
    if errors:
        raise UserError("\n".join(errors))
    return prepared


def _same_registration(call, item: Prepared) -> bool:
    stored_confidence = None if call.confidence is None else format(call.confidence, "f")
    stored_resolves = None if call.resolves is None else call.resolves.isoformat()
    return (
        call.text == item.text
        and stored_confidence == item.confidence
        and call.falsifier == item.falsifier
        and stored_resolves == item.resolves
        and call.counter == item.counter
        and call.premortem == item.premortem
        and call.klass == item.klass
        and call.registration_sha256 == item.registration_sha256
    )


def build_plan(state, prepared: list[Prepared]) -> Plan:
    by_identity = {
        call.import_identity: call
        for call in state.calls.values()
        if call.imported and call.import_identity
    }
    source_ids = {item.identity for item in prepared}
    plan = Plan(absent=len(set(by_identity) - source_ids))
    for item in prepared:
        existing = by_identity.get(item.identity)
        if existing is None:
            plan.fresh.append(item)
            continue
        if existing.record_sha256 == item.record_sha256:
            plan.skipped += 1
            continue
        grade_is_new = (
            existing.grade is None
            and item.grade in {"right", "wrong"}
            and _same_registration(existing, item)
        )
        if grade_is_new:
            plan.grades.append((item, existing.id))
            continue
        plan.drifts.append(f"{_where(item.list_name, item.index)}: record changed")
    return plan


def _imported_marker(batch: str, item: Prepared, *, evidence_missing: bool | None = None) -> dict:
    marker = {
        "batch": batch,
        "source_list": item.list_name,
        "source_index": item.index,
        "source_date": item.source_date,
        "identity": item.identity,
        "record_sha256": item.record_sha256,
        "registration_sha256": item.registration_sha256,
        "legacy_score": item.legacy_score,
        "reconstructed": item.reconstructed,
    }
    if evidence_missing is not None:
        marker["evidence_missing"] = evidence_missing
    return marker


def _registration_data(batch: str, item: Prepared) -> dict:
    data: dict = {
        "text": item.text,
        "imported": _imported_marker(batch, item),
        "legacy": item.legacy,
    }
    if item.confidence is not None:
        data["confidence"] = item.confidence
    if item.falsifier:
        data["falsifier"] = item.falsifier
    if item.resolves is not None:
        data["resolves"] = item.resolves
    if item.counter:
        data["counter"] = item.counter
    if item.premortem:
        data["premortem"] = item.premortem
    if item.klass:
        data["class"] = item.klass
    return data


def _next_subject(existing: dict, prefix: str) -> str:
    import re

    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
    highest = 0
    for key in existing:
        match = pattern.fullmatch(str(key))
        if match:
            highest = max(highest, int(match.group(1)))
    return f"{prefix}-{highest + 1}"


def _import_subjects(state) -> dict[str, str]:
    found: dict[str, str] = {}
    for event in state.events:
        if isinstance(event, dict) and event.get("type") == "ledger.imported":
            subject = event.get("subject")
            if isinstance(subject, str):
                found[subject] = event.get("id", "")
    return found


def run_import(
    directory: Path,
    source: Path,
    *,
    actor: str,
    dry_run: bool,
    accept_missing_evidence: bool,
    allow_in_repo: bool,
    ignore_drift: bool,
) -> str:
    if not allow_in_repo and inside_git_work_tree(directory):
        raise UserError("this directory is a git work tree; pass --allow-in-repo to import here")
    if blank(actor):
        raise UserError("missing actor", missing=["actor"])
    raw, digest, created, rows = load_source(source)
    path = require_ledger(directory)
    append_position(path)
    state = load_state(path)
    for event in state.events:
        if not isinstance(event, dict) or event.get("type") != "ledger.imported":
            continue
        data = event.get("data")
        if isinstance(data, dict) and data.get("source_sha256") == digest:
            subject = event.get("subject", event.get("id"))
            return f"already imported {digest} as {subject}; nothing appended"
    prepared = prepare_rows(
        rows, created, accept_missing_evidence=accept_missing_evidence
    )
    plan = build_plan(state, prepared)
    if plan.drifts and not ignore_drift:
        raise DriftError("\n".join(plan.drifts))
    lists = {"entries": 0, "calls": 0}
    for list_name, _index, _record in rows:
        lists[list_name] = lists.get(list_name, 0) + 1
    graded_right = sum(1 for item in plan.fresh if item.grade == "right")
    graded_right += sum(1 for item, _call_id in plan.grades if item.grade == "right")
    graded_wrong = sum(1 for item in plan.fresh if item.grade == "wrong")
    graded_wrong += sum(1 for item, _call_id in plan.grades if item.grade == "wrong")
    ungraded = sum(1 for item in plan.fresh if item.grade is None)
    moment = utcnow()
    if not plan.fresh and not plan.grades:
        lines = [
            "nothing new to import",
            f"skipped already imported {plan.skipped}",
            f"ledger identities absent from source: {plan.absent}",
        ]
        if plan.drifts and ignore_drift:
            lines.append(f"ignored drift {len(plan.drifts)}")
        return "\n".join(lines)
    start_seq, _prev = append_position(path)
    batch_id = f"evt-{start_seq:04d}"
    import_subject = _next_subject(_import_subjects(state), "import")
    specs: list[dict] = [
        {
            "type": "ledger.imported",
            "actor": actor.strip(),
            "subject": import_subject,
            "data": {
                "format": FORMAT,
                "mapping_version": MAPPING_VERSION,
                "source_name": source.name,
                "source_sha256": digest,
                "source_bytes": len(raw),
                "entry_count": len(rows),
                "lists": {"entries": lists.get("entries", 0), "calls": lists.get("calls", 0)},
                "counts": {
                    "registered": len(plan.fresh),
                    "graded_right": graded_right,
                    "graded_wrong": graded_wrong,
                    "ungraded": ungraded,
                },
                "skipped_already_imported": plan.skipped,
                "parent_import": _latest_import_id(state),
                "accepted_missing_evidence": sum(
                    1 for item in plan.fresh if item.evidence_missing
                )
                + sum(1 for item, _call_id in plan.grades if item.evidence_missing),
            },
        }
    ]
    next_call = _next_subject(state.calls, "call")

    def take_call_id() -> str:
        nonlocal next_call
        current = next_call
        number = int(current.split("-")[1]) + 1
        next_call = f"call-{number}"
        return current

    for item in plan.fresh:
        call_id = take_call_id()
        specs.append(
            {
                "type": "call.registered",
                "actor": actor.strip(),
                "subject": call_id,
                "data": _registration_data(batch_id, item),
            }
        )
        if item.grade is not None and item.evidence is not None:
            specs.append(
                {
                    "type": "call.graded",
                    "actor": actor.strip(),
                    "subject": call_id,
                    "data": {
                        "verdict": item.grade,
                        "evidence": item.evidence,
                        "imported": _imported_marker(
                            batch_id, item, evidence_missing=item.evidence_missing
                        ),
                    },
                }
            )
    for item, call_id in plan.grades:
        specs.append(
            {
                "type": "call.graded",
                "actor": actor.strip(),
                "subject": call_id,
                "data": {
                    "verdict": item.grade,
                    "evidence": item.evidence,
                    "imported": _imported_marker(
                        batch_id, item, evidence_missing=item.evidence_missing
                    ),
                },
            }
        )
    if dry_run:
        return _preview(path, specs, plan, import_subject, graded_right, graded_wrong, moment)
    written = append_events(path, specs, ts=moment)
    last = written[-1]
    head = f"{last['seq']}:{line_hash(canonical(last))}"
    lines = [
        f"imported {import_subject} ({batch_id})",
        f"registered {len(plan.fresh)}",
        f"graded right {graded_right}",
        f"graded wrong {graded_wrong}",
        f"skipped already imported {plan.skipped}",
        f"ledger identities absent from source: {plan.absent}",
        f"head {head}",
        "publish this head",
    ]
    if plan.drifts and ignore_drift:
        lines.append(f"ignored drift {len(plan.drifts)}")
    return "\n".join(lines)


def _latest_import_id(state) -> str | None:
    latest = None
    latest_seq = -1
    for event in state.events:
        if not isinstance(event, dict) or event.get("type") != "ledger.imported":
            continue
        seq = event.get("seq")
        if isinstance(seq, int) and seq >= latest_seq:
            latest_seq = seq
            latest = event.get("id")
    return latest if isinstance(latest, str) else None


def _preview(
    path: Path,
    specs: list[dict],
    plan: Plan,
    subject: str,
    right: int,
    wrong: int,
    moment: datetime,
) -> str:
    from upper_hand.ledger import format_ts

    seq, prev = append_position(path)
    stamp = format_ts(moment)
    last_line = ""
    for spec in specs:
        event = {
            "actor": spec["actor"],
            "data": spec["data"],
            "id": f"evt-{seq:04d}",
            "prev": prev,
            "seq": seq,
            "subject": spec["subject"],
            "ts": stamp,
            "type": spec["type"],
            "v": 1,
        }
        last_line = canonical(event)
        prev = line_hash(last_line)
        seq += 1
    head_seq = seq - 1
    lines = [
        f"dry-run: would import {subject}",
        f"registered {len(plan.fresh)}",
        f"graded right {right}",
        f"graded wrong {wrong}",
        f"skipped already imported {plan.skipped}",
        f"ledger identities absent from source: {plan.absent}",
        f"dry-run: head would be {head_seq}:{line_hash(last_line)}",
        "dry-run: nothing written",
    ]
    return "\n".join(lines)


def require_source(path: Path) -> Path:
    if not path.is_file():
        raise UserError(f"source file not found: {path}")
    return path
