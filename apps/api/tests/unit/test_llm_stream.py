"""LLM 流式响应的 SSE 拼接（纯逻辑）：content 拼接、[DONE] 终止、坏行忽略。"""

from app.services.llm.openai_compatible import stream_content_lines


def sse(*chunks: str) -> list[str]:
    lines = []
    for chunk in chunks:
        lines.append("data: " + chunk)
    lines.append("data: [DONE]")
    return lines


def _delta(text: str | None) -> str:
    import json

    return json.dumps({"choices": [{"delta": {"content": text}}]}, ensure_ascii=False)


def test_stream_content_concatenates_deltas() -> None:
    lines = sse(_delta('{"scene'), _delta('_id": "s1"}'), _delta(None), _delta(""))
    assert stream_content_lines(lines) == '{"scene_id": "s1"}'


def test_stream_content_stops_at_done_marker() -> None:
    lines = sse(_delta("前半")) + ["data: [DONE]"] + sse(_delta("不应出现"))
    assert stream_content_lines(lines) == "前半"


def test_stream_content_ignores_bad_lines() -> None:
    lines = [
        "",
        ": keep-alive comment",
        "event: ping",
        "data: {not json}",
        "data: {}",
        "data: " + _delta("内容"),
    ]
    assert stream_content_lines(lines) == "内容"


def test_stream_content_without_any_content_is_empty() -> None:
    assert stream_content_lines(["data: [DONE]"]) == ""
