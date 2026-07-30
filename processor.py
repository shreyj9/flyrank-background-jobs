from __future__ import annotations

import hashlib
import re
import time
from collections import Counter
from typing import Any

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "has", "he", "in", "is", "it", "its", "of", "on", "that", "the",
    "to", "was", "were", "will", "with", "you", "your",
}


def analyze_text(text: str, delay_seconds: float = 0.0) -> dict[str, Any]:
    """Perform a deterministic slow-operation stand-in for an external AI call."""
    if delay_seconds > 0:
        time.sleep(delay_seconds)

    words = re.findall(r"[A-Za-z0-9']+", text.lower())
    meaningful_words = [word for word in words if word not in STOP_WORDS]
    top_words = [
        {"word": word, "count": count}
        for word, count in Counter(meaningful_words).most_common(5)
    ]
    sentences = [part.strip() for part in re.split(r"[.!?]+", text) if part.strip()]

    return {
        "character_count": len(text),
        "word_count": len(words),
        "unique_word_count": len(set(words)),
        "sentence_count": len(sentences),
        "top_words": top_words,
        "preview": text[:120],
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
