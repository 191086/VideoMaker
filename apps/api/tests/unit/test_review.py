"""技术内容审核（PRD §5.2.5）的纯逻辑：规范化、分级门禁与 Mock 的确定性探测。"""

from app.core.review import counts, has_errors, normalize_review
from app.services.llm.mock import _mock_review


def _issue(**overrides) -> dict:
    base = {
        "level": "warning",
        "code": "notation",
        "message": "变量记号不一致",
        "shot_index": 0,
        "quote": "J 与 L",
        "suggestion": "统一用 J",
    }
    base.update(overrides)
    return base


def test_normalize_keeps_valid_issues():
    raw = {"issues": [_issue(), _issue(level="error", code="concept")]}
    issues = normalize_review(raw, shot_count=2)
    assert [i.level for i in issues] == ["warning", "error"]
    assert issues[1].code == "concept"
    assert issues[0].shot_index == 0 and issues[0].quote == "J 与 L"


def test_normalize_downgrades_unknown_level():
    """分级白名单之外的 level 降为 warning：错误级必须可信才能用于生成门禁。"""
    raw = {"issues": [_issue(level="fatal"), _issue(level="ERROR")]}
    issues = normalize_review(raw, shot_count=2)
    assert [i.level for i in issues] == ["warning", "error"]


def test_normalize_drops_empty_and_resets_out_of_range_index():
    raw = {
        "issues": [
            _issue(message="  "),
            _issue(shot_index=5),
            _issue(shot_index="1"),
            _issue(shot_index=-1),
        ]
    }
    issues = normalize_review(raw, shot_count=2)
    assert len(issues) == 3
    assert all(issue.shot_index is None for issue in issues)


def test_normalize_truncates_long_text_and_fills_defaults():
    raw = {"issues": [{"message": "长" * 400, "quote": "引" * 300, "code": "  "}]}
    (issue,) = normalize_review(raw, shot_count=1)
    assert len(issue.message) == 300
    assert len(issue.quote) == 200
    assert issue.code == "content"
    assert issue.suggestion is None


def test_normalize_ignores_non_dict_and_missing_issues():
    assert normalize_review({"issues": ["oops", 3]}, shot_count=2) == []
    assert normalize_review({}, shot_count=2) == []


def test_has_errors_and_counts():
    issues = normalize_review(
        {"issues": [_issue(level="error"), _issue(level="warning"), _issue()]},
        shot_count=3,
    )
    assert has_errors(issues)
    assert counts(issues) == {"errors": 1, "warnings": 2, "suggestions": 0}
    clean = normalize_review({"issues": []}, shot_count=1)
    assert not has_errors(clean)
    assert counts(clean) == {"errors": 0, "warnings": 0, "suggestions": 0}


def test_mock_review_detects_unsupported_claim_as_error():
    shots = [
        {"index": 0, "narration": "常规旁白", "visual": ""},
        {"index": 1, "narration": "调参后准确率提升 100%", "visual": ""},
        {"index": 2, "narration": "效果百分百可靠", "visual": ""},
    ]
    raw = _mock_review(shots)
    issues = normalize_review(raw, shot_count=3)
    errors = [i for i in issues if i.level == "error"]
    assert [(i.shot_index, i.code) for i in errors] == [
        (1, "unsupported_claim"),
        (2, "unsupported_claim"),
    ]


def test_mock_review_detects_overclaim_as_warning():
    shots = [{"index": 0, "narration": "这个方法绝对是最优的", "visual": ""}]
    issues = normalize_review(_mock_review(shots), shot_count=1)
    warnings = [i for i in issues if i.level == "warning"]
    assert len(warnings) == 1 and warnings[0].code == "overclaim"


def test_mock_review_always_offers_a_suggestion_and_clean_script_passes():
    """干净脚本只有 suggestion：生成分镜的门禁不会被误触发。"""
    shots = [{"index": 0, "narration": "梯度下降沿负梯度方向更新参数。", "visual": "坐标系"}]
    issues = normalize_review(_mock_review(shots), shot_count=1)
    assert [i.level for i in issues] == ["suggestion"]
    assert not has_errors(issues)
