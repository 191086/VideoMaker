"""收获管线的类名算法（M5 回归）：snake_case key → PascalCase 类名与 scaffold 脚本一致。"""

from app.services.harvest import component_class_name


def test_component_class_name_matches_scaffold_algorithm() -> None:
    # 与 scripts/scaffold-component.mjs 的 className 算法逐 key 一致；
    # 数字不触发新词边界（"conv2d" → "Conv2d"，str.title() 会错算成 "Conv2D"）。
    keys = ["iou_demo", "conv2d", "l1_loss", "attention_map", "svg_2d_plot"]
    expected = ["IouDemo", "Conv2d", "L1Loss", "AttentionMap", "Svg2dPlot"]
    assert [component_class_name(key) for key in keys] == expected


def test_normalize_props_entry_accepts_prompt_literal_outputs() -> None:
    """提示词字面输出的常见形态都要归一化成标准登记条目（核验实测的两种失败形态）。"""
    from app.services.harvest import normalize_props_entry

    # 裸表达式（提示词旧文案「形如 baseProps.extend({ ... })」的字面输出）。
    bare = normalize_props_entry("conv_window", "baseProps.extend({\n  window: z.number(),\n})")
    assert bare == "  conv_window: baseProps.extend({\n    window: z.number(),\n  }),"

    # 0 缩进的 key 块（apply 的整块替换锚点要求两个空格缩进）。
    flat = normalize_props_entry(
        "conv_window", "conv_window: baseProps.extend({\nwindow: z.number(),\n})"
    )
    assert flat.startswith("  conv_window: baseProps.extend({")
    assert "\n  })," in flat and flat.endswith("}),")

    # 4 空格缩进 + 缺逗号。
    indented = normalize_props_entry(
        "conv_window", "    conv_window: baseProps.extend({\n        window: z.number(),\n    })"
    )
    assert indented == "  conv_window: baseProps.extend({\n    window: z.number(),\n  }),"

    # 多余分号。
    semicolon = normalize_props_entry(
        "conv_window", "  conv_window: baseProps.extend({\n    window: z.number(),\n  });"
    )
    assert semicolon.endswith("}),")

    # 偶发 Markdown 围栏。
    fenced = normalize_props_entry(
        "conv_window",
        "```ts\n  conv_window: baseProps.extend({\n    window: z.number(),\n  }),\n```",
    )
    assert fenced == "  conv_window: baseProps.extend({\n    window: z.number(),\n  }),"

    # 标准形态原样通过（idempotent）。
    standard = "  conv_window: baseProps.extend({\n    window: z.number(),\n  }),"
    assert normalize_props_entry("conv_window", standard) == standard


def test_normalize_generated_component_dedents_python_props() -> None:
    from app.services.harvest import normalize_generated_component

    component = {
        "key": "conv_window",
        "props_ts": "baseProps.extend({\n  window: z.number(),\n})",
        "python_props": (
            "\n    class ConvWindowProps(BoxProps):\n        window: float | None = None"
        ),
    }
    normalized = normalize_generated_component(component)
    assert normalized["python_props"].startswith("class ConvWindowProps(BoxProps):")
    assert normalized["props_ts"].startswith("  conv_window:")
    # 原入参不被就地修改。
    assert component["props_ts"].startswith("baseProps.extend(")
