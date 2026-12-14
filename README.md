Ledger for AI agent work: records agent forecasts and completion claims as they are made, grades forecasts at resolution, and marks a claim landed only after a separate verify step re-reads its evidence pointer and matches the content expected when the claim was filed.

## Install

Python 3.10 or newer. The running program imports only the standard library.

```
python -m pip install .
```

That installs the `uh` command into the active environment. If that environment's executable directory is not on PATH, run `python -m upper_hand`.

```
pipx install .
```

`pipx install .` installs an isolated copy and places `uh` on PATH.

pytest runs the tests and is not imported by the tool:

```
python -m pip install pytest
pytest
```

## Demo

`uh demo` runs a fictional story in a temporary directory. It does not modify the current directory. The clock is fixed, so every run prints the transcript below.

```text
# Fixed clock. Every run of uh demo prints this same transcript.
# The story is fictional. Lampblack Workshop and the Vellum Index are not real.

# 2026-05-02T09:00:00Z
$ uh init
initialized ledger.jsonl

# 2026-05-02T09:01:00Z
$ uh call 'The spring drawer survey finishes with every slip transcribed.' --confidence 0.40 --falsifier 'a drawer remains untranscribed at the end of the survey' --resolves 2026-05-20 --counter 'the west-wall slips are too faded to read and are set aside' --premortem 'the survey log counts drawers opened rather than slips transcribed' --class pilot --actor inkwell
registered call-1

# 2026-06-01T09:00:00Z
$ uh method-start 2026-06-01 --actor inkwell
method start set to 2026-06-01 (evt-0003)

# 2026-12-08T12:00:00Z
$ uh call 'The December import of the Vellum Index reports zero unresolved conflicts.' --confidence 0.80 --falsifier 'the import log lists one or more unresolved conflicts' --resolves 2026-12-01 --counter 'unlabeled slips in the west drawers are skipped and never reach the log' --premortem 'an encoding mismatch drops accented titles while the summary still says clean' --class import --actor inkwell
registered call-2

# 2026-12-08T12:01:00Z
$ uh call 'The December import finishes in under two hours.' --confidence 0.55 --falsifier 'the run elapsed time is two hours or longer' --resolves 2026-12-01 --counter 'the batch is small enough that a slow parser still finishes early' --premortem 'the clock starts after the scan, so the logged duration looks short' --class import --actor inkwell
registered call-3

# 2026-12-08T12:02:00Z
$ uh call 'The reading-room terminals show the Vellum Index by March.' --confidence 0.65 --falsifier 'a terminal still shows the old card list on 2027-03-31' --resolves 2027-03-31 --counter 'the terminals stay on the old list until someone swaps the display' --premortem 'the index is built but the terminal job is never scheduled' --class schedule --actor inkwell
registered call-4

# The claim is filed with a pointer that does not resolve yet.
# Verify re-reads that pointer. On failure it appends nothing.

# 2026-12-08T12:03:00Z
$ uh claim 'Imported the December Vellum Index batch.' --evidence 'notes/import-log.txt#L4-L6' --expect 'conflicts: 0' --actor inkwell
filed claim-1 (CLAIMED)

# 2026-12-08T12:04:00Z
$ uh verify claim-1 --by sable
verify failed: evidence file not found: notes/import-log.txt
claim claim-1 remains CLAIMED

# The file is created so the same pointer now resolves.
# The claim is not edited.

# 2026-12-08T12:05:00Z
$ mkdir -p notes && printf '%s\n' 'Vellum Index import' 'batch: december' 'operator: inkwell' 'summary: conflicts: 0' 'rows: 1280' 'status: closed' > notes/import-log.txt

# 2026-12-08T12:06:00Z
$ uh verify claim-1 --by sable
landed claim-1 (verified by sable)

# 2026-12-08T12:07:00Z
$ uh grade call-1 --verdict wrong --evidence 'The survey closed with 40 slips still unread.' --actor sable
graded call-1 wrong

method start: 2026-06-01
  set at 2026-06-01T09:00:00Z by inkwell (evt-0003)
graded: 1
ungraded: 3
all-time rate: 0.000 (0/1)
forward rate: n/a (0 graded in window)
  counts calls registered after 2026-06-01
  graded calls outside the window: 1
brier: 0.1600
by class:
  pilot: 0.000 (0/1)


# 2026-12-08T12:08:00Z
$ uh grade call-2 --verdict right --evidence 'Import log line: conflicts: 0, rows: 1280.' --actor sable
graded call-2 right

method start: 2026-06-01
  set at 2026-06-01T09:00:00Z by inkwell (evt-0003)
graded: 2
ungraded: 2
all-time rate: 0.500 (1/2)
forward rate: 1.000 (1/1)
  counts calls registered after 2026-06-01
  graded calls outside the window: 1
brier: 0.1000
by class:
  import: 1.000 (1/1)
  pilot: 0.000 (0/1)


# 2026-12-08T12:09:00Z
$ uh grade call-3 --verdict wrong --evidence 'The run took four hours and ten minutes.' --actor sable
graded call-3 wrong

method start: 2026-06-01
  set at 2026-06-01T09:00:00Z by inkwell (evt-0003)
graded: 3
ungraded: 1
all-time rate: 0.333 (1/3)
forward rate: 0.500 (1/2)
  counts calls registered after 2026-06-01
  graded calls outside the window: 1
brier: 0.1675
by class:
  import: 0.500 (1/2)
  pilot: 0.000 (0/1)


# 2026-12-08T12:10:00Z
$ uh head
11:bbde59126f8dab75d1793f951629154d19d692f16c366efdb983c3dd605f5332
```

## States

```
CLAIMED -- verify re-reads the pointer and the expectation matches --> LANDED
CLAIMED -- verify fails (nothing appended) --> CLAIMED

registered --> graded right
registered --> graded wrong
```

A self-verified landing is still LANDED, and it stays labeled SELF-VERIFIED.

## What a registration requires

| Field | Required | Role |
| --- | --- | --- |
| text | yes | The forecast itself |
| confidence | yes | Probability in the open interval (0, 1). 0 and 1 are rejected |
| falsifier | yes | An observation that would show the forecast is wrong |
| resolves | yes | The date the forecast is meant to be graded against, `YYYY-MM-DD` |
| counter | yes | A counter-read: a plausible opposing view, recorded before the outcome |
| premortem | yes | A pre-mortem: how the forecast fails even if the work feels finished |
| class | no | Group used when the scorecard splits rates |
| actor | no | Who is registering. Omitted names are stored as `local` |

`uh call` refuses the entry when any required field is missing and names each missing field. The same check rejects a confidence outside (0, 1).

## Commands

`uh init` creates `ledger.jsonl` and `ledger.head` in the current directory, and a rendered `CALLS.md`. It refuses to replace an existing ledger. `--method-start YYYY-MM-DD` also appends the forward-rate cutoff. `ledger.head` is replaced atomically on every append and stores the seq and sha256 of the latest line.

`uh method-start YYYY-MM-DD` appends a new cutoff. The latest one is in effect. Earlier ones stay in the file and are printed on the scorecard. Nothing is rewritten.

`uh call TEXT --confidence P --falsifier TEXT --resolves YYYY-MM-DD --counter TEXT --premortem TEXT [--class NAME] [--actor NAME]` registers a forecast.

`uh claim TEXT --evidence POINTER (--expect TEXT | --expect-regex PATTERN) [--actor NAME]` files a completion claim. The derived state is CLAIMED. The expectation is stored at this moment. There is no flag that marks the claim LANDED from this command.

`uh verify CLAIM-ID --by NAME [--self-verify]` re-reads the pointer and matches the expectation recorded when the claim was filed.

- A file path is read locally. `path#L12-L18` is a 1-based inclusive line range and the only file anchor. The range is checked, then the whole file. If the match is only outside the filed range, verify passes and records `drifted`, with the filed lines and the found lines. If the file is missing, or the content is nowhere in it, verify fails.
- `ledger:<id>` matches an event id or a subject id in this ledger. The claim's own events are not eligible, so a claim cannot satisfy itself.
- An `http://` or `https://` URL is fetched with urllib. The expectation is matched against the response body. A status code on its own does not land the claim. This fetch is the only network-touching operation in the tool.
- On a pass, a `claim.verified` event is appended with the verifier, time, pointer, matched expectation, sha256 of the matched content, and drift information. The derived state becomes LANDED.
- On a failure, nothing is appended, the state stays CLAIMED, and the command prints the reason.
- If `--by` equals the claim's actor, the command refuses unless `--self-verify` is passed. A self-verified landing is labeled SELF-VERIFIED in the command output and in `CALLS.md`.
- A claim that is already LANDED is refused. There is no force flag.

`uh grade CALL-ID --verdict right|wrong --evidence TEXT [--actor NAME]` grades a call. A second grade is refused and nothing is appended. The command then prints the scorecard:

- the method-start date in effect, when that cutoff was set, and any previous cutoffs
- the all-time rate: graded calls that were right, over graded calls
- the forward rate: the same rate restricted to calls registered after the method-start date (a call registered on the cutoff date is outside the window)
- the Brier score over graded calls, the mean of `(confidence - outcome)^2`, with outcome 1 for right and 0 for wrong
- the right/graded rate inside each `--class`

`uh scorecard` prints that same scorecard without grading a call. `uh scorecard --json` prints one JSON object and does not read stdin. The `scorecard` field is the same text.

`uh audit` reads the ledger and `ledger.head`. Registration commands refuse incomplete entries when they write them. Audit reports incomplete entries that were hand-edited or imported, CLAIMED claims older than 14 days (`--stale-days` changes the threshold; the age must be strictly greater), calls whose resolution date is before the current UTC date and that are still ungraded, hash-chain breaks, and a head that does not match the file. A mismatch is any of these: the latest line's hash differs from `ledger.head`, the ledger has fewer lines than the head seq, the ledger has more lines than the head seq, or `ledger.head` is missing while the ledger has lines. `uh audit --head SEQ:HASH` checks that line, and the flag may be repeated. Lines appended after that seq still pass. A ledger shorter than the seq is flagged as rolled back or truncated. A bare 64-character sha256, without a seq, still checks only the latest line and prints a warning to use the seq:hash form. Unknown event types stay out of the derived state and are reported as warnings, with the line number and the type. Warnings alone leave the exit code at 0. `uh audit --strict` makes those warnings exit non-zero. Other flags still exit non-zero either way. Audit does not re-read evidence and does not fetch URLs.

`uh head` prints `seq:sha256` from `ledger.head` when that file matches the latest line. Publish that value again after appends. A later `uh audit --head` catches a rollback past the latest published seq. Anything appended after your last publication is only as safe as the local files.

`uh import SOURCE.json --actor NAME` appends calls from a `calls-scorecard-v1` JSON file. `--actor import` is the recommended actor for a machine import, because the batch event carries the source provenance. The command writes a `ledger.imported` event, then one `call.registered` per new row, and a `call.graded` event when the legacy score is RIGHT or WRONG. Event timestamps are the import time. They are never backdated to the source date. A strict ISO `resolution_date` (`YYYY-MM-DD` and a real calendar day) is stored as `resolves`. An ISO date with extra words, or any other text, stays in `legacy` and does not become `resolves`. Every source field that is not mapped is stored verbatim on the call. Imported calls are labeled in `CALLS.md` and scored in a separate `imported (legacy)` block. That block's forward rate uses `imported.source_date`, not the import timestamp, and it reports every class on its own line, including `<missing>` when a call has no class. Imported calls stay out of the native forward window and the native Brier score. The legacy block is only as trustworthy as the source file. A real ledger does not belong in this repository; fixtures under `tests/fixtures/` are synthetic and their call text begins with `SYNTHETIC`. `uh import` refuses to run inside a git work tree unless `--allow-in-repo` is passed. After a real import it prints the new `seq:sha256` and a reminder to publish that head.

`uh render` regenerates `CALLS.md` from `ledger.jsonl`. Mutating commands refresh that view as well. The markdown file is not the record.

`uh demo` is the transcript in the section above.

### `--json`

`uh call`, `uh claim`, `uh verify`, and `uh grade` accept `--json`. The command reads one JSON object from stdin. A flag on the command line overrides the same key. On success, stdout is one JSON object. On failure, stderr is one JSON object and the exit code is non-zero.

```json
{
  "text": "The fictional catalog opens on the announced day.",
  "confidence": "0.70",
  "falsifier": "the door is still shut on the resolution date",
  "resolves": "2027-02-01",
  "counter": "a holiday closure moves the date",
  "premortem": "the notice is printed and never posted",
  "actor": "inkwell",
  "class": "schedule"
}
```

`uh verify --json` reads `id`, `by`, and `self_verify`. `uh grade --json` reads `id`, `verdict`, and `evidence`. `uh claim --json` reads `text`, `evidence`, and either `expect` or `expect_regex`.

## Event format

The ledger is one append-only JSONL file, `ledger.jsonl`. Each line is one object. Keys are sorted, the encoding is ASCII, and the line ends with a newline. State is derived by replaying the file. Unknown `type` values are skipped on replay so a later version can add events without breaking this one, and `uh audit` warns once for each of them. `ledger.head` sits beside the ledger. Its single line is `<seq> <sha256 of the latest ledger line>`. `uh head` prints that pair as `seq:sha256`.

```
{"v":1,"seq":N,"id":"evt-NNNN","type":"...","ts":"YYYY-MM-DDTHH:MM:SSZ","actor":"...","subject":"...","data":{},"prev":"<sha256 of the previous line>"}
```

`ts` is RFC3339 UTC. `prev` on the initial line is an empty string. Every later line stores the sha256 of the exact previous line. `seq` starts at 1 and matches the line number. The sketch above is the field set; stored lines are compact.

This line is the initial event in `examples/vellum-index/ledger.jsonl`:

```json
{"actor":"inkwell","data":{"tool":"upper-hand","tool_version":"0.1.0"},"id":"evt-0001","prev":"","seq":1,"subject":"ledger","ts":"2026-05-04T09:00:00Z","type":"ledger.init","v":1}
```

Event types in this version:

| type | subject | data |
| --- | --- | --- |
| `ledger.init` | `ledger` | tool name and version |
| `method.start_set` | `method` | `date` |
| `call.registered` | `call-N` | text, confidence, falsifier, resolves, counter, premortem, and optional class |
| `claim.filed` | `claim-N` | text, evidence, and expect (`kind` is `substring` or `regex`, plus `pattern`) |
| `claim.verified` | the claim id | verifier, self_verified, pointer, expect, content_sha256, drift |
| `call.graded` | the call id | verdict (`right` or `wrong`) and evidence |

`--expect` stores `kind: substring` and matches a case-sensitive literal. `--expect-regex` stores `kind: regex`. Passing both is refused.

## How this differs

A forecast ledger scores forecasts. This one also holds a completion claim at CLAIMED until a separate verify step re-reads the evidence pointer and matches the content expected when the claim was filed.

A dataset evaluator grades model outputs on a fixed set of tasks. This ledger grades an agent's own forecasts and completion claims as those statements are made and resolved.

## Worked example

`examples/vellum-index/` is fictional: twelve calls, mixed grades, one landed claim, and one claim that is still CLAIMED because its pointer does not resolve. `uh audit` in that directory flags the stale claim and the ungraded call whose resolution date has passed.

## Honest limits

Verifier separation (`--by`) is a convention, not authentication, since anyone can type a different name.

The URL check is the only network-touching operation. File and ledger checks stay on the machine that runs the command. Audit does not fetch URLs.

Anyone who can rewrite both the ledger and the sidecar can still forge a consistent pair. The real protection is publishing `seq:sha256` from `uh head` somewhere else (a commit, a post) and checking it with `uh audit --head`. Publish again after appends. A rollback past the latest published head is caught, but anything appended after your last publication is only as safe as the local files.

Timestamps on ordinary commands come from the system clock. `uh demo` uses a fixed clock so its transcript does not change between runs. That clock is not a command-line switch.

The in-repo guard checks only the filesystem for a .git file or directory (so bare repos and GIT_DIR/GIT_WORK_TREE setups aren't detected), and the CI guard is a backstop rather than a guarantee: it catches calls-scorecard-shaped JSON outside the fixtures, so keep real ledgers outside the repo entirely.

A case study that runs this ledger on a real agent's work is planned. It is not in this release, and this repository does not invent one.

## Outside this version

A web interface, a hosted service, and a dataset runner are outside this version. The commands are `init`, `method-start`, `call`, `claim`, `verify`, `grade`, `scorecard`, `audit`, `head`, `import`, `render`, and `demo`.

## Tests

`.github/workflows/ci.yml` runs the pytest suite on push and on pull request, on Python 3.10, 3.11, and 3.12.

## License

MIT. Copyright (c) 2026 The Upper Hand Method contributors. See `LICENSE`.

Contributions that keep the runtime dependency set empty, and the wording neutral, fit this repository.
