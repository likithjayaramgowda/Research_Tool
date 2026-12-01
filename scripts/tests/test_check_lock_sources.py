"""The lock-source check: it passes on the real repo and fails on every way to break it."""

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import check_lock_sources as check

REPO = Path(__file__).resolve().parents[2]
MEMBERS = {"litlens", "litlens-api", "litlens-core", "litlens-worker"}

GOOD_LOCK: dict[str, Any] = {
    "manifest": {"members": sorted(MEMBERS)},
    "package": [
        {"name": "litlens", "source": {"virtual": "."}},
        {
            "name": "litlens-api",
            "source": {"editable": "api"},
            "metadata": {
                "requires-dist": [
                    {"name": "fastapi", "specifier": ">=0.115"},
                    {"name": "litlens-core", "editable": "packages/core"},
                ]
            },
        },
        {"name": "litlens-core", "source": {"editable": "packages/core"}},
        {
            "name": "litlens-worker",
            "source": {"editable": "worker"},
            "metadata": {"requires-dist": [{"name": "litlens-core", "editable": "packages/core"}]},
        },
        {"name": "fastapi", "source": {"registry": "https://pypi.org/simple"}},
    ],
}


def mutated(**changes: Any) -> dict[str, Any]:
    return {**GOOD_LOCK, **changes}


def with_package(name: str, **fields: Any) -> dict[str, Any]:
    packages = [{**p, **fields} if p["name"] == name else p for p in GOOD_LOCK["package"]]
    return mutated(package=packages)


# ── lock_problems on small in-memory locks ──────────────────────────────────────────────────


def test_a_good_lock_has_no_problems() -> None:
    assert check.lock_problems(GOOD_LOCK, MEMBERS) == []


@pytest.mark.parametrize(
    "source",
    [
        {"registry": "https://pypi.org/simple"},
        {"git": "https://example.com/x.git"},
        {"url": "https://example.com/x.whl"},
    ],
)
def test_a_member_locked_from_anywhere_but_the_workspace_is_flagged(source: dict[str, str]) -> None:
    problems = check.lock_problems(with_package("litlens-core", source=source), MEMBERS)
    assert any(p.startswith("litlens-core: locked from a") for p in problems), problems


def test_a_member_with_no_source_is_flagged() -> None:
    problems = check.lock_problems(with_package("litlens-core", source=None), MEMBERS)
    assert any("litlens-core: locked from a 'none' source" in p for p in problems), problems


def test_depending_on_a_member_by_version_is_flagged() -> None:
    """The sign that `workspace = true` was dropped from [tool.uv.sources]."""
    requires = [{"name": "litlens-core", "specifier": ">=0.1"}]
    problems = check.lock_problems(
        with_package("litlens-api", metadata={"requires-dist": requires}), MEMBERS
    )
    assert any(
        "litlens-api: depends on workspace package litlens-core by version" in p for p in problems
    )


def test_a_member_missing_from_the_lock_is_flagged() -> None:
    packages = [p for p in GOOD_LOCK["package"] if p["name"] != "litlens-core"]
    problems = check.lock_problems(mutated(package=packages), MEMBERS)
    assert "litlens-core: a workspace member that is not in uv.lock" in problems


@pytest.mark.parametrize(
    "listed", [["litlens", "litlens-api", "litlens-worker"], sorted(MEMBERS | {"extra"}), []]
)
def test_a_manifest_that_disagrees_with_the_workspace_is_flagged(listed: list[str]) -> None:
    problems = check.lock_problems(mutated(manifest={"members": listed}), MEMBERS)
    assert any("differs from the workspace" in p for p in problems), problems


def test_a_lock_with_no_manifest_is_flagged() -> None:
    lock = {k: v for k, v in GOOD_LOCK.items() if k != "manifest"}
    assert any("differs from the workspace" in p for p in check.lock_problems(lock, MEMBERS))


def test_an_ordinary_package_may_come_from_a_registry() -> None:
    """Only workspace members are held to this; fastapi comes from PyPI as it should."""
    assert check.lock_problems(GOOD_LOCK, MEMBERS) == []


# ── the real repository ─────────────────────────────────────────────────────────────────────


def test_workspace_members_are_read_from_the_real_pyproject_files() -> None:
    assert check.workspace_members(REPO) == MEMBERS


def test_the_real_lock_passes() -> None:
    assert check.check(REPO) == []


def _scratch_copy(tmp_path: Path) -> Path:
    """A copy of just what the check reads: the lock and the pyproject files."""
    for relative in ["pyproject.toml", "uv.lock", "api/pyproject.toml", "worker/pyproject.toml"]:
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / relative, tmp_path / relative)
    (tmp_path / "packages/core").mkdir(parents=True)
    shutil.copy(REPO / "packages/core/pyproject.toml", tmp_path / "packages/core/pyproject.toml")
    return tmp_path


def _run(root: Path) -> subprocess.CompletedProcess[str]:
    script = REPO / "scripts" / "check_lock_sources.py"
    return subprocess.run(
        [sys.executable, str(script), "--root", str(root)], capture_output=True, text=True
    )


def test_the_script_passes_on_a_clean_scratch_copy(tmp_path: Path) -> None:
    run = _run(_scratch_copy(tmp_path))
    assert run.returncode == 0, run.stdout
    assert run.stdout.startswith("ok:")


def test_the_script_fails_when_core_is_switched_to_the_registry(tmp_path: Path) -> None:
    """The mutation the slice asks for: core's source changed to the registry, in a scratch copy."""
    root = _scratch_copy(tmp_path)
    lock = root / "uv.lock"
    text = lock.read_text()
    editable = 'source = { editable = "packages/core" }'
    assert text.count(editable) == 1
    lock.write_text(text.replace(editable, 'source = { registry = "https://pypi.org/simple" }'))
    run = _run(root)
    assert run.returncode == 1
    assert "litlens-core: locked from a 'registry' source" in run.stdout


def test_the_script_fails_when_a_dependency_loses_its_workspace_source(tmp_path: Path) -> None:
    root = _scratch_copy(tmp_path)
    lock = root / "uv.lock"
    text = lock.read_text()
    path_form = '{ name = "litlens-core", editable = "packages/core" }'
    assert text.count(path_form) == 2  # the API and the worker
    lock.write_text(text.replace(path_form, '{ name = "litlens-core", specifier = ">=0.1" }'))
    run = _run(root)
    assert run.returncode == 1
    assert "depends on workspace package litlens-core by version" in run.stdout
