"""内容输入与创作要求（PRD §5.2.1）的规范化，以及导演的提取 / 导入输出（Mock LLM，无 I/O）。"""

import pytest

from app.core.brief import (
    INPUT_KINDS,
    MAX_SOURCE_CHARS,
    guess_aspect_ratio,
    guess_duration_seconds,
    normalize_brief,
    normalize_source,
    source_excerpt,
)
from app.services.director import Director, normalize_shots
from app.services.llm.mock import MockLLMClient, _mock_audience, _mock_topic

# PRD §5.2.1 的例子：一段话里同时有主题、受众、时长、重点与表达方式。
REQUEST = """从零开始讲解 GAE（广义优势估计），
重点介绍数学推导和计算过程，
制作一条 90 秒左右的抖音科普视频。"""


def test_guess_duration_from_plain_text() -> None:
    assert guess_duration_seconds("制作一条 90 秒左右的抖音科普视频。") == 90
    assert guess_duration_seconds("大约 1.5 分钟") == 90
    assert guess_duration_seconds("时长 2min") == 120
    # 没说就是没说；0 不算时长。
    assert guess_duration_seconds("讲解梯度下降") is None
    assert guess_duration_seconds("0 秒") is None
    # 中文数词与复合说法。
    assert guess_duration_seconds("大家好，今天用一分钟讲清楚梯度下降。") == 60
    assert guess_duration_seconds("两分半带你入门") == 150
    assert guess_duration_seconds("半分钟看懂") == 30
    assert guess_duration_seconds("控制在 1 分 30 秒以内") == 90
    assert guess_duration_seconds("三十秒的版本") == 30


def test_guess_aspect_ratio_defaults_to_portrait() -> None:
    assert guess_aspect_ratio("讲解 GAE") == "9:16"
    assert guess_aspect_ratio("做一条 16:9 的横屏视频") == "16:9"
    assert guess_aspect_ratio("横版发 B 站") == "16:9"


def test_normalize_brief_keeps_explicit_fields_and_records_origins() -> None:
    brief, origins = normalize_brief(
        {
            "topic": " GAE（广义优势估计） ",
            "audience": "机器学习初学者",
            "target_duration": 90,
            "focus_points": ["数学推导", "", "数学推导", "计算过程"],
            "tone": "技术科普",
            "aspect_ratio": "9:16",
        },
        explicit={"audience": "算法工程师", "target_duration": 120},
    )
    assert brief == {
        "topic": "GAE（广义优势估计）",
        "audience": "算法工程师",
        "target_duration": 120,
        "focus_points": ["数学推导", "计算过程"],
        "tone": "技术科普",
        "aspect_ratio": "9:16",
    }
    # 用户给出的两个字段是显式的，其余来自 AI 推断。
    assert origins == {
        "topic": "inferred",
        "audience": "explicit",
        "target_duration": "explicit",
        "focus_points": "inferred",
        "tone": "inferred",
        "aspect_ratio": "inferred",
    }


def test_normalize_brief_fills_defaults_and_rejects_unknown_values() -> None:
    brief, origins = normalize_brief(
        {"tone": "随口一说", "aspect_ratio": "4:3", "target_duration": 5}
    )
    assert brief == {
        "topic": "",
        "audience": "",
        "target_duration": 10,
        "focus_points": [],
        "tone": "技术科普",
        "aspect_ratio": "9:16",
    }
    assert set(origins) == set(brief)
    assert set(origins.values()) == {"inferred"}
    assert normalize_brief(None)[0]["target_duration"] == 60
    # 空字符串不算「用户给了」。
    assert normalize_brief({"topic": "x"}, explicit={"audience": ""})[1]["audience"] == "inferred"


def test_normalize_source_and_excerpt() -> None:
    assert normalize_source("markdown", "  # 标题\n正文  ") == ("markdown", "# 标题\n正文")
    assert normalize_source("pdf", "内容") == (None, None)
    assert normalize_source("code", "   ") == (None, None)
    assert normalize_source("code", None) == (None, None)
    assert set(INPUT_KINDS) == {"topic", "text", "markdown", "txt", "script", "formula", "code"}

    long = "x" * (MAX_SOURCE_CHARS + 50)
    kind, content = normalize_source("txt", long)
    assert (kind, len(content)) == ("txt", MAX_SOURCE_CHARS)
    assert source_excerpt("txt", "短文") == "短文"
    excerpt = source_excerpt("txt", "y" * 7000, limit=100)
    assert excerpt.startswith("y" * 100)
    assert "只截取前 100 字" in excerpt
    assert source_excerpt("txt", None) is None


@pytest.fixture
def director() -> Director:
    return Director(MockLLMClient())


async def test_extract_brief_reads_what_the_input_states(director: Director) -> None:
    brief, origins, name = await director.extract_brief(kind="text", content=REQUEST)

    # PRD §5.2.1 的示例：系统自动提取出这一组创作要求。
    assert brief == {
        "topic": "GAE",
        "audience": "机器学习初学者",
        "target_duration": 90,
        "focus_points": ["数学推导和计算过程"],
        "tone": "技术科普",
        "aspect_ratio": "9:16",
    }
    assert name == "GAE"
    assert set(origins.values()) == {"inferred"}
    # 受众按输入里的领域词推断：认不出领域词时留给策划按通用技术受众处理。
    assert _mock_audience("讲解快速排序") == "算法初学者"
    assert _mock_audience("讲讲怎么写好技术文档") == "通用技术受众"


async def test_extract_brief_understands_each_input_kind(director: Director) -> None:
    formula = (
        await director.extract_brief(kind="formula", content="A_t = r_t + γV(s_{t+1}) − V(s_t)")
    )[0]
    assert formula["topic"].startswith("公式解读")
    assert formula["tone"] == "深度解析" or formula["tone"] in {"技术讲解", "技术科普"}

    code = (
        await director.extract_brief(
            kind="code", content="import torch\n\ndef gae(rewards, values):\n    return rewards"
        )
    )[0]
    assert code["topic"] == "代码讲解：gae"
    assert code["tone"] == "实操教程"

    portrait = (
        await director.extract_brief(kind="topic", content="注意力机制，做一条 16:9 的横屏视频")
    )[0]
    assert portrait["aspect_ratio"] == "16:9"
    assert portrait["target_duration"] == 60


async def test_extract_brief_never_overrides_what_the_user_filled_in(director: Director) -> None:
    brief, origins, _ = await director.extract_brief(
        kind="text",
        content=REQUEST,
        explicit={"audience": "算法工程师", "target_duration": 45},
    )
    assert brief["audience"] == "算法工程师"
    assert brief["target_duration"] == 45
    assert origins["audience"] == "explicit" and origins["target_duration"] == "explicit"
    assert origins["topic"] == "inferred"


async def test_extract_brief_reads_a_ready_made_script(director: Director) -> None:
    script = "大家好，今天用一分钟讲清楚梯度下降。\n\n想象你站在山坡上，想走到最低点。"
    brief, _, name = await director.extract_brief(kind="script", content=script)
    # 主题是「讲清楚」后面的那个词，不是整句话；时长取「一分钟」。
    assert brief["topic"] == "梯度下降"
    assert brief["target_duration"] == 60
    assert name == "梯度下降"
    assert _mock_topic("text", "讲讲怎么写好技术文档") == "怎么写好技术文档"
    assert _mock_topic("topic", "GAE 的数学推导") == "GAE"


async def test_extract_brief_reads_markdown_notes(director: Director) -> None:
    notes = "# 注意力机制\n\n- 查询、键、值\n- 注意力权重\n\n做成 45 秒的科普视频"
    brief, _, name = await director.extract_brief(kind="markdown", content=notes)
    # 主题取标题，列表项是内容重点。
    assert brief["topic"] == "注意力机制"
    assert brief["focus_points"] == ["查询、键、值", "注意力权重"]
    assert brief["target_duration"] == 45
    assert brief["tone"] == "技术科普"
    assert name == "注意力机制"


async def test_extract_brief_names_the_project_after_the_users_topic(director: Director) -> None:
    # 用户填了主题「动量法」，输入文字里讲的是 GAE：主题以用户为准，建议的项目名也跟着用户的主题。
    _, origins, name = await director.extract_brief(
        kind="text", content=REQUEST, explicit={"topic": "动量法"}
    )
    assert origins["topic"] == "explicit"
    assert name == "动量法"


async def test_import_script_keeps_the_original_words(director: Director) -> None:
    script = "大家好，今天讲梯度下降。\n\n它每次沿着负梯度方向走一步。\n\n学习率决定步长。"
    shots = await director.import_script(script, topic="梯度下降", target_duration=30)

    assert [shot["narration"] for shot in shots] == [
        "大家好，今天讲梯度下降。",
        "它每次沿着负梯度方向走一步。",
        "学习率决定步长。",
    ]
    assert shots[0]["transition"] == "fade"
    assert all(shot["transition"] == "none" for shot in shots[1:])
    # 时长按字数估算（每秒 4 字），限制在 4~15 秒。
    assert all(4.0 <= shot["duration"] <= 15.0 for shot in shots)
    assert all(shot["title"] and shot["components"] == ["text"] for shot in shots)


async def test_import_script_splits_single_block_by_line(director: Director) -> None:
    shots = await director.import_script("第一句。\n第二句。", topic="t", target_duration=10)
    assert [shot["narration"] for shot in shots] == ["第一句。", "第二句。"]


def test_normalize_shots_rejects_empty_or_invalid_output() -> None:
    with pytest.raises(ValueError, match="未返回有效的 shots"):
        normalize_shots({"shots": []})
    with pytest.raises(ValueError, match="均无效"):
        normalize_shots({"shots": ["不是对象"]})
    assert normalize_shots({"shots": [{"narration": "旁白", "duration": 20}]})[0]["duration"] == 20
