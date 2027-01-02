"""视觉自检回路的单元测试：评审 → 修改 → 复评，以及评审静帧的渲染。"""

import copy
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.schemas.scene import validate_scene
from app.services import render as render_service
from app.services.director import Director, StillFrame, _parse_critique
from app.services.llm import LLMParseError, _user_content
from app.services.llm.mock import MockLLMClient, build_mock_scene
from app.services.llm.openai_compatible import OpenAICompatibleClient
from app.services.projects import _final_visible_frame, _render_critique_frames

SHOT = {
    "shot_id": "shot_1",
    "shot_title": "梯度下降",
    "narration": "沿负梯度方向更新参数",
    "visual": "公式 + 曲线",
    "duration": 8,
}

MOCK_SHOT = {
    "id": SHOT["shot_id"],
    "title": SHOT["shot_title"],
    "narration": SHOT["narration"],
    "visual": SHOT["visual"],
    "duration": SHOT["duration"],
}


def _scene() -> dict:
    validation = validate_scene(build_mock_scene(MOCK_SHOT, 0))
    assert validation.success, validation.issue_lines()
    return validation.scene


def _issue(severity: str = "major", text: str = "说明文字压在曲线上") -> dict:
    return {
        "severity": severity,
        "category": "readability",
        "element_id": "caption",
        "problem": text,
        "suggestion": "下移 40px",
    }


class ScriptedLLM:
    """按脚本依次返回评审结果；edit 任务给场景标题打上版本号，invalid 模式则输出不合法的场景。"""

    provider = "scripted"

    def __init__(
        self, critiques: list[dict], *, edit: str = "bump", invalid_edits: int = 0
    ) -> None:
        self.critiques = list(critiques)
        self.edit_mode = edit
        self.invalid_edits = invalid_edits
        self.edits = 0
        self.calls: list[dict] = []

    async def complete_json(self, *, task, system, payload, temperature=0.4, images=None) -> dict:
        self.calls.append({"task": task, "payload": payload, "images": images, "system": system})
        if task == "critique":
            return self.critiques.pop(0)
        assert task == "edit"
        if self.edit_mode == "invalid" or self.invalid_edits > 0:
            self.invalid_edits = max(0, self.invalid_edits - 1)
            return {"elements": []}
        self.edits += 1
        scene = copy.deepcopy(payload["scene"])
        scene["title"] = f"{scene['title']} v{self.edits}"
        return scene


def _renderer(log: list[str]):
    async def render(scene: dict) -> list[StillFrame]:
        log.append(scene["title"])
        return [StillFrame(time=2.8, png=b"png-a"), StillFrame(time=7.97, png=b"png-b")]

    return render


def _director(llm, *, threshold: int = 90, rounds: int = 2) -> Director:
    director = Director(llm)
    director.settings = director.settings.model_copy(
        update={"refine_score_threshold": threshold, "refine_max_rounds": rounds}
    )
    return director


async def _refine(director: Director, scene: dict, log: list[str], **kwargs):
    return await director.refine_scene(scene=scene, render_frames=_renderer(log), **SHOT, **kwargs)


# ---------------------------------------------------------------------------
# 评审输出解析与图片消息
# ---------------------------------------------------------------------------


def test_parse_critique_normalizes_score_and_issues() -> None:
    critique = _parse_critique(
        {
            "score": "88.4",
            "verdict": "整体合格",
            "issues": [
                _issue("minor", "留白略多"),
                _issue("MAJOR", "文字被截断"),
                {"severity": "major", "problem": "   "},
                "not-a-dict",
                _issue("weird", "对比度不足"),
            ],
        }
    )
    assert critique.score == 88
    assert critique.verdict == "整体合格"
    # 结构不完整的条目被丢弃，未知 severity 归为 minor，major 排在前面
    assert [(issue["severity"], issue["problem"]) for issue in critique.issues] == [
        ("major", "文字被截断"),
        ("minor", "留白略多"),
        ("minor", "对比度不足"),
    ]


def test_parse_critique_clamps_score_and_requires_it() -> None:
    assert _parse_critique({"score": 150, "issues": []}).score == 100
    assert _parse_critique({"score": -3, "issues": []}).score == 0
    with pytest.raises(LLMParseError):
        _parse_critique({"verdict": "没有分数"})


def test_user_content_attaches_images_in_order() -> None:
    assert isinstance(_user_content({"a": 1}, None), str)
    parts = _user_content({"a": 1}, [b"png-a", b"png-b"])
    assert parts[0]["type"] == "text"
    assert [part["image_url"]["url"] for part in parts[1:]] == [
        "data:image/png;base64,cG5nLWE=",
        "data:image/png;base64,cG5nLWI=",
    ]


async def test_openai_client_switches_to_vision_model_only_for_image_requests(monkeypatch) -> None:
    client = OpenAICompatibleClient(
        base_url="http://llm", api_key="k", model="text-model", vision_model="vision-model"
    )
    bodies = []

    async def fake_post_stream(body):
        bodies.append(body)
        return '{"ok": true}'

    monkeypatch.setattr(client, "_post_stream", fake_post_stream)
    await client.complete_json(task="edit", system="s", payload={"a": 1})
    await client.complete_json(task="critique", system="s", payload={"a": 1}, images=[b"png"])
    assert [body["model"] for body in bodies] == ["text-model", "vision-model"]
    assert all(body["stream"] is True for body in bodies), "请求走流式（生成再久不会整体超时）"
    assert isinstance(bodies[0]["messages"][1]["content"], str)
    assert bodies[1]["messages"][1]["content"][1]["type"] == "image_url"


# ---------------------------------------------------------------------------
# 回路
# ---------------------------------------------------------------------------


async def test_refine_stops_immediately_when_scene_meets_threshold() -> None:
    llm = ScriptedLLM([{"score": 92, "verdict": "可直接发布", "issues": []}])
    log: list[str] = []
    result = await _refine(_director(llm), _scene(), log)

    assert not result.changed
    assert result.initial_score == result.final_score == 92
    assert [(r.applied, r.note) for r in result.rounds] == [(False, "画面已达标，无需修改")]
    assert [call["task"] for call in llm.calls] == ["critique"]
    assert len(log) == 1


async def test_refine_applies_edits_and_keeps_the_best_version() -> None:
    llm = ScriptedLLM(
        [
            {"score": 60, "verdict": "v0", "issues": [_issue(), _issue("minor", "留白略多")]},
            {"score": 88, "verdict": "v1", "issues": [_issue("minor", "留白略多")]},
            {"score": 70, "verdict": "v2", "issues": [_issue("minor", "字重偏轻")]},
        ]
    )
    log: list[str] = []
    scene = _scene()
    result = await _refine(_director(llm), scene, log)

    # 第二轮修改后反而降分：保留评分最高的第一轮结果
    assert result.changed
    assert result.scene["title"].endswith(" v1")
    assert (result.initial_score, result.final_score) == (60, 88)
    assert result.verdict == "v1"
    assert [issue["problem"] for issue in result.remaining_issues] == ["留白略多"]
    assert [(r.index, r.score_before, r.applied) for r in result.rounds] == [
        (1, 60, True),
        (2, 88, True),
    ]
    assert len(result.rounds[0].issues) == 2
    assert validate_scene(result.scene).success
    # 每个版本各渲染一次：原场景 + 两轮候选
    assert len(log) == 3
    assert "未超过此前的 88 分" in result.rounds[1].note


async def test_refine_continues_from_the_best_version_after_a_regression() -> None:
    llm = ScriptedLLM(
        [
            {"score": 60, "verdict": "v0", "issues": [_issue()]},
            {"score": 88, "verdict": "v1", "issues": [_issue("minor", "留白略多")]},
            {"score": 70, "verdict": "v2", "issues": [_issue()]},
            {"score": 95, "verdict": "v3", "issues": []},
        ]
    )
    base = _scene()["title"]
    result = await _refine(_director(llm, rounds=3), _scene(), [])

    # 第 2 轮降分后不在 70 分的候选上接着改：第 3 轮从 88 分的最佳版本继续，最终达标
    assert (result.initial_score, result.final_score) == (60, 95)
    assert result.scene["title"] == f"{base} v1 v3"
    edit_titles = [
        call["payload"]["scene"]["title"] for call in llm.calls if call["task"] == "edit"
    ]
    assert edit_titles == [base, f"{base} v1", f"{base} v1"]
    assert [(r.index, r.applied) for r in result.rounds] == [(1, True), (2, True), (3, True)]
    assert "未超过此前的 88 分" in result.rounds[1].note


async def test_refine_sends_frames_and_locks_to_the_model() -> None:
    llm = ScriptedLLM(
        [{"score": 60, "verdict": "v0", "issues": [_issue()]}, {"score": 95, "verdict": "v1"}]
    )
    log: list[str] = []
    await _refine(_director(llm), _scene(), log, locked_elements=["title"])

    critique, edit, recritique = llm.calls
    assert critique["images"] == [b"png-a", b"png-b"]
    assert [frame["time"] for frame in critique["payload"]["frames"]] == [2.8, 7.97]
    assert edit["payload"]["locked_elements"] == ["title"]
    assert edit["images"] == [b"png-a", b"png-b"]
    assert "文字压在曲线上" in edit["payload"]["instruction"]
    assert "下移 40px" in edit["payload"]["instruction"]
    assert recritique["payload"]["scene"]["title"].endswith(" v1")


async def test_refine_keeps_original_when_edit_does_not_raise_the_score() -> None:
    llm = ScriptedLLM(
        [
            {"score": 60, "verdict": "v0", "issues": [_issue()]},
            {"score": 60, "verdict": "v1"},
            {"score": 60, "verdict": "v2"},
        ]
    )
    scene = _scene()
    result = await _refine(_director(llm), scene, [])

    # 同分视为噪声：改了但不保留，调用方据此不写版本记录
    assert [r.applied for r in result.rounds] == [True, True]
    assert not result.changed
    assert result.scene is scene
    assert result.final_score == 60
    # 两轮都没超过原场景，所以第二轮仍从原场景而不是上一轮的候选出发
    edit_titles = [
        call["payload"]["scene"]["title"] for call in llm.calls if call["task"] == "edit"
    ]
    assert edit_titles == [scene["title"], scene["title"]]
    assert "本轮修改不保留" in result.rounds[0].note


async def test_refine_stops_when_low_score_has_no_actionable_issue() -> None:
    llm = ScriptedLLM([{"score": 70, "verdict": "说不上来", "issues": []}])
    result = await _refine(_director(llm), _scene(), [])

    assert not result.changed
    assert len(result.rounds) == 1 and not result.rounds[0].applied
    assert [call["task"] for call in llm.calls] == ["critique"]


async def test_refine_keeps_original_when_edit_fails_validation() -> None:
    llm = ScriptedLLM([{"score": 60, "verdict": "v0", "issues": [_issue()]}], edit="invalid")
    log: list[str] = []
    result = await _refine(_director(llm), _scene(), log)

    assert not result.changed
    assert len(result.rounds) == 1 and not result.rounds[0].applied
    assert "校验" in result.rounds[0].note
    # 修改被丢弃，不再为它渲染静帧
    assert len(log) == 1


async def test_refine_rejects_candidate_blocked_by_accept_hook() -> None:
    llm = ScriptedLLM([{"score": 60, "verdict": "v0", "issues": [_issue()]}])
    log: list[str] = []

    def accept(candidate: dict) -> dict:
        raise ValueError("修改与锁定的元素冲突")

    result = await _refine(_director(llm), _scene(), log, accept=accept)

    assert not result.changed
    assert not result.rounds[0].applied
    assert "锁定" in result.rounds[0].note
    assert len(log) == 1


async def test_refine_respects_max_rounds() -> None:
    llm = ScriptedLLM([{"score": 60, "verdict": f"v{i}", "issues": [_issue()]} for i in range(4)])
    result = await _refine(_director(llm, rounds=3), _scene(), [])

    assert len(result.rounds) == 3 and all(r.applied for r in result.rounds)
    assert result.final_score == 60 and not result.changed


async def test_mock_director_converges_without_api_key() -> None:
    log: list[str] = []
    result = await _refine(Director(MockLLMClient()), _scene(), log)

    assert result.changed
    assert (result.initial_score, result.final_score) == (64, 91)
    assert [r.applied for r in result.rounds] == [True, False]
    assert validate_scene(result.scene).success


# ---------------------------------------------------------------------------
# 进度事件（长任务上报）：每步开始 / 结束、修改步重试、采纳快照
# ---------------------------------------------------------------------------


def _collect_events(director: Director, scene: dict, **kwargs):
    events: list = []

    async def run():
        return await director.refine_scene(
            scene=scene, render_frames=_renderer([]), **SHOT, on_event=events.append, **kwargs
        )

    return events, run


async def test_refine_events_follow_step_sequence_with_adopted_snapshots() -> None:
    llm = ScriptedLLM(
        [
            {"score": 60, "verdict": "v0", "issues": [_issue()]},
            {"score": 88, "verdict": "v1", "issues": [_issue("minor", "留白略多")]},
            {"score": 95, "verdict": "v2", "issues": []},
        ]
    )
    events, run = _collect_events(_director(llm, rounds=2), _scene())
    result = await run()

    assert [(e.kind, e.step, e.step_kind, e.round) for e in events if e.kind == "step_start"] == [
        ("step_start", 0, "initial_review", 0),
        ("step_start", 1, "revise", 1),
        ("step_start", 2, "recheck", 1),
        ("step_start", 3, "revise", 2),
        ("step_start", 4, "recheck", 2),
    ]
    ends = [(e.step, e.status, e.score, e.attempts) for e in events if e.kind == "step_end"]
    assert ends == [
        (0, "ok", 60, 0),  # 评审步带 score
        (1, "ok", None, 1),  # 修改步带 attempts
        (2, "ok", 88, 0),
        (3, "ok", None, 1),
        (4, "ok", 95, 0),
    ]
    # 每次复评超过最佳版本都发 adopted 快照：补写用的完整版本信息
    adopted = [e for e in events if e.kind == "adopted"]
    assert [e.round for e in adopted] == [1, 2]
    assert [(e.candidate["score"], e.candidate["initial_score"]) for e in adopted] == [
        (88, 60),
        (95, 60),
    ]
    assert adopted[0].candidate["rounds"][0].applied is True  # 快照带 RefineRound 对象
    assert adopted[0].candidate["scene"]["title"].endswith(" v1")
    assert result.final_score == 95 and result.changed


async def test_refine_events_stop_after_initial_threshold_with_no_adoption() -> None:
    llm = ScriptedLLM([{"score": 92, "verdict": "达标", "issues": []}])
    events, run = _collect_events(_director(llm), _scene())
    result = await run()

    assert [(e.kind, e.step) for e in events] == [("step_start", 0), ("step_end", 0)]
    assert events[1].score == 92
    assert not result.changed


async def test_refine_events_report_validation_retries_and_error_end() -> None:
    llm = ScriptedLLM(
        [
            {"score": 60, "verdict": "v0", "issues": [_issue()]},
            {"score": 90, "verdict": "v1", "issues": []},
        ],
        invalid_edits=1,
    )
    events, run = _collect_events(_director(llm), _scene())
    result = await run()

    attempts = [e.attempts for e in events if e.kind == "attempt"]
    assert attempts == [1]  # 第 1 次校验失败即将重试（最后一次失败不回调）
    revise_end = next(e for e in events if e.kind == "step_end" and e.step == 1)
    assert (revise_end.status, revise_end.attempts) == ("ok", 2)  # 第 2 次通过
    assert result.changed and result.final_score == 90


async def test_refine_events_mark_failing_revise_step_as_error() -> None:
    llm = ScriptedLLM([{"score": 60, "verdict": "v0", "issues": [_issue()]}], edit="invalid")
    events, run = _collect_events(_director(llm), _scene())
    result = await run()

    assert [(e.step, e.status, e.score, e.attempts) for e in events if e.kind == "step_end"] == [
        (0, "ok", 60, 0),
        (1, "error", None, 3),  # 3 次校验全失败：修改步 error，复评步不再开始
    ]
    assert not any(e.step == 2 for e in events)
    assert not result.changed


async def test_refine_events_mark_rejected_revise_step_as_error() -> None:
    llm = ScriptedLLM([{"score": 60, "verdict": "v0", "issues": [_issue()]}])

    def reject(candidate: dict) -> dict:
        raise ValueError("修改与锁定的元素冲突")

    events, run = _collect_events(_director(llm), _scene(), accept=reject)
    result = await run()

    end = next(e for e in events if e.kind == "step_end" and e.step == 1)
    assert (end.status, end.attempts) == ("error", 1)
    assert not any(e.kind == "adopted" for e in events)
    assert not result.changed


# ---------------------------------------------------------------------------
# 评审静帧
# ---------------------------------------------------------------------------


def test_still_frame_count_matches_composition_duration() -> None:
    assert render_service.still_frame_count({"duration": 8}) == 240
    assert render_service.still_frame_count({"duration": 8.3}) == 250
    assert render_service.still_frame_count({}) == 1


def test_render_still_clamps_frame_into_composition(monkeypatch, tmp_path) -> None:
    commands: list[list[str]] = []

    def fake_run(command, **kwargs):
        commands.append(command)
        Path(command[6]).write_bytes(b"png")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(render_service, "ensure_bundle", lambda: Path("/bundle"))
    monkeypatch.setattr(render_service, "renders_root", lambda: tmp_path)
    monkeypatch.setattr(render_service.subprocess, "run", fake_run)
    props = {"scene": {"duration": 8}, "subtitles": []}

    render_service.render_still(props, tmp_path / "a.png", 9999)
    render_service.render_still(props, tmp_path / "b.png", -5)

    # Remotion 对越界帧号直接报错：8 秒 = 240 帧，最后一帧是 239
    assert [c for command in commands for c in command if c.startswith("--frame=")] == [
        "--frame=239",
        "--frame=0",
    ]
    assert commands[0][3:6] == ["still", "/bundle", "Scene"]
    assert not list(tmp_path.glob("tmp/*.json")), "临时 props 文件应被清理"


async def test_render_critique_frames_samples_mid_and_final_frames(monkeypatch, tmp_path) -> None:
    seen: list[tuple[dict, int]] = []

    def fake_still(props, out_path, frame):
        seen.append((props, frame))
        out_path.write_bytes(b"png")

    monkeypatch.setattr(render_service, "render_still", fake_still)
    scene = _scene()
    base = {"subtitles": [], "narrationCues": [{"start": 0, "end": 1, "text": "梯度"}]}

    frames = await _render_critique_frames(scene, base, tmp_path)

    # 中段采样点后紧跟一张相邻帧（帧对，视觉自检升级）：168 与 175 是一对。
    assert [frame for _, frame in seen] == [84, 168, 175, 239]
    assert [frame.time for frame in frames] == [2.8, 5.6, 5.833, round(239 / 30, 3)]
    assert [frame.role for frame in frames] == ["single", "pair_head", "pair_tail", "single"]
    assert all(props["scene"] is scene and props["narrationCues"] for props, _ in seen)


def test_final_visible_frame_skips_a_fade_out_still_running_at_the_end() -> None:
    def scene(*animations: dict) -> dict:
        return {"animations": list(animations)}

    # 末帧（7.97s）正处在淡出中途：改取淡出开始前的最后一帧
    tail = {"type": "fade_out", "target": "caption", "start": 7.5, "end": 8.0}
    assert _final_visible_frame(scene(tail), total=240, not_before=168) == 225
    # 末帧之前就已结束的淡出是有意让元素消失：保持末帧
    early = {"type": "fade_out", "target": "caption", "start": 3.0, "end": 3.5}
    assert _final_visible_frame(scene(early), total=240, not_before=168) == 239
    # 淡出早于上一个取帧点就开始：为保证静帧按时间排序，不早于上一帧
    long_fade = {"type": "fade_out", "target": "caption", "start": 1.0, "end": 8.0}
    assert _final_visible_frame(scene(long_fade), total=240, not_before=168) == 168
    # 其他动画类型不影响取帧
    fade_in = {"type": "fade_in", "target": "caption", "start": 7.5, "end": 8.0}
    assert _final_visible_frame(scene(fade_in), total=240, not_before=168) == 239
    assert _final_visible_frame({}, total=240, not_before=168) == 239


async def test_render_critique_frames_avoids_a_fade_out_at_the_end(monkeypatch, tmp_path) -> None:
    seen: list[int] = []

    def fake_still(props, out_path, frame):
        seen.append(frame)
        out_path.write_bytes(b"png")

    monkeypatch.setattr(render_service, "render_still", fake_still)
    scene = _scene()
    scene["animations"].append(
        {"type": "fade_out", "target": scene["elements"][-1]["id"], "start": 7.5, "end": 8.0}
    )
    assert validate_scene(scene).success

    frames = await _render_critique_frames(scene, {"subtitles": []}, tmp_path)

    assert seen == [84, 168, 175, 225]
    assert frames[-1].time == 7.5
    assert [frame.role for frame in frames] == ["single", "pair_head", "pair_tail", "single"]
