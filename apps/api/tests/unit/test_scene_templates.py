"""场景动画模板库（PRD §5.4）的纯逻辑：组合优先检索与参数化构建。"""

from app.core.scene_templates import (
    SCENE_TEMPLATES,
    match_template,
    scene_template_by_key,
    template_hint_payload,
)

GRADIENT_SHOT = {
    "title": "梯度下降的核心",
    "narration": "沿损失曲线迭代更新参数，学习率决定步长。",
    "visual": "损失曲面上的小球走向谷底",
    "key_message": "每一步都沿负梯度方向更新",
    "components": ["coordinate_system"],
}


def test_match_hits_gradient_descent_template() -> None:
    assert match_template(GRADIENT_SHOT).key == "gradient_descent_curve"


def test_match_below_threshold_returns_none() -> None:
    """单个关键词命中不提示：避免「迭代」这类常见词误触发模板。"""
    miss = match_template(
        {
            "title": "数据预处理",
            "narration": "清洗与归一化",
            "visual": "",
            "key_message": "",
            "components": [],
        }
    )
    assert miss is None


def test_match_prefers_the_best_scoring_template() -> None:
    distribution = dict(
        GRADIENT_SHOT,
        title="正态分布与均值方差",
        narration="高斯假设下，均值决定中心、方差决定胖瘦。",
        key_message="",
        visual="",
    )
    assert match_template(distribution).key == "normal_distribution_curve"


def test_every_template_builds_a_validatable_scene_skeleton() -> None:
    """构建产物直接可过 DSL 校验（layout + 动画清单，动画时间在场景时长内）。"""
    from app.schemas.scene import validate_scene

    for template in SCENE_TEMPLATES.values():
        piece = template.build({}, None, 8.0)
        scene = {
            "scene_id": "shot_1",
            "title": template.title,
            "duration": 8.0,
            "canvas": {"width": 1080, "height": 1920},
            "narration_ref": "shot_1",
            **piece,
        }
        result = validate_scene(scene)
        assert result.success, (template.key, result.issue_lines())
        assert "layout" not in result.scene, "模板只给骨架，校验时 layout 已物化成元素"
        for anim in result.scene["animations"]:
            assert anim["end"] <= 8.0, (template.key, anim)


def test_gradient_template_drives_step_count_with_track() -> None:
    piece = scene_template_by_key("gradient_descent_curve").build({"steps": 12}, None, 10.0)
    track = next(anim for anim in piece["animations"] if anim["type"] == "track")
    assert track["from"] == 1 and track["to"] == 12
    driven = track["driven"][0]
    assert driven["element"] == "caption" and "{t}" in driven["format"]
    # 迭代轨迹真的在收敛（终点比起点更接近谷底）。
    slots = piece["layout"]["slots"]
    end = slots["annotation"]["at"]["x"]
    assert abs(end) < abs(slots["chart"]["points"][0]["x"]) - 1


def test_template_hint_payload_carries_usage() -> None:
    hint = template_hint_payload(scene_template_by_key("normal_distribution_curve"))
    assert hint["key"] == "normal_distribution_curve"
    assert "mu" in hint["params_help"]
    assert "正态" in hint["use"]
