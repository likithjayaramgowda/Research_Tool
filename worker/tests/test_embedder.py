import json
from collections.abc import Callable

import httpx2
import pytest

from litlens_worker.embedder import BATCH_SIZE, DIMENSIONS, EdgeEmbedder, EmbeddingError

Answer = Callable[[list[str]], httpx2.Response]


def good(texts: list[str]) -> httpx2.Response:
    vectors = [[float(len(t))] * DIMENSIONS for t in texts]
    return httpx2.Response(200, json={"model": "m", "embeddings": vectors})


def embedder(answer: Answer) -> tuple[EdgeEmbedder, list[int]]:
    sizes: list[int] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/functions/v1/embed"
        texts = json.loads(request.content)["input"]
        sizes.append(len(texts))
        return answer(texts)

    http = httpx2.Client(base_url="http://x", transport=httpx2.MockTransport(handle))
    return EdgeEmbedder(http, sleep=lambda _: None), sizes


def test_texts_go_in_batches_and_come_back_in_order() -> None:
    one, sizes = embedder(good)
    steps: list[float] = []
    model, vectors = one.embed([("a" * n) for n in range(1, 11)], steps.append)
    assert (model, BATCH_SIZE, sizes) == ("m", 4, [4, 4, 2])
    assert [v[0] for v in vectors] == [float(n) for n in range(1, 11)]
    assert steps == [0.4, 0.8, 1.0]
    assert [r[0] for r in one.requests] == [4, 4, 2]


def test_a_batch_over_the_cpu_limit_is_halved() -> None:
    def limited(texts: list[str]) -> httpx2.Response:
        return good(texts) if len(texts) <= 1 else httpx2.Response(546)

    one, sizes = embedder(limited)
    _, vectors = one.embed(["a", "bb", "ccc", "dddd"], lambda _: None)
    assert [v[0] for v in vectors] == [1, 2, 3, 4]
    assert sizes == [4, 2, 1, 1, 2, 1, 1]


def test_a_single_text_that_keeps_failing_gives_up() -> None:
    one, sizes = embedder(lambda _: httpx2.Response(503))
    with pytest.raises(EmbeddingError, match="503"):
        one.embed(["a"], lambda _: None)
    assert sizes == [1, 1, 1, 1]


def test_a_refusal_is_not_retried() -> None:
    one, sizes = embedder(lambda _: httpx2.Response(401))
    with pytest.raises(EmbeddingError, match="401"):
        one.embed(["a", "b"], lambda _: None)
    assert sizes == [2]


def test_a_dropped_connection_is_retried_then_reported() -> None:
    def drop(_: list[str]) -> httpx2.Response:
        raise httpx2.ConnectError("down")

    one, sizes = embedder(drop)
    with pytest.raises(EmbeddingError, match="ConnectError"):
        one.embed(["a"], lambda _: None)
    assert len(sizes) == 4


@pytest.mark.parametrize(
    "body",
    [
        {"model": "m", "embeddings": []},
        {"model": "m", "embeddings": [[1.0]]},
        {"embeddings": [[0.0] * DIMENSIONS]},
        [],
    ],
    ids=["too-few", "wrong-size", "no-model", "not-an-object"],
)
def test_a_wrong_reply_never_reaches_the_database(body: object) -> None:
    one, _ = embedder(lambda _: httpx2.Response(200, json=body))
    with pytest.raises(EmbeddingError):
        one.embed(["a"], lambda _: None)
