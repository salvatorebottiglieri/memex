#!/usr/bin/env python3
"""ruff_ratchet — B-021's lintable directives, held by a per-rule ceiling.

A ratchet, not a linter: `pyproject.toml` names the rules ruff must check and the
files it must check them in, and `guards/ruff_ratchet.json` names the rules whose
count is *zero today* and may not rise. Every other selected rule is reported
with its count and does not block: the repo is not frozen on its historical debt,
it simply never gets worse on what it has adopted.

    python3 guards/ruff_ratchet.py [--root DIR] [--write]

`--write` lowers the ceilings to what the code measures. It never raises one: a
rise is a defect to fix, not a file to edit, and a ceiling above the measured
count is slack — slack is a ratchet that stops biting, so a stale ceiling fails
the gate too. The pre-push hook never writes: it fails and names this command.

Exit codes: 0 = every gated rule is exactly at its ceiling; 1 = one is not (a new
violation, or a ceiling left above reality); 2 = the check cannot answer (no pin,
a gated rule outside `select`, uv missing, ruff failed, `--write` asked to raise a
ceiling) — never 0.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

if sys.version_info < (3, 11):  # the same shape as guards/gate.py: a sentence, not a traceback
    print("ruff-ratchet: python >= 3.11 is required (tomllib)", file=sys.stderr)
    raise SystemExit(2)

import tomllib  # noqa: E402

RATCHET = Path("guards") / "ruff_ratchet.json"
PYPROJECT = Path("pyproject.toml")
OK, MISMATCH, CANNOT_ANSWER = 0, 1, 2
VERSION_RE = re.compile(r"\d+\.\d+\.\d+")


class RatchetError(Exception):
    """The ratchet cannot answer: no pin, a rule outside `select`, ruff not runnable."""


def ruff_select(root: Path) -> frozenset[str]:
    """The `[tool.ruff.lint] select` of `pyproject.toml`: the rules ruff is told to check.

    Read instead of repeated, because a rule the config does not select is a rule
    nothing counts, and a ratchet over nothing passes for ever.
    """
    path = root / PYPROJECT
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RatchetError(f"{path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise RatchetError(f"{path}: not valid TOML ({exc})") from exc
    select = config.get("tool", {}).get("ruff", {}).get("lint", {}).get("select")
    if not isinstance(select, list) or not select:
        raise RatchetError(f"{path}: no [tool.ruff.lint] select, so no rule is checked")
    return frozenset(select)


def load_ratchet(path: Path, select: frozenset[str]) -> dict:
    """The pin and the ceilings of `guards/ruff_ratchet.json`, validated against `select`.

    Every shape error is a raise, not a default: a typo in this file must not read
    as "no ceiling" and pass.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RatchetError(f"{path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise RatchetError(f"{path}: not valid JSON ({exc})") from exc
    if not isinstance(data, dict):
        raise RatchetError(f"{path}: the ratchet must be a JSON object")
    unknown = set(data) - {"ruff", "rules"}
    if unknown:
        raise RatchetError(f"{path}: unknown key(s) {sorted(unknown)}: allowed are ruff, rules")
    version = data.get("ruff")
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        raise RatchetError(f"{path}: `ruff` must be an exact version like 0.17.0, not {version!r}")
    rules = data.get("rules")
    if not isinstance(rules, dict) or not rules:
        raise RatchetError(f"{path}: `rules` must map at least one rule to its ceiling")
    for rule, ceiling in sorted(rules.items()):
        if isinstance(ceiling, bool) or not isinstance(ceiling, int) or ceiling < 0:
            raise RatchetError(f"{path}: {rule} has ceiling {ceiling!r}, not a non-negative integer")
        if rule not in select:
            raise RatchetError(
                f"{path}: {rule} is gated but [tool.ruff.lint] select does not check it: "
                "the ratchet would count nothing and pass"
            )
    return {"ruff": version, "rules": dict(rules)}


def run_ruff(root: Path, version: str, select: frozenset[str]) -> dict[str, int]:
    """Run the pinned ruff over the tree and count its findings per rule code.

    A finding whose code `select` does not name is an error, not a count: ruff
    reports a syntax error with `invalid-syntax` whatever the selection is, and
    that is `exit 2`, never a clean tree.
    """
    command = [
        "uv", "run", "--no-project", "--with", f"ruff=={version}",
        "ruff", "check", "--no-cache", "--output-format", "json", ".",
    ]
    try:
        done = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise RatchetError(f"cannot run uv: {exc}") from exc
    if done.returncode not in (0, 1):
        raise RatchetError(f"ruff exited {done.returncode}: {done.stderr.strip()[-400:]}")
    if not done.stdout.strip():
        raise RatchetError(
            f"ruff printed no JSON: {done.stderr.strip()[-400:] or 'no stderr either'}"
        )
    try:
        findings = json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        raise RatchetError(f"ruff printed no JSON: {done.stdout[:200]!r}") from exc
    counts: dict[str, int] = {}
    for finding in findings:
        code = finding.get("code") if isinstance(finding, dict) else None
        if not isinstance(code, str):
            raise RatchetError(f"ruff reported a finding without a rule code: {finding!r:.200}")
        if code not in select:
            raise RatchetError(f"ruff reported {code}, which [tool.ruff.lint] select does not name")
        counts[code] = counts.get(code, 0) + 1
    return counts


def compare(counts: dict[str, int], rules: dict[str, int]) -> list[str]:
    """One problem per gated rule whose count is not exactly its ceiling."""
    problems: list[str] = []
    for rule in sorted(rules):
        ceiling, count = rules[rule], counts.get(rule, 0)
        if count > ceiling:
            problems.append(f"{rule}: {count} findings, the ceiling is {ceiling} — a new violation")
        elif count < ceiling:
            problems.append(
                f"{rule}: {count} findings, the ceiling is {ceiling} — "
                "the ceiling is stale, run `guards/ruff_ratchet.py --write`"
            )
    return problems


def write_ratchet(path: Path, ratchet: dict) -> None:
    """Write the file back, sorted, so the diff of a lowered ceiling is one line."""
    text = json.dumps(ratchet, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")


def run(root: Path, write: bool) -> int:
    """Measure, then either lower the ceilings (--write) or judge them."""
    select = ruff_select(root)
    ratchet = load_ratchet(root / RATCHET, select)
    counts = run_ruff(root, ratchet["ruff"], select)
    if write:
        lower = {rule: counts.get(rule, 0) for rule in ratchet["rules"]}
        raised = sorted(rule for rule in lower if lower[rule] > ratchet["rules"][rule])
        if raised:
            raise RatchetError(
                f"--write never raises a ceiling: {', '.join(raised)} went up. "
                "Fix the violation, or take the rule out of the ratchet with a reason."
            )
        updated = {"ruff": ratchet["ruff"], "rules": lower}
        if updated != ratchet:
            write_ratchet(root / RATCHET, updated)
            print(f"ruff-ratchet: ceilings lowered to {lower}")
        return OK
    problems = compare(counts, ratchet["rules"])
    pending = {rule: n for rule, n in counts.items() if rule not in ratchet["rules"]}
    if pending:
        listed = ", ".join(f"{rule} {n}" for rule, n in sorted(pending.items()))
        print(f"ruff-ratchet: not gated yet: {listed}")
    if problems:
        for problem in problems:
            print(f"ruff-ratchet: {problem}", file=sys.stderr)
        return MISMATCH
    gated = ", ".join(f"{rule} {n}" for rule, n in sorted(ratchet["rules"].items()))
    print(f"ruff-ratchet: ok — ruff {ratchet['ruff']}, at the ceiling: {gated}")
    return OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="the per-rule ruff ratchet")
    parser.add_argument("--root", default=".", help="the repository root (default: .)")
    parser.add_argument("--write", action="store_true",
                        help="lower the gated ceilings to what the code measures")
    args = parser.parse_args(argv)
    try:
        return run(Path(args.root), args.write)
    except (RatchetError, OSError) as exc:
        print(f"ruff-ratchet: {exc}", file=sys.stderr)
        return CANNOT_ANSWER


if __name__ == "__main__":
    sys.exit(main())
