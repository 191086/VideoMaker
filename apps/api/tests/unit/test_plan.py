"""视频策划的规范化与导演的策划 / 脚本输出（Mock LLM，无 I/O）。"""

import pytest

from app.core.plan import PLAN_SECTIONS, apply_transition, normalize_plan
from app.services.director import Director
from app.services.llm import LLMParseError
from app.services.llm.mock import MockLLMClient

PLAN_KEYS = {
    "title",
    "core_points",
    "narrative_logic",
    "outline",
    "target_duration",
    "visual_suggestions",
    "hook",
}


def test_normalize_plan_fills_every_field_for_a_legacy_plan() -> None:
    # 字段补全之前生成的策划只有四个字段：读到时补齐，已有的值保持不变。
    plan = normalize_plan(
        {
            "title": " 从零理解 GAE ",
            "core_points": ["观点一"],
            "outline": [{"title": "为什么需要", "goal": "说明动机"}],
            "target_duration": 90,
        }
    )
    assert set(plan) == PLAN_KEYS
    assert plan["title"] == "从零理解 GAE"
    assert plan["outline"] == [{"title": "为什么需要", "goal": "说明动机"}]
    assert plan["narrative_logic"] == "" and plan["hook"] == ""
    assert plan["visual_suggestions"] == []
    assert plan["target_duration"] == 90


def test_normalize_plan_cleans_lists_and_durations() -> None:
    plan = normalize_plan(
        {
            "title": "标题",
            "core_points": [" 观点一 ", "", "观点一", "观点二", {"point": "对象形态"}],
            "outline": [
                "第一部分：为什么需要 GAE？",
                {"title": "", "goal": "没有标题"},
                "第二部分",
            ],
            "visual_suggestions": "不是数组",
            "target_duration": "abc",
        }
    )
    assert plan["core_points"] == ["观点一", "观点二", "对象形态"]
    # 纯字符串条目只有标题；goal 为空；没有标题的条目丢掉。
    assert plan["outline"] == [
        {"title": "第一部分：为什么需要 GAE？", "goal": ""},
        {"title": "第二部分", "goal": ""},
    ]
    assert plan["visual_suggestions"] == []
    assert plan["target_duration"] == 60
    # 调用方指定的目标时长优先，并限制在合理范围内。
    assert normalize_plan({"target_duration": 90}, target_duration=30)["target_duration"] == 30
    assert normalize_plan({"target_duration": 5})["target_duration"] == 10
    assert normalize_plan({"target_duration": 5000})["target_duration"] == 600
    assert normalize_plan(None)["title"] == ""


def test_normalize_plan_keeps_paragraphs_in_long_form_fields() -> None:
    text = "  先给问题。\n\n\n再给解释，\r\n最后总结。  \n"
    plan = normalize_plan({"narrative_logic": text, "hook": text})
    assert plan["narrative_logic"] == "先给问题。\n\n再给解释，\n最后总结。"
    assert plan["hook"] == plan["narrative_logic"]


def test_apply_transition_writes_type_and_default_duration() -> None:
    scene = {"title": "t", "transition": {"type": "none", "duration": 0}}
    faded = apply_transition(scene, "fade")
    assert faded["transition"] == {"type": "fade", "duration": 0.4}
    assert apply_transition({"title": "t"}, "wipe")["transition"] == {
        "type": "wipe",
        "duration": 0.5,
    }
    # 场景里已经有时长就沿用；没有转场方式时不改动场景（原对象原样返回）。
    timed = {"transition": {"type": "slide", "duration": 0.8}, "elements": []}
    assert apply_transition(timed, "wipe")["transition"] == {"type": "wipe", "duration": 0.8}
    # 没有转场就没有时长，哪怕场景里原先留着一段时长。
    assert apply_transition(timed, "none")["transition"] == {"type": "none", "duration": 0}
    assert apply_transition(timed, None) is timed


@pytest.fixture
def director() -> Director:
    return Director(MockLLMClient())


async def test_mock_plan_covers_every_prd_section(director: Director) -> None:
    plan = await director.plan(topic="梯度下降", audience=None)
    assert set(plan) == PLAN_KEYS
    assert plan["title"] and plan["narrative_logic"] and plan["hook"]
    assert plan["core_points"] and plan["outline"] and plan["visual_suggestions"]
    assert plan["target_duration"] == 60


async def test_regenerating_a_section_leaves_the_rest_of_the_plan_alone(
    director: Director,
) -> None:
    plan = await director.plan(topic="梯度下降", audience=None, target_duration=90)
    for section in PLAN_SECTIONS:
        rewritten = await director.plan_section(section, topic="梯度下降", audience=None, plan=plan)
        # 只有指定的部分变了，其余（包括用户定好的时长）保持原样。
        assert set(rewritten) == PLAN_KEYS
        assert rewritten[section] != plan[section]
        assert {key: value for key, value in rewritten.items() if key != section} == {
            key: value for key, value in plan.items() if key != section
        }
    with pytest.raises(ValueError, match="未知的策划部分"):
        await director.plan_section("target_duration", topic="t", audience=None, plan=plan)


async def test_plan_section_requires_the_model_to_answer_with_that_section() -> None:
    class AnsweredSomethingElse:
        provider = "stub"

        async def complete_json(
            self, *, task: str, system: str, payload: dict, **_: object
        ) -> dict:
            return {"title": "只回了标题"}

    with pytest.raises(LLMParseError, match="开场钩子"):
        await Director(AnsweredSomethingElse()).plan_section(  # type: ignore[arg-type]
            "hook", topic="梯度下降", audience=None, plan=normalize_plan(None)
        )


class ScriptStub:
    """给什么就回什么：用来检查脚本字段的规范化，而不是 Mock 的内容。"""

    provider = "stub"

    def __init__(self, shots: list[dict]) -> None:
        self.shots = shots

    async def complete_json(self, *, task: str, system: str, payload: dict, **_: object) -> dict:
        return {"title": "t", "shots": self.shots}


async def test_script_fields_are_normalized() -> None:
    raw = [
        {
            "title": "问题引入",
            "narration": "为什么需要它？",
            "visual": "标题 + 问题",
            "key_message": "  它 用来 找到   损失更小的点 ",
            "transition": "fade",
            "duration": 8,
            "components": ["text"],
        },
        {"title": "没有新字段", "narration": "旁白", "visual": "画面", "duration": 8},
        {
            "title": "转场不合法",
            "narration": "旁白",
            "visual": "画面",
            "duration": 8,
            "transition": "spin",
        },
    ]
    shots = await Director(ScriptStub(raw)).script(  # type: ignore[arg-type]
        topic="梯度下降", plan=normalize_plan(None), target_duration=30
    )
    assert shots[0]["key_message"] == "它 用来 找到 损失更小的点"
    assert shots[0]["transition"] == "fade"
    # 模型漏掉的字段有确定的缺省值：没有知识点就是空，转场按「无」处理。
    assert shots[1]["key_message"] is None and shots[1]["transition"] == "none"
    assert shots[2]["key_message"] is None and shots[2]["transition"] == "none"
