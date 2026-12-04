"""The worker's pipeline against local Supabase: real storage, queue, database and embed function.

    supabase start
    uv run pytest worker/integration

Unlike supabase/tests/isolation (which refuses to run where a service-role key is present), these
use the service-role key, because the worker does (D22). The key is read from `supabase status`,
kept in this process, and `local_target` refuses any host but this machine.
"""

from __future__ import annotations

import sys
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "supabase" / "tests" / "isolation"))

import ids  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from student import Student  # noqa: E402
from supa import Session, Settings, load_settings, sign_up_with_password  # noqa: E402

from app.main import app  # noqa: E402
from litlens_worker.build import build_pipeline  # noqa: E402
from litlens_worker.local import local_target  # noqa: E402
from litlens_worker.pdfium_parser import PdfiumParser  # noqa: E402
from litlens_worker.pipeline import Pipeline  # noqa: E402
from litlens_worker.store import SupabaseStore  # noqa: E402


@pytest.fixture(scope="session")
def target() -> tuple[str, str]:
    return local_target()


@pytest.fixture(scope="session")
def settings(target: tuple[str, str]) -> Settings:
    return load_settings({})


@pytest.fixture(scope="session")
def worker(target: tuple[str, str]) -> tuple[SupabaseStore, Pipeline]:
    """The real pipeline with the model-free parser, so CI can run it."""
    return build_pipeline(*target, (PdfiumParser(), None))


@pytest.fixture(scope="session")
def make_student(settings: Settings) -> Iterator[Callable[[], Student]]:
    patch = pytest.MonkeyPatch()
    patch.setenv("NEXT_PUBLIC_SUPABASE_URL", settings.url)
    patch.setenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", settings.anon_key)
    patch.delenv("WORKER_WAKE_URL", raising=False)
    made: list[Student] = []

    def make() -> Student:
        email = f"worker-{uuid.uuid4().hex[:12]}@litlens.test"
        session = Session(settings, sign_up_with_password(settings, email, ids.PASSWORD))
        made.append(Student(session, TestClient(app)))
        return made[-1]

    yield make
    # Leave nothing queued or stored behind.
    for student in made:
        for row in student.session.select("papers").rows:
            if str(row["storage_path"]).startswith(student.session.user_id):
                student.delete(str(row["id"]))
        student.session.close()
    patch.undo()


@pytest.fixture(scope="module")
def student(make_student: Callable[[], Student]) -> Student:
    return make_student()
