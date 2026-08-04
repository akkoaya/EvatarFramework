"""Speech-safe text transforms for streamed LLM output."""
from __future__ import annotations

import re
from collections.abc import AsyncIterable, AsyncIterator

_REASONING = re.compile(r"<(?:think|analysis)>.*?</(?:think|analysis)>", re.IGNORECASE | re.DOTALL)
_REASONING_OPEN = re.compile(r"<(?:think|analysis)>", re.IGNORECASE)
_REASONING_CLOSE = re.compile(r"</(?:think|analysis)>", re.IGNORECASE)
_REASONING_TAGS = ("<think>", "</think>", "<analysis>", "</analysis>")
_MARKDOWN = re.compile(r"(```.*?```|`[^`]*`|\*\*|__|~~|#{1,6}\s*)", re.DOTALL)
_BOUNDARY = re.compile(r"(.+?[。！？!?；;\n]|.+?[.!?](?=\s|$))")
_ELLIPSIS = re.compile(r"\.{4,}")
_PUNCTUATION = str.maketrans(
    {
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "（": "(",
        "）": ")",
        "—": "-",
        "–": "-",
        "…": "...",
    }
)


def sanitize_spoken_text(text: str) -> str:
    """Remove reasoning blocks and formatting that should not be spoken."""
    text = _REASONING.sub("", text)
    text = _MARKDOWN.sub("", text)
    normalized = text.translate(_PUNCTUATION)
    normalized = _ELLIPSIS.sub("...", normalized)
    return " ".join(normalized.split())


async def filter_spoken_text(chunks: AsyncIterable[str]) -> AsyncIterator[str]:
    """Yield natural sentence chunks without waiting for the full LLM answer."""
    pending = ""
    reasoning = False
    tag_tail = ""
    async for chunk in chunks:
        if not chunk:
            continue
        text = tag_tail + chunk
        tag_tail = ""
        visible: list[str] = []
        cursor = 0
        while cursor < len(text):
            if reasoning:
                close = _REASONING_CLOSE.search(text, cursor)
                if close is None:
                    # Keep all content after an opening tag out of the speech
                    # stream until its closing tag arrives in a later chunk.
                    cursor = len(text)
                    break
                reasoning = False
                cursor = close.end()
                continue

            opening = _REASONING_OPEN.search(text, cursor)
            if opening is None:
                visible.append(text[cursor:])
                cursor = len(text)
                break
            visible.append(text[cursor : opening.start()])
            reasoning = True
            cursor = opening.end()

        visible_text = "".join(visible)
        if not reasoning:
            visible_text, tag_tail = _hold_incomplete_reasoning_tag(visible_text)
        pending += visible_text
        while True:
            match = _BOUNDARY.match(pending)
            if match is None:
                break
            sentence = sanitize_spoken_text(match.group(1))
            pending = pending[len(match.group(1)) :]
            if sentence:
                yield sentence
    tail = sanitize_spoken_text(pending)
    if tail:
        yield tail


def _hold_incomplete_reasoning_tag(text: str) -> tuple[str, str]:
    """Keep a split reasoning tag from leaking into spoken output."""

    lowered = text.lower()
    for start in range(max(0, len(text) - max(map(len, _REASONING_TAGS)) + 1), len(text)):
        suffix = lowered[start:]
        if any(tag.startswith(suffix) for tag in _REASONING_TAGS):
            return text[:start], text[start:]
    return text, ""
