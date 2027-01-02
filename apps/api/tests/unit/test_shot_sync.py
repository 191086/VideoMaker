"""Scene 与分镜时长同步的回归测试：JSON 列必须整体重新赋值才会持久化。"""

from app.models import Shot
from app.services.projects import _sync_scene_duration


def _shot(duration: float, scene: dict) -> Shot:
    return Shot(id="s1", project_id="p1", order_index=0, duration=duration, scene=scene)


def test_sync_extends_scene_to_shot_duration_and_reassigns_json() -> None:
    original = {
        "duration": 8,
        "animations": [{"type": "fade_in", "target": "a", "start": 0, "end": 2}],
    }
    shot = _shot(9.0, original)
    _sync_scene_duration(shot)
    assert shot.scene["duration"] == 9.0
    assert shot.duration == 9.0
    # 重新赋值（新对象）才会被 SQLAlchemy 标记为变更
    assert shot.scene is not original


def test_sync_extends_shot_to_cover_animation_ends() -> None:
    shot = _shot(
        5.0,
        {"duration": 5, "animations": [{"type": "draw", "target": "a", "start": 1, "end": 7.3}]},
    )
    _sync_scene_duration(shot)
    assert shot.scene["duration"] == 7.3
    assert shot.duration == 7.3


def test_sync_shrinks_scene_when_shot_shortened_but_keeps_animations() -> None:
    # 分镜从 12s 改到 9s：场景缩到动画终点 11.5s，并把分镜时长拉回 11.5s，保持一致
    shot = _shot(
        9.0,
        {
            "duration": 12,
            "animations": [{"type": "fade_in", "target": "a", "start": 0, "end": 11.5}],
        },
    )
    _sync_scene_duration(shot)
    assert shot.scene["duration"] == 11.5
    assert shot.duration == 11.5


def test_sync_no_scene_is_noop() -> None:
    shot = _shot(5.0, None)  # type: ignore[arg-type]
    _sync_scene_duration(shot)
    assert shot.scene is None


def test_sync_clamps_absurd_animation_ends_instead_of_overflowing() -> None:
    # 合法但荒谬的 end（1e308）在 *10 时会溢出成 inf、ceil 抛 OverflowError：与
    # _normalize_scene 同一钳制（_MAX_ANIMATION_END），钳掉原值让场景保持自洽
    # （end ≤ duration），而不是存下一个下次校验必挂的场景。
    import math

    from app.services.director import _MAX_ANIMATION_END

    shot = _shot(
        5.0,
        {
            "duration": 5,
            "animations": [
                {"type": "fade_in", "target": "a", "start": 0, "end": 1e308},
                {"type": "fade_in", "target": "b", "start": 0, "end": 3},
            ],
        },
    )
    _sync_scene_duration(shot)  # 不抛 OverflowError
    duration = shot.scene["duration"]
    assert duration == math.ceil(_MAX_ANIMATION_END * 10) / 10
    assert shot.duration == duration
    assert [a["end"] for a in shot.scene["animations"]] == [_MAX_ANIMATION_END, 3]
    # 钳制后的场景自洽：没有动画超出时长（否则下次校验必挂）
    assert all(a["end"] <= shot.scene["duration"] for a in shot.scene["animations"])
