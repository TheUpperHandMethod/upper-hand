"""Fictional end-to-end story. A fixed clock keeps the transcript stable."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path


def _moment(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def run_command(argv: list[str], moment: datetime) -> tuple[int, str, str]:
    from upper_hand.cli import main
    from upper_hand.ledger import frozen_clock

    stdout, stderr = StringIO(), StringIO()
    with frozen_clock(moment):
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                code = main(argv)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
    return int(code), stdout.getvalue(), stderr.getvalue()


def _show(clock: str, command: str, out: str, err: str) -> str:
    body = ""
    if out:
        body += out if out.endswith("\n") else out + "\n"
    if err:
        body += err if err.endswith("\n") else err + "\n"
    text = f"# {clock}\n$ {command}\n"
    if body:
        text += body
    return text


def _quote(argv: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in argv)


def _call(
    text: str,
    confidence: str,
    falsifier: str,
    resolves: str,
    counter: str,
    premortem: str,
    klass: str,
) -> list[str]:
    return [
        "call",
        text,
        "--confidence",
        confidence,
        "--falsifier",
        falsifier,
        "--resolves",
        resolves,
        "--counter",
        counter,
        "--premortem",
        premortem,
        "--class",
        klass,
        "--actor",
        "inkwell",
    ]


def build_transcript(directory: Path) -> tuple[str, str | None]:
    blocks = [
        "# Fixed clock. Every run of uh demo prints this same transcript.\n"
        "# The story is fictional. Lampblack Workshop and the Vellum Index are not real.\n"
    ]
    error: str | None = None

    def uh(clock: str, argv: list[str], expect: int) -> None:
        nonlocal error
        if error is not None:
            return
        code, out, err = run_command(argv, _moment(clock))
        blocks.append(_show(clock, "uh " + _quote(argv), out, err))
        if code != expect:
            error = (
                f"uh {_quote(argv)} returned {code}, expected {expect}\n{out}{err}"
            )

    uh("2026-05-02T09:00:00Z", ["init"], 0)
    uh(
        "2026-05-02T09:01:00Z",
        _call(
            "The spring drawer survey finishes with every slip transcribed.",
            "0.40",
            "a drawer remains untranscribed at the end of the survey",
            "2026-05-20",
            "the west-wall slips are too faded to read and are set aside",
            "the survey log counts drawers opened rather than slips transcribed",
            "pilot",
        ),
        0,
    )
    uh(
        "2026-06-01T09:00:00Z",
        ["method-start", "2026-06-01", "--actor", "inkwell"],
        0,
    )
    uh(
        "2026-12-08T12:00:00Z",
        _call(
            "The December import of the Vellum Index reports zero unresolved conflicts.",
            "0.80",
            "the import log lists one or more unresolved conflicts",
            "2026-12-01",
            "unlabeled slips in the west drawers are skipped and never reach the log",
            "an encoding mismatch drops accented titles while the summary still says clean",
            "import",
        ),
        0,
    )
    uh(
        "2026-12-08T12:01:00Z",
        _call(
            "The December import finishes in under two hours.",
            "0.55",
            "the run elapsed time is two hours or longer",
            "2026-12-01",
            "the batch is small enough that a slow parser still finishes early",
            "the clock starts after the scan, so the logged duration looks short",
            "import",
        ),
        0,
    )
    uh(
        "2026-12-08T12:02:00Z",
        _call(
            "The reading-room terminals show the Vellum Index by March.",
            "0.65",
            "a terminal still shows the old card list on 2027-03-31",
            "2027-03-31",
            "the terminals stay on the old list until someone swaps the display",
            "the index is built but the terminal job is never scheduled",
            "schedule",
        ),
        0,
    )
    blocks.append(
        "# The claim is filed with a pointer that does not resolve yet.\n"
        "# Verify re-reads that pointer. On failure it appends nothing.\n"
    )
    uh(
        "2026-12-08T12:03:00Z",
        [
            "claim",
            "Imported the December Vellum Index batch.",
            "--evidence",
            "notes/import-log.txt#L4-L6",
            "--expect",
            "conflicts: 0",
            "--actor",
            "inkwell",
        ],
        0,
    )
    uh(
        "2026-12-08T12:04:00Z",
        ["verify", "claim-1", "--by", "sable"],
        1,
    )
    if error is None:
        blocks.append(
            "# The file is created so the same pointer now resolves.\n"
            "# The claim is not edited.\n"
        )
        shell = (
            "mkdir -p notes && printf '%s\\n' "
            "'Vellum Index import' "
            "'batch: december' "
            "'operator: inkwell' "
            "'summary: conflicts: 0' "
            "'rows: 1280' "
            "'status: closed' "
            "> notes/import-log.txt"
        )
        proc = subprocess.run(
            ["bash", "-c", shell],
            cwd=directory,
            capture_output=True,
            text=True,
        )
        blocks.append(_show("2026-12-08T12:05:00Z", shell, proc.stdout, proc.stderr))
        if proc.returncode != 0:
            error = f"shell returned {proc.returncode}\n{proc.stderr}"
    uh(
        "2026-12-08T12:06:00Z",
        ["verify", "claim-1", "--by", "sable"],
        0,
    )
    uh(
        "2026-12-08T12:07:00Z",
        [
            "grade",
            "call-1",
            "--verdict",
            "wrong",
            "--evidence",
            "The survey closed with 40 slips still unread.",
            "--actor",
            "sable",
        ],
        0,
    )
    uh(
        "2026-12-08T12:08:00Z",
        [
            "grade",
            "call-2",
            "--verdict",
            "right",
            "--evidence",
            "Import log line: conflicts: 0, rows: 1280.",
            "--actor",
            "sable",
        ],
        0,
    )
    uh(
        "2026-12-08T12:09:00Z",
        [
            "grade",
            "call-3",
            "--verdict",
            "wrong",
            "--evidence",
            "The run took four hours and ten minutes.",
            "--actor",
            "sable",
        ],
        0,
    )
    uh("2026-12-08T12:10:00Z", ["head"], 0)
    transcript = "\n".join(blocks).rstrip() + "\n"
    if error is None:
        error = _check(transcript)
    return transcript, error


def _check(transcript: str) -> str | None:
    from upper_hand.ledger import chain_problems, head_flags, ledger_path, load_state, read_lines

    state = load_state(ledger_path())
    problems: list[str] = []
    if chain_problems(state.lines):
        problems.append("hash chain broke")
    if head_flags(ledger_path().parent, read_lines(ledger_path())):
        problems.append("head anchor broke")
    claim = state.claims.get("claim-1")
    if claim is None or claim.verification is None or claim.label() != "LANDED":
        problems.append("claim-1 did not land")
    grades = {
        call_id: (call.grade.verdict if call.grade else None)
        for call_id, call in state.calls.items()
    }
    expected = {
        "call-1": "wrong",
        "call-2": "right",
        "call-3": "wrong",
        "call-4": None,
    }
    if grades != expected:
        problems.append(f"grades were {grades}")
    for snippet in (
        "remains CLAIMED",
        "landed claim-1 (verified by sable)",
        "forward rate: 0.500 (1/2)",
        "all-time rate: 0.333 (1/3)",
        "brier: 0.1675",
        "method start: 2026-06-01",
    ):
        if snippet not in transcript:
            problems.append(f"transcript missing {snippet}")
    if "SELF-VERIFIED" in transcript:
        problems.append("demo labeled a landing SELF-VERIFIED")
    if problems:
        return "; ".join(problems)
    return None


def run_demo() -> int:
    directory = Path(tempfile.mkdtemp(prefix="uh-demo-"))
    previous = Path.cwd()
    transcript = ""
    error: str | None = None
    try:
        os.chdir(directory)
        transcript, error = build_transcript(directory)
    finally:
        os.chdir(previous)
        shutil.rmtree(directory, ignore_errors=True)
    sys.stdout.write(transcript)
    if error:
        print(error, file=sys.stderr)
        return 1
    return 0
