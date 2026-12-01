"""FastAPI's docs and OpenAPI schema are off unless LITLENS_API_DOCS is exactly "1"."""

import pytest
from fastapi.testclient import TestClient

from app.main import DOCS_ENV, create_app, docs_enabled

# Where the docs live when on (under /api, the only part of the site routed to this service),
# and where FastAPI would put them by default.
ENABLED_PATHS = ["/api/docs", "/api/redoc", "/api/openapi.json"]
DEFAULT_PATHS = ["/docs", "/redoc", "/openapi.json"]


def client_for(environ: dict[str, str]) -> TestClient:
    return TestClient(create_app(environ))


# ── docs_enabled ─────────────────────────────────────────────────────────────────────────


def test_docs_are_on_only_for_exactly_one() -> None:
    assert docs_enabled({DOCS_ENV: "1"})


@pytest.mark.parametrize("value", ["", "0", "true", "TRUE", "yes", "on", " 1", "1 ", "11", "None"])
def test_every_other_value_leaves_docs_off(value: str) -> None:
    assert not docs_enabled({DOCS_ENV: value})


def test_unset_leaves_docs_off() -> None:
    assert not docs_enabled({})


# ── the app, with the variable unset and empty tested separately ─────────────────────────


@pytest.mark.parametrize("path", ENABLED_PATHS + DEFAULT_PATHS)
def test_with_the_variable_unset_no_docs_path_exists(path: str) -> None:
    assert client_for({}).get(path).status_code == 404


@pytest.mark.parametrize("path", ENABLED_PATHS + DEFAULT_PATHS)
def test_with_the_variable_empty_no_docs_path_exists(path: str) -> None:
    assert client_for({DOCS_ENV: ""}).get(path).status_code == 404


@pytest.mark.parametrize("value", ["0", "false", "true"])
@pytest.mark.parametrize("path", ENABLED_PATHS)
def test_a_wrong_looking_value_serves_no_docs_either(path: str, value: str) -> None:
    """ "0" and "false" must not turn docs on just because the variable is non-empty."""
    assert client_for({DOCS_ENV: value}).get(path).status_code == 404


@pytest.mark.parametrize("path", ENABLED_PATHS)
def test_with_the_variable_set_the_docs_are_served_under_api(path: str) -> None:
    assert client_for({DOCS_ENV: "1"}).get(path).status_code == 200


@pytest.mark.parametrize("path", DEFAULT_PATHS)
def test_even_when_on_the_default_root_paths_stay_404(path: str) -> None:
    assert client_for({DOCS_ENV: "1"}).get(path).status_code == 404


def test_the_schema_when_on_lists_the_routes() -> None:
    schema = client_for({DOCS_ENV: "1"}).get("/api/openapi.json").json()
    assert "/api/v1/health" in schema["paths"]


def test_the_routes_work_either_way() -> None:
    assert client_for({}).get("/api/v1/health").json() == {"status": "ok"}
    assert client_for({DOCS_ENV: "1"}).get("/api/v1/health").json() == {"status": "ok"}


def test_the_module_level_app_is_off_when_the_variable_is_not_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The app Vercel runs is built from the real environment: unset means no docs."""
    monkeypatch.delenv(DOCS_ENV, raising=False)
    import importlib

    import app.main as main

    reloaded = importlib.reload(main)
    try:
        assert TestClient(reloaded.app).get("/api/openapi.json").status_code == 404
    finally:
        importlib.reload(main)
