"""Evidence pointers.

A pointer is a file path, a file path with a line range (``path#L12-L18``),
a ledger event (``ledger:<id>``), or an http(s) URL. The expectation passed
with ``--expect`` is the content anchor. No other anchor syntax is accepted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_RANGE = re.compile(r"^L([1-9][0-9]*)-L([1-9][0-9]*)$")
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")


@dataclass(frozen=True)
class FilePointer:
    raw: str
    path: str
    start: int | None
    end: int | None


@dataclass(frozen=True)
class LedgerPointer:
    raw: str
    ref: str


@dataclass(frozen=True)
class UrlPointer:
    raw: str
    url: str


Pointer = FilePointer | LedgerPointer | UrlPointer


def parse_pointer(raw: str) -> Pointer:
    text = raw.strip()
    if text == "" or "\n" in text or "\r" in text:
        raise ValueError("evidence pointer is empty or contains a line break")
    if text.startswith("ledger:"):
        ref = text[len("ledger:") :].strip()
        if ref == "" or any(character.isspace() for character in ref):
            raise ValueError("ledger pointer needs an id: ledger:<id>")
        return LedgerPointer(raw=text, ref=ref)
    lowered = text.lower()
    if lowered.startswith("http://") or lowered.startswith("https://"):
        if text.startswith("http://") or text.startswith("https://"):
            return UrlPointer(raw=text, url=text)
        raise ValueError("URL scheme must be http or https in lowercase")
    if _SCHEME.match(text):
        raise ValueError(
            "unsupported pointer scheme; use a path, ledger:<id>, or an http(s) URL"
        )
    if "#" in text:
        path, anchor = text.split("#", 1)
        if path == "":
            raise ValueError("file pointer is missing a path")
        match = _RANGE.fullmatch(anchor)
        if match is None:
            raise ValueError("unsupported anchor; use path#L12-L18")
        start = int(match.group(1))
        end = int(match.group(2))
        if end < start:
            raise ValueError("line range end is before the start")
        return FilePointer(raw=text, path=path, start=start, end=end)
    return FilePointer(raw=text, path=text, start=None, end=None)
