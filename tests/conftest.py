import sys
from io import StringIO
from pathlib import Path

import pytest

from upper_hand.cli import main

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def invoke(argv, stdin=None):
    stdout, stderr = StringIO(), StringIO()
    previous = sys.stdin
    if stdin is not None:
        sys.stdin = StringIO(stdin)
    from contextlib import redirect_stderr, redirect_stdout

    try:
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                code = main(argv)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
    finally:
        sys.stdin = previous
    return code, stdout.getvalue(), stderr.getvalue()
