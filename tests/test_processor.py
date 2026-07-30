from processor import analyze_text


def test_analysis_returns_structured_result() -> None:
    result = analyze_text("Jobs should answer fast. Workers do slow work.")

    assert result["word_count"] == 8
    assert result["sentence_count"] == 2
    assert len(result["sha256"]) == 64
    assert result["top_words"][0]["word"] in {"jobs", "should", "answer", "fast", "workers", "do", "slow", "work"}


def test_analysis_is_idempotent() -> None:
    text = "The same input should produce the same output."
    assert analyze_text(text) == analyze_text(text)
