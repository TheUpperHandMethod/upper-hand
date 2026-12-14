"""Command line for the upper-hand ledger."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from upper_hand import DESCRIPTION, __version__
from upper_hand.audit import DEFAULT_STALE_DAYS, audit_directory
from upper_hand.ledger import (
    DriftError,
    UserError,
    file_claim,
    grade_call,
    head_flags,
    init_ledger,
    line_hash,
    load_state,
    parse_published_head,
    read_head,
    read_lines,
    register_call,
    require_ledger,
    set_method_start,
)
from upper_hand.render import write_calls
from upper_hand.score import render_scorecard
from upper_hand.verify import perform_verify


def _refresh(directory: Path) -> None:
    path = require_ledger(directory)
    write_calls(load_state(path))


def _read_stdin_object() -> dict:
    raw = sys.stdin.read()
    if raw.strip() == "":
        raise UserError("stdin JSON must be an object")
    try:
        obj = json.loads(raw, parse_float=Decimal)
    except json.JSONDecodeError as exc:
        raise UserError(f"stdin is not JSON: {exc.msg}") from exc
    if not isinstance(obj, dict):
        raise UserError("stdin JSON must be an object")
    return obj


def _emit(args: argparse.Namespace, human: str, payload: dict, *, ok: bool, code: int) -> int:
    if getattr(args, "json", False):
        body = {"ok": ok, "message": human, **payload}
        stream = sys.stdout if ok else sys.stderr
        print(json.dumps(body), file=stream)
    else:
        stream = sys.stdout if ok else sys.stderr
        print(human, file=stream)
    return code


def _value(args: argparse.Namespace, data: dict, attr: str, key: str):
    flagged = getattr(args, attr, None)
    if flagged is not None:
        return flagged
    return data.get(key)


def cmd_init(args: argparse.Namespace) -> int:
    directory = Path.cwd()
    events = init_ledger(
        directory, actor=args.actor, method_start=args.method_start
    )
    _refresh(directory)
    lines = ["initialized ledger.jsonl"]
    if len(events) > 1:
        lines.append(
            f"method start set to {events[1]['data']['date']} ({events[1]['id']})"
        )
    print("\n".join(lines))
    return 0


def cmd_method_start(args: argparse.Namespace) -> int:
    directory = Path.cwd()
    event = set_method_start(directory, args.date, actor=args.actor)
    _refresh(directory)
    print(f"method start set to {event['data']['date']} ({event['id']})")
    return 0


def cmd_call(args: argparse.Namespace) -> int:
    data = _read_stdin_object() if args.json else {}
    directory = Path.cwd()
    event = register_call(
        directory,
        text=_value(args, data, "text", "text"),
        confidence=_value(args, data, "confidence", "confidence"),
        falsifier=_value(args, data, "falsifier", "falsifier"),
        resolves=_value(args, data, "resolves", "resolves"),
        counter=_value(args, data, "counter", "counter"),
        premortem=_value(args, data, "premortem", "premortem"),
        actor=_value(args, data, "actor", "actor"),
        klass=_value(args, data, "klass", "class"),
    )
    _refresh(directory)
    human = f"registered {event['subject']}"
    return _emit(
        args,
        human,
        {"id": event["subject"], "type": event["type"], "seq": event["seq"]},
        ok=True,
        code=0,
    )


def cmd_claim(args: argparse.Namespace) -> int:
    data = _read_stdin_object() if args.json else {}
    directory = Path.cwd()
    event = file_claim(
        directory,
        text=_value(args, data, "text", "text"),
        evidence=_value(args, data, "evidence", "evidence"),
        expect=_value(args, data, "expect", "expect"),
        expect_regex=_value(args, data, "expect_regex", "expect_regex"),
        actor=_value(args, data, "actor", "actor"),
    )
    _refresh(directory)
    human = f"filed {event['subject']} (CLAIMED)"
    return _emit(
        args,
        human,
        {
            "id": event["subject"],
            "type": event["type"],
            "state": "CLAIMED",
            "seq": event["seq"],
        },
        ok=True,
        code=0,
    )


def cmd_verify(args: argparse.Namespace) -> int:
    data = _read_stdin_object() if args.json else {}
    claim_id = args.claim_id if args.claim_id else data.get("id")
    by = args.by if args.by is not None else data.get("by")
    self_verify = bool(args.self_verify or data.get("self_verify"))
    directory = Path.cwd()
    outcome = perform_verify(directory, claim_id, by, self_verify)
    if not outcome.ok:
        state_name = "CLAIMED"
        return _emit(
            args,
            outcome.message,
            {"id": outcome.claim_id, "state": state_name, "error": outcome.message},
            ok=False,
            code=1,
        )
    _refresh(directory)
    label = "LANDED (SELF-VERIFIED)" if outcome.self_verified else "LANDED"
    return _emit(
        args,
        outcome.message,
        {
            "id": outcome.claim_id,
            "type": "claim.verified",
            "state": label,
            "self_verified": outcome.self_verified,
        },
        ok=True,
        code=0,
    )


def cmd_grade(args: argparse.Namespace) -> int:
    data = _read_stdin_object() if args.json else {}
    directory = Path.cwd()
    event = grade_call(
        directory,
        args.call_id if args.call_id else data.get("id"),
        _value(args, data, "verdict", "verdict"),
        _value(args, data, "evidence", "evidence"),
        actor=_value(args, data, "actor", "actor"),
    )
    _refresh(directory)
    state = load_state(require_ledger(directory))
    card = render_scorecard(state)
    human = f"graded {event['subject']} {event['data']['verdict']}\n\n{card}"
    return _emit(
        args,
        human,
        {
            "id": event["subject"],
            "type": event["type"],
            "verdict": event["data"]["verdict"],
            "scorecard": card,
        },
        ok=True,
        code=0,
    )


def cmd_scorecard(args: argparse.Namespace) -> int:
    state = load_state(require_ledger(Path.cwd()))
    card = render_scorecard(state)
    if args.json:
        print(json.dumps({"ok": True, "scorecard": card}))
        return 0
    sys.stdout.write(card)
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    published = [parse_published_head(item) for item in (args.heads or [])]
    text, code = audit_directory(
        Path.cwd(),
        stale_days=args.stale_days,
        published_heads=published,
        strict=args.strict,
    )
    sys.stdout.write(text)
    return code


def cmd_head(args: argparse.Namespace) -> int:
    path = require_ledger(Path.cwd())
    lines = read_lines(path)
    flags = head_flags(path.parent, lines)
    if flags:
        raise UserError("ledger.head does not match the ledger; run uh audit")
    anchor, _problem = read_head(path.parent)
    if anchor is None or not lines:
        raise UserError("ledger.head is missing")
    if anchor.digest != line_hash(lines[-1]):
        raise UserError("ledger.head does not match the ledger; run uh audit")
    print(f"{anchor.seq}:{anchor.digest}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    path = require_ledger(Path.cwd())
    destination = write_calls(load_state(path))
    print(f"wrote {destination.name}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    from upper_hand.import_legacy import run_import

    text = run_import(
        Path.cwd(),
        Path(args.source),
        actor=args.actor,
        dry_run=args.dry_run,
        accept_missing_evidence=args.accept_missing_evidence,
        allow_in_repo=args.allow_in_repo,
        ignore_drift=args.ignore_drift,
    )
    print(text)
    if not args.dry_run and text.startswith("imported "):
        _refresh(Path.cwd())
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    from upper_hand.demo import run_demo

    return run_demo()


def _add_json(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json",
        action="store_true",
        help=(
            "read a JSON object from stdin; flags override keys in that object; "
            "print one JSON object"
        ),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="uh", description=DESCRIPTION)
    parser.add_argument("--version", action="version", version=f"upper-hand {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    init_p = sub.add_parser("init", help="create a ledger in the current directory")
    init_p.add_argument("--method-start", metavar="YYYY-MM-DD")
    init_p.add_argument("--actor", default="local")
    init_p.set_defaults(func=cmd_init)

    start_p = sub.add_parser(
        "method-start",
        help="append a method-start date; the latest one is the forward-rate cutoff",
    )
    start_p.add_argument("date", help="YYYY-MM-DD")
    start_p.add_argument("--actor", default="local")
    start_p.set_defaults(func=cmd_method_start)

    call_p = sub.add_parser(
        "call",
        help="register a forecast; refuses the entry if a required field is missing",
    )
    call_p.add_argument("text", nargs="?")
    call_p.add_argument("--confidence", help="probability in the open interval (0, 1)")
    call_p.add_argument("--falsifier")
    call_p.add_argument("--resolves", metavar="YYYY-MM-DD")
    call_p.add_argument("--counter", metavar="TEXT", help="counter-read")
    call_p.add_argument("--premortem", metavar="TEXT", help="pre-mortem")
    call_p.add_argument("--actor", default=None)
    call_p.add_argument("--class", dest="klass", default=None)
    _add_json(call_p)
    call_p.set_defaults(func=cmd_call)

    claim_p = sub.add_parser(
        "claim",
        help="file a completion claim as CLAIMED, with the evidence expectation",
    )
    claim_p.add_argument("text", nargs="?")
    claim_p.add_argument("--evidence", help="path, path#L12-L18, ledger:<id>, or http(s) URL")
    claim_p.add_argument("--expect", help="case-sensitive literal substring")
    claim_p.add_argument("--expect-regex", dest="expect_regex", help="case-sensitive regular expression")
    claim_p.add_argument("--actor", default=None)
    _add_json(claim_p)
    claim_p.set_defaults(func=cmd_claim)

    verify_p = sub.add_parser(
        "verify",
        help="re-read a claim's evidence and match the filed expectation",
        description=(
            "Re-read the claim's evidence pointer and match it against the "
            "expectation recorded when the claim was filed. A file path is read "
            "locally (the cited line range, then the whole file). ledger:<id> "
            "is read from this ledger. An http(s) URL is fetched with urllib "
            "and the expectation is matched against the response body; a status "
            "code on its own does not land the claim. The URL fetch is the only "
            "network-touching operation in this tool. The verifier name must "
            "differ from the claimant unless --self-verify is passed, and a "
            "self-verified landing stays labeled SELF-VERIFIED."
        ),
    )
    verify_p.add_argument("claim_id", nargs="?")
    verify_p.add_argument("--by", default=None, help="name of the verifier")
    verify_p.add_argument(
        "--self-verify",
        action="store_true",
        help="allow the claimant to verify, and label the landing SELF-VERIFIED",
    )
    _add_json(verify_p)
    verify_p.set_defaults(func=cmd_verify)

    grade_p = sub.add_parser(
        "grade",
        help="grade a call right or wrong, then print the scorecard",
    )
    grade_p.add_argument("call_id", nargs="?")
    grade_p.add_argument("--verdict", choices=["right", "wrong"])
    grade_p.add_argument("--evidence", help="what showed the verdict")
    grade_p.add_argument("--actor", default=None)
    _add_json(grade_p)
    grade_p.set_defaults(func=cmd_grade)

    score_p = sub.add_parser(
        "scorecard",
        help="print the scorecard of graded calls",
        description=(
            "Print the same scorecard uh grade prints after a verdict: "
            "all-time rate, forward rate, Brier score, and rates split by class."
        ),
    )
    score_p.add_argument(
        "--json",
        action="store_true",
        help="print one JSON object with the scorecard text",
    )
    score_p.set_defaults(func=cmd_scorecard)

    audit_p = sub.add_parser(
        "audit",
        help="flag stale claims, overdue calls, incomplete entries, and hash-chain breaks",
        description=(
            "Check the ledger file and ledger.head. Registration commands refuse "
            "incomplete entries when they are written. Audit reports incomplete "
            "entries that were hand-edited or imported, CLAIMED claims older than "
            "the stale threshold, calls past their resolution date that are still "
            "ungraded, breaks in the hash chain, and a ledger.head that does not "
            "match the latest line. Unknown event types are skipped when state "
            "is derived and listed as warnings. Warnings exit non-zero only with "
            "--strict. --head SEQ:HASH checks that line, and may be repeated. "
            "A bare sha256 still checks only the latest line and warns. "
            "The exit code is non-zero when anything is flagged. Audit does "
            "not re-read evidence and does not fetch URLs."
        ),
    )
    audit_p.add_argument(
        "--stale-days",
        type=int,
        default=DEFAULT_STALE_DAYS,
        help=f"CLAIMED claims older than this many days are flagged (default {DEFAULT_STALE_DAYS})",
    )
    audit_p.add_argument(
        "--head",
        action="append",
        dest="heads",
        default=None,
        metavar="SEQ:HASH",
        help=(
            "published head from uh head, as seq:sha256; repeat for more than one. "
            "A bare sha256 checks only the latest line and warns"
        ),
    )
    audit_p.add_argument(
        "--strict",
        action="store_true",
        help="exit non-zero when an unknown event type is warned",
    )
    audit_p.set_defaults(func=cmd_audit)

    head_p = sub.add_parser(
        "head",
        help="print seq:sha256 of the latest ledger line from ledger.head",
    )
    head_p.set_defaults(func=cmd_head)

    render_p = sub.add_parser("render", help="regenerate CALLS.md from ledger.jsonl")
    render_p.set_defaults(func=cmd_render)

    demo_p = sub.add_parser(
        "demo",
        help="run a fictional story in a temporary directory and print the transcript",
        description=(
            "Run the ledger through a fictional story in a temporary directory. "
            "The current directory is not modified. A fixed clock is used so the "
            "transcript does not change between runs."
        ),
    )
    demo_p.set_defaults(func=cmd_demo)

    import_p = sub.add_parser(
        "import",
        help="import a calls-scorecard-v1 JSON file",
        description=(
            "Append calls from a calls-scorecard-v1 file. Events are stamped "
            "with the import time. The recommended actor for a machine import "
            "is import, because the batch event carries the source provenance. "
            "Only a strict ISO resolution date is stored as resolves. Refuses "
            "to run in a git work tree unless --allow-in-repo is passed."
        ),
    )
    import_p.add_argument("source", help="path to the source JSON file")
    import_p.add_argument("--actor", required=True, help="recommended value: import")
    import_p.add_argument("--dry-run", action="store_true", help="validate and print the plan without writing")
    import_p.add_argument(
        "--accept-missing-evidence",
        action="store_true",
        help='grade RIGHT/WRONG rows that have no outcome text as "(no outcome text in source)"',
    )
    import_p.add_argument(
        "--allow-in-repo",
        action="store_true",
        help="allow import inside a git work tree",
    )
    import_p.add_argument(
        "--ignore-drift",
        action="store_true",
        help="skip records whose stored text changed, instead of stopping",
    )
    import_p.set_defaults(func=cmd_import)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "audit" and args.stale_days < 0:
            raise UserError("stale-days must be zero or greater")
        return args.func(args)
    except DriftError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except UserError as exc:
        if getattr(args, "json", False):
            body: dict = {"ok": False, "error": str(exc)}
            if exc.missing:
                body["missing"] = exc.missing
            print(json.dumps(body), file=sys.stderr)
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1
