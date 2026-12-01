"""CI check: workspace packages come from the workspace, never from a package index.

Why: the Vercel build installs the API from `uv.lock`. If `litlens-core` were ever resolved from
PyPI instead of `packages/core`, the build would either fail or, worse, install whatever someone
else had published under that name (dependency confusion). Rather than register our names on
PyPI, we make that impossible to do by accident: this check fails the build when

  * a workspace member's own lock entry has a source other than `editable` / `virtual`
    (for example `registry`, `git` or `url`),
  * a package depends on a workspace member through a version `specifier` (the sign that
    `workspace = true` was dropped from `[tool.uv.sources]`) instead of a path,
  * the lock's `[manifest] members` list and the workspace's real members disagree, or
  * a workspace member is missing from the lock.

CI also installs with `uv sync --locked`, which fails when the lock and the `pyproject.toml`
files disagree, so uv never silently re-resolves.

Usage: python scripts/check_lock_sources.py [--root DIR]    (exit 1 and a list when it fails)
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

Toml = Mapping[str, Any]

# Sources that mean "this repository's own files".
LOCAL_SOURCES = frozenset({"editable", "virtual"})


def _as_list(value: object) -> list[Toml]:
    """A TOML array of tables as a list, or an empty list for anything else."""
    return cast(list[Toml], value) if isinstance(value, list) else []


def _table(value: object) -> Toml:
    """A TOML table as a mapping, or an empty one for anything else."""
    return cast(Toml, value) if isinstance(value, dict) else {}


def workspace_members(root: Path) -> set[str]:
    """Package names of the root project and every uv workspace member."""
    root_project = tomllib.loads((root / "pyproject.toml").read_text())
    names = {str(root_project["project"]["name"])}
    patterns = root_project.get("tool", {}).get("uv", {}).get("workspace", {}).get("members", [])
    for pattern in patterns:
        for directory in sorted(root.glob(str(pattern))):
            project_file = directory / "pyproject.toml"
            if project_file.is_file():
                names.add(str(tomllib.loads(project_file.read_text())["project"]["name"]))
    return names


def lock_problems(lock: Toml, members: set[str]) -> list[str]:
    """Everything in the lock that lets a workspace package come from somewhere else."""
    problems: list[str] = []
    packages = _as_list(lock.get("package"))

    seen: set[str] = set()
    for package in packages:
        name = str(package.get("name"))
        if name in members:
            seen.add(name)
            kind = next(iter(_table(package.get("source"))), "none")
            if kind not in LOCAL_SOURCES:
                problems.append(f"{name}: locked from a '{kind}' source, not the workspace")
        # How each package refers to a workspace member: by path, never by version.
        requires = _as_list(_table(package.get("metadata")).get("requires-dist"))
        for requirement in requires:
            target = str(requirement.get("name"))
            if target in members and "specifier" in requirement:
                problems.append(
                    f"{name}: depends on workspace package {target} by version "
                    f"('{requirement['specifier']}'), so uv may fetch it from an index"
                )

    for missing in sorted(members - seen):
        problems.append(f"{missing}: a workspace member that is not in uv.lock")

    listed = {
        str(name) for name in cast(list[Any], _table(lock.get("manifest")).get("members", []))
    }
    if listed != members:
        problems.append(
            f"uv.lock's workspace member list {sorted(listed)} differs from the workspace "
            f"{sorted(members)}"
        )
    return problems


def check(root: Path) -> list[str]:
    """Run the check against a repository checkout and return the problems found."""
    lock = tomllib.loads((root / "uv.lock").read_text())
    return lock_problems(lock, workspace_members(root))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    problems = check(parser.parse_args(argv).root)
    if problems:
        print("FAIL: workspace packages must come from the workspace, not an index:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("ok: uv.lock records every workspace member as a local path, never a registry")
    return 0


if __name__ == "__main__":
    sys.exit(main())
