"""Tests for the anti-slop ruff rule set and per-rule ratchet (issue #184).

The CI gate has two halves: a per-rule ratchet over the anti-slop rules selected
in `pyproject.toml` (gated by `guards/ruff_ratchet.py` + `guards/ruff_ratchet.json`),
and ruff's default rules checked with an explicit selection. The witness test runs
the real guard script against a throwaway repository to prove the ratchet bites.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RATCHET_SCRIPT = ROOT / "guards" / "ruff_ratchet.py"
RATCHET_JSON = ROOT / "guards" / "ruff_ratchet.json"
CI_YML = ROOT / ".github" / "workflows" / "ci.yml"

RUFF_PIN = "0.17.0"
SELECTED_RULES = [
    "BLE001",
    "C901",
    "PLR0912",
    "PLR0915",
    "PLW0603",
    "S105",
    "S106",
    "S110",
    "UP031",
    "UP032",
]
RUFF_DEV_DEP = "ruff>=0.17.0,<0.18"
ANTI_SLOP_CMD = "uv run --no-project python guards/ruff_ratchet.py"
DEFAULT_RULES_CMD = (
    "uv run --no-project --with ruff==0.17.0 ruff check --no-cache "
    "--select E4,E7,E9,F src tests"
)


def test_ci_workflow_uses_exactly_the_two_lint_commands() -> None:
    text = CI_YML.read_text(encoding="utf-8")
    run_lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith("run:")
    ]

    assert f"run: {ANTI_SLOP_CMD}" in run_lines
    assert f"run: {DEFAULT_RULES_CMD}" in run_lines
    assert "run: uv run ruff check src tests" not in run_lines
    assert [line for line in run_lines if "ruff" in line] == [
        f"run: {ANTI_SLOP_CMD}",
        f"run: {DEFAULT_RULES_CMD}",
    ]

    assert "- name: Lint (anti-slop ratchet)" in text
    assert "- name: Lint (ruff default rules)" in text
    # Install, Typecheck and Test steps stay unchanged.
    assert "run: uv sync" in run_lines
    assert "run: uv run mypy" in run_lines
    assert "run: uv run pytest tests/ --cov" in run_lines


def test_pyproject_selects_the_ten_rules_and_pins_ruff_dev_dependency() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert config["tool"]["ruff"]["target-version"] == "py312"
    assert config["tool"]["ruff"]["lint"]["select"] == SELECTED_RULES

    dev = config["dependency-groups"]["dev"]
    ruff_deps = [dep for dep in dev if dep.startswith("ruff")]
    assert ruff_deps == [RUFF_DEV_DEP]


def test_ratchet_json_pins_ruff_and_has_non_negative_integer_ceilings() -> None:
    raw = RATCHET_JSON.read_text(encoding="utf-8")
    data = json.loads(raw)

    assert sorted(data) == ["ruff", "rules"]
    assert data["ruff"] == RUFF_PIN
    assert sorted(data["rules"]) == sorted(SELECTED_RULES)
    for rule, ceiling in data["rules"].items():
        assert isinstance(ceiling, int) and not isinstance(ceiling, bool), rule
        assert ceiling >= 0, rule
    assert raw == json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _branchy_function(name: str, branches: int, offset: int = 0) -> str:
    """A function whose cyclomatic complexity is `branches + 1` (threshold 10)."""
    lines = [f"def {name}(value: int) -> int:", "    total = 0"]
    for i in range(branches):
        lines.append(f"    if value == {i + offset}:")
        lines.append(f"        total += {i + offset}")
    lines.append("    return total")
    return "\n".join(lines)


def _write_witness_repo(root: Path, functions: list[tuple[str, int, int]]) -> None:
    (root / "pyproject.toml").write_text(
        '[tool.ruff.lint]\nselect = ["C901"]\n', encoding="utf-8"
    )
    guards = root / "guards"
    guards.mkdir(exist_ok=True)
    (guards / "ruff_ratchet.json").write_text(
        json.dumps({"ruff": RUFF_PIN, "rules": {"C901": 1}}, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    body = "\n\n".join(
        _branchy_function(name, branches, offset)
        for name, branches, offset in functions
    )
    (root / "app.py").write_text(body + "\n", encoding="utf-8")


def _run_ratchet(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RATCHET_SCRIPT), "--root", str(root)],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def test_ratchet_witness_holds_ceiling_and_blocks_a_second_complex_function(
    tmp_path: Path,
) -> None:
    # One function over the complexity threshold, ceiling 1: at the ceiling, exit 0.
    _write_witness_repo(tmp_path, [("branchy", 11, 0)])
    at_ceiling = _run_ratchet(tmp_path)
    assert at_ceiling.returncode == 0, (at_ceiling.stdout, at_ceiling.stderr)
    assert "C901 1" in at_ceiling.stdout

    # Editing that function without adding a branch keeps the count at 1: still exit 0.
    _write_witness_repo(tmp_path, [("branchy_edited", 11, 1)])
    edited = _run_ratchet(tmp_path)
    assert edited.returncode == 0, (edited.stdout, edited.stderr)

    # A second complex function raises the count to 2: exit 1, naming C901.
    _write_witness_repo(tmp_path, [("branchy_edited", 11, 1), ("second", 11, 0)])
    over_ceiling = _run_ratchet(tmp_path)
    assert over_ceiling.returncode == 1, (over_ceiling.stdout, over_ceiling.stderr)
    assert "C901" in over_ceiling.stderr
