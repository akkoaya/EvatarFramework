import asyncio
from collections.abc import AsyncIterator

from evatar_framework.integrations.livekit.speech_text import (
    filter_spoken_text,
    sanitize_spoken_text,
)


def test_speech_filter_removes_reasoning_and_markdown() -> None:
    assert sanitize_spoken_text("你好 **世界** <think>private</think>。") == "你好 世界 。"


def test_speech_filter_normalizes_melo_lexicon_punctuation() -> None:
    assert sanitize_spoken_text("请说“你好”（现在）……") == '请说"你好"(现在)...'


def test_speech_filter_segments_stream_without_waiting_for_full_answer() -> None:
    async def chunks() -> AsyncIterator[str]:
        yield "第一句。第二"
        yield "句！"

    async def collect() -> list[str]:
        return [chunk async for chunk in filter_spoken_text(chunks())]

    assert asyncio.run(collect()) == ["第一句。", "第二句！"]


def test_speech_filter_does_not_emit_split_reasoning_blocks() -> None:
    async def chunks() -> AsyncIterator[str]:
        yield "先说。<thi"
        yield "nk>隐藏内容。"
        yield "继续隐藏</think>再说。"

    async def collect() -> list[str]:
        return [chunk async for chunk in filter_spoken_text(chunks())]

    assert asyncio.run(collect()) == ["先说。", "再说。"]
