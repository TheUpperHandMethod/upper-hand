import ast
import sys
from pathlib import Path

from upper_hand import DESCRIPTION

from tests.conftest import ROOT, invoke


def test_demo_is_deterministic_and_leaves_the_directory_alone(workspace):
    invoke(["init"])
    before = Path("ledger.jsonl").read_bytes()
    code_a, out_a, err_a = invoke(["demo"])
    code_b, out_b, err_b = invoke(["demo"])
    assert code_a == 0, err_a
    assert code_b == 0, err_b
    assert err_a == ""
    assert out_a == out_b
    assert Path("ledger.jsonl").read_bytes() == before
    assert "remains CLAIMED" in out_a
    assert "landed claim-1 (verified by sable)" in out_a
    assert "SELF-VERIFIED" not in out_a
    assert "forward rate: 0.500 (1/2)" in out_a
    assert "all-time rate: 0.333 (1/3)" in out_a
    assert "brier: 0.1675" in out_a
    assert "method start: 2026-06-01" in out_a
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert out_a in readme


def test_runtime_imports_are_stdlib():
    allowed = set(sys.stdlib_module_names) | {"upper_hand"}
    for path in (ROOT / "src" / "upper_hand").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                names = [(node.module or "").split(".")[0]]
            else:
                continue
            for name in names:
                assert name in allowed, (path.name, name)


def test_description_is_the_one_line_sentence():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert DESCRIPTION in pyproject
    assert readme.startswith(DESCRIPTION + "\n")


def test_language_stays_neutral():
    banned = [
        r"\bfree\b",
        r"\bcredits\b",
        r"\bupgrade\b",
        r"\bbest\b",
        r"\bfirst\b",
        "api" + " key",
        "fr" + "ee-tier",
        r"\bpricing\b",
        r"\baccess\b",
    ]
    import re

    patterns = [re.compile(item, re.IGNORECASE) for item in banned]
    roots = [ROOT / "src", ROOT / "tests", ROOT / "examples", ROOT / ".github", ROOT]
    files = []
    for root in roots:
        if root == ROOT:
            files.extend(root.glob("*.md"))
            files.extend(root.glob("*.toml"))
            continue
        if not root.exists():
            continue
        files.extend(root.rglob("*"))
    for path in files:
        if not path.is_file():
            continue
        if path.suffix.lower() not in {".py", ".md", ".toml", ".yml", ".yaml", ".txt"}:
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in patterns:
            match = pattern.search(text)
            assert match is None, f"{path}: {match.group(0)}"
