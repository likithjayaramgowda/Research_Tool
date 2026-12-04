from litlens_worker.tokens import TOKENIZER_FILE, count_tokens, tokenizer


def test_it_is_gte_smalls_wordpiece_tokenizer() -> None:
    assert TOKENIZER_FILE.name == "gte-small-tokenizer.json"
    assert tokenizer().get_vocab_size() == 30522
    assert tokenizer().encode(
        "Retrieval augmented generation.", add_special_tokens=False
    ).tokens == [
        "retrieval",
        "augmented",
        "generation",
        ".",
    ]


def test_the_files_own_truncation_to_128_is_switched_off() -> None:
    assert count_tokens("word " * 1000) == 1000
    assert count_tokens("one") == 1  # and no padding up to 128
    assert count_tokens("") == 0
