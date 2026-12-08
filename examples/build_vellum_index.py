"""Write the fictional Vellum Index ledger into examples/vellum-index.

Lampblack Workshop, Grey Wharf, and the Vellum Index are not real.
Run from the repository root: python examples/build_vellum_index.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from upper_hand.demo import run_command  # noqa: E402


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def _call(moment, text, confidence, resolves, klass, falsifier, counter, premortem):
    code, out, err = run_command(
        [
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
        ],
        moment,
    )
    if code != 0:
        raise SystemExit(f"call failed\n{out}{err}")


def _grade(moment, call_id, verdict, evidence):
    code, out, err = run_command(
        [
            "grade",
            call_id,
            "--verdict",
            verdict,
            "--evidence",
            evidence,
            "--actor",
            "sable",
        ],
        moment,
    )
    if code != 0:
        raise SystemExit(f"grade failed\n{out}{err}")


def build(dest: Path) -> None:
    import os

    dest.mkdir(parents=True, exist_ok=True)
    ledger = dest / "ledger.jsonl"
    if ledger.exists():
        raise SystemExit(f"{ledger} already exists")
    previous = Path.cwd()
    os.chdir(dest)
    try:
        code, out, err = run_command(["init", "--actor", "inkwell"], _at("2026-05-04T09:00:00"))
        if code != 0:
            raise SystemExit(err or out)
        _call(
            _at("2026-05-04T09:10:00"),
            "The spring drawer survey finishes with every slip transcribed.",
            "0.35",
            "2026-05-20",
            "pilot",
            "a drawer remains untranscribed when the survey closes",
            "faded slips on the west wall are set aside and never counted",
            "the log counts drawers opened rather than slips transcribed",
        )
        _call(
            _at("2026-05-06T09:00:00"),
            "The spring survey produces a shelf map covering the east wall.",
            "0.62",
            "2026-05-28",
            "pilot",
            "the east wall has no finished map when May ends",
            "the map is drafted and then left in a closed folder",
            "the map covers the wrong wall and is still called done",
        )
        code, out, err = run_command(
            ["method-start", "2026-06-01", "--actor", "inkwell"],
            _at("2026-06-01T09:00:00"),
        )
        if code != 0:
            raise SystemExit(err or out)
        _call(
            _at("2026-08-01T10:00:00"),
            "Subject headings use the workshop heading list.",
            "0.70",
            "2026-08-20",
            "headings",
            "a sampled card uses a heading from outside the workshop list",
            "the list is applied only to the cards that were easy to read",
            "the sample avoids the drawers where the list was skipped",
        )
        _call(
            _at("2026-08-01T10:05:00"),
            "Every card has a subject heading.",
            "0.40",
            "2026-08-20",
            "headings",
            "a card is filed with the heading line blank",
            "blank lines are filled during a later pass",
            "the count skips cards that were added after the sample",
        )
        _call(
            _at("2026-09-01T10:00:00"),
            "A forty-card spot check finds no swapped titles.",
            "0.90",
            "2026-09-15",
            "quality",
            "the spot check lists a title on the wrong card",
            "the checker compares cards to the drawer label only",
            "swaps inside one drawer are invisible to that check",
        )
        _call(
            _at("2026-09-01T10:05:00"),
            "The duplicate pass finds zero duplicate cards.",
            "0.20",
            "2026-09-15",
            "quality",
            "the pass lists at least one repeated card",
            "near-duplicates with one changed letter are kept as distinct",
            "the pass compares titles and ignores matching shelf marks",
        )
        code, out, err = run_command(
            [
                "claim",
                "The east-wall shelf map was copied into the workroom notes.",
                "--evidence",
                "notes/shelf-map.txt#L1-L3",
                "--expect",
                "east wall complete",
                "--actor",
                "inkwell",
            ],
            _at("2026-09-15T15:00:00"),
        )
        if code != 0:
            raise SystemExit(err or out)
        _call(
            _at("2026-10-01T09:00:00"),
            "The November open-hours trial runs five afternoons.",
            "0.50",
            "2026-11-15",
            "schedule",
            "fewer than five afternoons are held in November",
            "two afternoons are merged and still counted as five",
            "the calendar is printed before anyone is assigned to staff it",
        )
        _call(
            _at("2026-11-02T09:00:00"),
            "A reading-room notice about the December closure is posted.",
            "0.85",
            "2026-11-05",
            "notices",
            "no closure notice is on the board on the resolution date",
            "the notice is drafted and left in the office",
            "a different notice is posted and treated as this one",
        )
        _call(
            _at("2026-12-02T09:00:00"),
            "The December import of the Vellum Index reports zero unresolved conflicts.",
            "0.80",
            "2026-12-01",
            "import",
            "the import log lists one or more unresolved conflicts",
            "unlabeled slips are skipped and never reach the log",
            "an encoding mismatch drops titles while the summary still says clean",
        )
        _call(
            _at("2026-12-02T09:05:00"),
            "The December import finishes in under two hours.",
            "0.55",
            "2026-12-01",
            "import",
            "the run elapsed time is two hours or longer",
            "a small batch lets a slow parser finish early",
            "the clock starts after the scan, so the logged duration looks short",
        )
        _call(
            _at("2026-12-08T09:00:00"),
            "The reading-room terminals show the Vellum Index by March.",
            "0.60",
            "2027-03-31",
            "schedule",
            "a terminal still shows the old card list on 2027-03-31",
            "the terminals stay on the old list until someone swaps the display",
            "the index is built but the terminal job is never scheduled",
        )
        _call(
            _at("2026-12-08T09:05:00"),
            "The volunteer session on the new index happens in April.",
            "0.45",
            "2027-04-15",
            "schedule",
            "no volunteer session is held by 2027-04-15",
            "a short briefing is counted as the full session",
            "the session is announced and then dropped from the calendar",
        )
        notes = dest / "notes"
        notes.mkdir(exist_ok=True)
        (notes / "import-log.txt").write_text(
            "Vellum Index import\n"
            "batch: december\n"
            "operator: inkwell\n"
            "summary: conflicts: 0\n"
            "rows: 1280\n"
            "status: closed\n",
            encoding="utf-8",
        )
        code, out, err = run_command(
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
            _at("2026-12-08T12:00:00"),
        )
        if code != 0:
            raise SystemExit(err or out)
        code, out, err = run_command(
            ["verify", "claim-2", "--by", "sable"],
            _at("2026-12-08T12:10:00"),
        )
        if code != 0:
            raise SystemExit(f"verify failed\n{out}{err}")
        graded = [
            ("call-1", "wrong", "The survey closed with forty slips still unread."),
            ("call-2", "right", "The east-wall map was pinned in the workroom."),
            ("call-3", "right", "A sample of cards used the workshop heading list."),
            ("call-4", "wrong", "Twelve cards had a blank heading line."),
            ("call-5", "right", "The spot check listed zero swapped titles."),
            ("call-6", "wrong", "The pass listed nine duplicate cards."),
            ("call-8", "right", "The notice was on the workroom board."),
            ("call-9", "right", "The import log says conflicts: 0."),
            ("call-10", "wrong", "The run took four hours."),
        ]
        stamp = _at("2026-12-08T13:00:00")
        for call_id, verdict, evidence in graded:
            _grade(stamp, call_id, verdict, evidence)
    finally:
        os.chdir(previous)


if __name__ == "__main__":
    build(ROOT / "examples" / "vellum-index")
