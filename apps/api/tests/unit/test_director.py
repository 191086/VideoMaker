import pytest

from app.schemas.scene import validate_scene
from app.services.director import Director
from app.services.llm.mock import MockLLMClient, build_mock_scene


@pytest.fixture
def director() -> Director:
    return Director(MockLLMClient())


async def test_plan_has_expected_shape(director: Director) -> None:
    plan = await director.plan(topic="梯度下降", audience=None)
    assert plan["title"]
    assert 3 <= len(plan["core_points"]) <= 5
    assert plan["outline"]
    assert plan["target_duration"] == 60


async def test_script_total_duration_is_close_to_target(director: Director) -> None:
    plan = await director.plan(topic="梯度下降", audience=None)
    shots = await director.script(topic="梯度下降", plan=plan, target_duration=60)
    total = sum(shot["duration"] for shot in shots)
    assert 45 <= total <= 75
    assert all(shot["narration"] for shot in shots)


async def test_director_produces_valid_scenes_for_every_variant(director: Director) -> None:
    shots = [
        {
            "id": f"shot_{i}",
            "title": f"镜头 {i}",
            "narration": "旁白",
            "visual": "画面",
            "duration": d,
        }
        for i, d in enumerate([8, 10, 12, 7, 9, 11])
    ]
    for index, shot in enumerate(shots):
        result = await director.scene(
            shot_id=shot["id"],
            shot_title=shot["title"],
            narration=shot["narration"],
            visual=shot["visual"],
            duration=shot["duration"],
            index=index,
            total=len(shots),
            topic="梯度下降",
        )
        assert result.success, result.issues
        assert result.scene["scene_id"] == shot["id"]
        assert result.scene["duration"] >= shot["duration"]
        assert result.scene["canvas"] == {"width": 1080, "height": 1920, "background": "background"}


async def test_edit_keeps_scene_valid(director: Director) -> None:
    shot = {
        "id": "shot_1",
        "title": "梯度下降",
        "narration": "旁白",
        "visual": "画面",
        "duration": 10,
    }
    scene = build_mock_scene(shot, 0)
    for instruction in ["把标题改成红色", "删掉一个元素", "所有内容上移一点"]:
        result = await director.edit_scene(
            scene=scene,
            instruction=instruction,
            shot_id="shot_1",
            shot_title="梯度下降",
            duration=10,
        )
        assert result.success, result.issues
        assert validate_scene(result.scene).success


def test_mock_scene_passes_validation_directly() -> None:
    shot = {"id": "s", "title": "t", "narration": "n", "visual": "v", "duration": 10}
    for index in range(3):
        validation = validate_scene(build_mock_scene(shot, index))
        assert validation.success, validation.issue_lines()
