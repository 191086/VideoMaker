"""收获管线的类名算法（M5 回归）：snake_case key → PascalCase 类名与 scaffold 脚本一致。"""

from app.services.harvest import component_class_name


def test_component_class_name_matches_scaffold_algorithm() -> None:
    # 与 scripts/scaffold-component.mjs 的 className 算法逐 key 一致；
    # 数字不触发新词边界（"conv2d" → "Conv2d"，str.title() 会错算成 "Conv2D"）。
    keys = ["iou_demo", "conv2d", "l1_loss", "attention_map", "svg_2d_plot"]
    expected = ["IouDemo", "Conv2d", "L1Loss", "AttentionMap", "Svg2dPlot"]
    assert [component_class_name(key) for key in keys] == expected
