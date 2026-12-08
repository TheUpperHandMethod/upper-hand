# Calls

Rendered from `ledger.jsonl` by upper-hand 0.1.0. This file is a view. The ledger is the record.

Regenerate it with `uh render`. Editing this file does not change the ledger.

Hash chain: ok (26 events).

Head: `6066a7cc30a9f2951019c93d8ca969430458dced48a0915f68608606c5d2097b` (seq 26).

## Method start

In effect: 2026-06-01, set at 2026-06-01T09:00:00Z by inkwell (evt-0004).

## Scorecard

    method start: 2026-06-01
      set at 2026-06-01T09:00:00Z by inkwell (evt-0004)
    graded: 9
    ungraded: 3
    all-time rate: 0.556 (5/9)
    forward rate: 0.571 (4/7)
      counts calls registered after 2026-06-01
      graded calls outside the window: 2
    brier: 0.1035
    by class:
      headings: 0.500 (1/2)
      import: 0.500 (1/2)
      notices: 1.000 (1/1)
      pilot: 0.500 (1/2)
      quality: 0.500 (1/2)

## Calls

### call-1 — graded wrong

- text: The spring drawer survey finishes with every slip transcribed.
- class: pilot
- actor: inkwell
- confidence: 0.35
- falsifier: a drawer remains untranscribed when the survey closes
- resolves: 2026-05-20
- counter-read: faded slips on the west wall are set aside and never counted
- pre-mortem: the log counts drawers opened rather than slips transcribed
- registered: 2026-05-04T09:10:00Z (evt-0002)
- forward window: outside (registered on or before 2026-06-01)
- grade: wrong
- grade evidence: The survey closed with forty slips still unread.
- graded: 2026-12-08T13:00:00Z by sable (evt-0018)

### call-2 — graded right

- text: The spring survey produces a shelf map covering the east wall.
- class: pilot
- actor: inkwell
- confidence: 0.62
- falsifier: the east wall has no finished map when May ends
- resolves: 2026-05-28
- counter-read: the map is drafted and then left in a closed folder
- pre-mortem: the map covers the wrong wall and is still called done
- registered: 2026-05-06T09:00:00Z (evt-0003)
- forward window: outside (registered on or before 2026-06-01)
- grade: right
- grade evidence: The east-wall map was pinned in the workroom.
- graded: 2026-12-08T13:00:00Z by sable (evt-0019)

### call-3 — graded right

- text: Subject headings use the workshop heading list.
- class: headings
- actor: inkwell
- confidence: 0.70
- falsifier: a sampled card uses a heading from outside the workshop list
- resolves: 2026-08-20
- counter-read: the list is applied only to the cards that were easy to read
- pre-mortem: the sample avoids the drawers where the list was skipped
- registered: 2026-08-01T10:00:00Z (evt-0005)
- forward window: inside (registered after 2026-06-01)
- grade: right
- grade evidence: A sample of cards used the workshop heading list.
- graded: 2026-12-08T13:00:00Z by sable (evt-0020)

### call-4 — graded wrong

- text: Every card has a subject heading.
- class: headings
- actor: inkwell
- confidence: 0.40
- falsifier: a card is filed with the heading line blank
- resolves: 2026-08-20
- counter-read: blank lines are filled during a later pass
- pre-mortem: the count skips cards that were added after the sample
- registered: 2026-08-01T10:05:00Z (evt-0006)
- forward window: inside (registered after 2026-06-01)
- grade: wrong
- grade evidence: Twelve cards had a blank heading line.
- graded: 2026-12-08T13:00:00Z by sable (evt-0021)

### call-5 — graded right

- text: A forty-card spot check finds no swapped titles.
- class: quality
- actor: inkwell
- confidence: 0.90
- falsifier: the spot check lists a title on the wrong card
- resolves: 2026-09-15
- counter-read: the checker compares cards to the drawer label only
- pre-mortem: swaps inside one drawer are invisible to that check
- registered: 2026-09-01T10:00:00Z (evt-0007)
- forward window: inside (registered after 2026-06-01)
- grade: right
- grade evidence: The spot check listed zero swapped titles.
- graded: 2026-12-08T13:00:00Z by sable (evt-0022)

### call-6 — graded wrong

- text: The duplicate pass finds zero duplicate cards.
- class: quality
- actor: inkwell
- confidence: 0.20
- falsifier: the pass lists at least one repeated card
- resolves: 2026-09-15
- counter-read: near-duplicates with one changed letter are kept as distinct
- pre-mortem: the pass compares titles and ignores matching shelf marks
- registered: 2026-09-01T10:05:00Z (evt-0008)
- forward window: inside (registered after 2026-06-01)
- grade: wrong
- grade evidence: The pass listed nine duplicate cards.
- graded: 2026-12-08T13:00:00Z by sable (evt-0023)

### call-7 — registered

- text: The November open-hours trial runs five afternoons.
- class: schedule
- actor: inkwell
- confidence: 0.50
- falsifier: fewer than five afternoons are held in November
- resolves: 2026-11-15
- counter-read: two afternoons are merged and still counted as five
- pre-mortem: the calendar is printed before anyone is assigned to staff it
- registered: 2026-10-01T09:00:00Z (evt-0010)
- forward window: inside (registered after 2026-06-01)
- grade: ungraded

### call-8 — graded right

- text: A reading-room notice about the December closure is posted.
- class: notices
- actor: inkwell
- confidence: 0.85
- falsifier: no closure notice is on the board on the resolution date
- resolves: 2026-11-05
- counter-read: the notice is drafted and left in the office
- pre-mortem: a different notice is posted and treated as this one
- registered: 2026-11-02T09:00:00Z (evt-0011)
- forward window: inside (registered after 2026-06-01)
- grade: right
- grade evidence: The notice was on the workroom board.
- graded: 2026-12-08T13:00:00Z by sable (evt-0024)

### call-9 — graded right

- text: The December import of the Vellum Index reports zero unresolved conflicts.
- class: import
- actor: inkwell
- confidence: 0.80
- falsifier: the import log lists one or more unresolved conflicts
- resolves: 2026-12-01
- counter-read: unlabeled slips are skipped and never reach the log
- pre-mortem: an encoding mismatch drops titles while the summary still says clean
- registered: 2026-12-02T09:00:00Z (evt-0012)
- forward window: inside (registered after 2026-06-01)
- grade: right
- grade evidence: The import log says conflicts: 0.
- graded: 2026-12-08T13:00:00Z by sable (evt-0025)

### call-10 — graded wrong

- text: The December import finishes in under two hours.
- class: import
- actor: inkwell
- confidence: 0.55
- falsifier: the run elapsed time is two hours or longer
- resolves: 2026-12-01
- counter-read: a small batch lets a slow parser finish early
- pre-mortem: the clock starts after the scan, so the logged duration looks short
- registered: 2026-12-02T09:05:00Z (evt-0013)
- forward window: inside (registered after 2026-06-01)
- grade: wrong
- grade evidence: The run took four hours.
- graded: 2026-12-08T13:00:00Z by sable (evt-0026)

### call-11 — registered

- text: The reading-room terminals show the Vellum Index by March.
- class: schedule
- actor: inkwell
- confidence: 0.60
- falsifier: a terminal still shows the old card list on 2027-03-31
- resolves: 2027-03-31
- counter-read: the terminals stay on the old list until someone swaps the display
- pre-mortem: the index is built but the terminal job is never scheduled
- registered: 2026-12-08T09:00:00Z (evt-0014)
- forward window: inside (registered after 2026-06-01)
- grade: ungraded

### call-12 — registered

- text: The volunteer session on the new index happens in April.
- class: schedule
- actor: inkwell
- confidence: 0.45
- falsifier: no volunteer session is held by 2027-04-15
- resolves: 2027-04-15
- counter-read: a short briefing is counted as the full session
- pre-mortem: the session is announced and then dropped from the calendar
- registered: 2026-12-08T09:05:00Z (evt-0015)
- forward window: inside (registered after 2026-06-01)
- grade: ungraded

## Claims

### claim-1 — CLAIMED

- text: The east-wall shelf map was copied into the workroom notes.
- actor: inkwell
- filed: 2026-09-15T15:00:00Z (evt-0009)
- evidence: notes/shelf-map.txt#L1-L3
- expect (substring): east wall complete
- verification: none

### claim-2 — LANDED

- text: Imported the December Vellum Index batch.
- actor: inkwell
- filed: 2026-12-08T12:00:00Z (evt-0016)
- evidence: notes/import-log.txt#L4-L6
- expect (substring): conflicts: 0
- verified by: sable at 2026-12-08T12:10:00Z (evt-0017)
- content sha256: ea6650d562a4ccc07431ac83119473fcb96c5e6fe7bcfadba70055da8d31b76f
- drift: no

## Events

| seq | id | type | ts | actor | subject |
| --- | --- | --- | --- | --- | --- |
| 1 | evt-0001 | ledger.init | 2026-05-04T09:00:00Z | inkwell | ledger |
| 2 | evt-0002 | call.registered | 2026-05-04T09:10:00Z | inkwell | call-1 |
| 3 | evt-0003 | call.registered | 2026-05-06T09:00:00Z | inkwell | call-2 |
| 4 | evt-0004 | method.start_set | 2026-06-01T09:00:00Z | inkwell | method |
| 5 | evt-0005 | call.registered | 2026-08-01T10:00:00Z | inkwell | call-3 |
| 6 | evt-0006 | call.registered | 2026-08-01T10:05:00Z | inkwell | call-4 |
| 7 | evt-0007 | call.registered | 2026-09-01T10:00:00Z | inkwell | call-5 |
| 8 | evt-0008 | call.registered | 2026-09-01T10:05:00Z | inkwell | call-6 |
| 9 | evt-0009 | claim.filed | 2026-09-15T15:00:00Z | inkwell | claim-1 |
| 10 | evt-0010 | call.registered | 2026-10-01T09:00:00Z | inkwell | call-7 |
| 11 | evt-0011 | call.registered | 2026-11-02T09:00:00Z | inkwell | call-8 |
| 12 | evt-0012 | call.registered | 2026-12-02T09:00:00Z | inkwell | call-9 |
| 13 | evt-0013 | call.registered | 2026-12-02T09:05:00Z | inkwell | call-10 |
| 14 | evt-0014 | call.registered | 2026-12-08T09:00:00Z | inkwell | call-11 |
| 15 | evt-0015 | call.registered | 2026-12-08T09:05:00Z | inkwell | call-12 |
| 16 | evt-0016 | claim.filed | 2026-12-08T12:00:00Z | inkwell | claim-2 |
| 17 | evt-0017 | claim.verified | 2026-12-08T12:10:00Z | sable | claim-2 |
| 18 | evt-0018 | call.graded | 2026-12-08T13:00:00Z | sable | call-1 |
| 19 | evt-0019 | call.graded | 2026-12-08T13:00:00Z | sable | call-2 |
| 20 | evt-0020 | call.graded | 2026-12-08T13:00:00Z | sable | call-3 |
| 21 | evt-0021 | call.graded | 2026-12-08T13:00:00Z | sable | call-4 |
| 22 | evt-0022 | call.graded | 2026-12-08T13:00:00Z | sable | call-5 |
| 23 | evt-0023 | call.graded | 2026-12-08T13:00:00Z | sable | call-6 |
| 24 | evt-0024 | call.graded | 2026-12-08T13:00:00Z | sable | call-8 |
| 25 | evt-0025 | call.graded | 2026-12-08T13:00:00Z | sable | call-9 |
| 26 | evt-0026 | call.graded | 2026-12-08T13:00:00Z | sable | call-10 |
