"""项目分享包（PRD 第四阶段）：把项目、分镜、场景与自定义模板打包成可迁移的 JSON。

包的形态（version 1）：
- project：创作元数据（策划 / 简报 / 样式 / 节拍 / 来源），不含运行时状态（id、状态、封面）；
- shots：全部分镜的脚本字段 + 生成好的场景与字幕（导入后可直接预览与导出）；
- assets：素材对象引用清单（key 不变——同一实例的导入直接命中对象存储；跨实例导入
  会得到缺失清单，素材需要重新上传）；
- template：自定义内容模板的完整定义（导入时重建，内置模板只带 key）。

音频与配音产物不打包（导入后按旁白重新配音即可）；发布文案属于项目元数据一并带走。
构建与校验是纯逻辑：服务层从 ORM 组装 dict、把包写回新项目。
"""

from __future__ import annotations

from typing import Any

PACKAGE_VERSION = "1"
PACKAGE_KIND = "videomaker-project"

# 项目元数据里可迁移的字段（id / status / duration / cover 等运行时状态不带走）。
PROJECT_FIELDS = (
    "name",
    "topic",
    "audience",
    "description",
    "plan",
    "brief",
    "origins",
    "style_preset",
    "subtitle_style",
    "source_kind",
    "source_content",
    "publish_copy",
    "template_key",
    "narrative_pattern",
)

# 分镜里可迁移的字段（audio 等产物不带走，导入后重新配音）。
SHOT_FIELDS = (
    "title",
    "narration",
    "visual",
    "key_message",
    "transition",
    "duration",
    "components",
    "scene",
    "layout",
    "subtitles",
    "narration_cues",
    "voice_style",
    "voice_rate",
)


def build_package(
    project: dict, shots: list[dict], assets: list[dict], template: dict | None
) -> dict:
    """从服务层组装的数据构建分享包（字段白名单在模块顶部，防运行时状态漏进包里）。"""
    return {
        "version": PACKAGE_VERSION,
        "kind": PACKAGE_KIND,
        "project": {field: project.get(field) for field in PROJECT_FIELDS},
        "shots": [{field: shot.get(field) for field in SHOT_FIELDS} for shot in shots],
        "assets": assets,
        "template": template,
    }


def validate_package(package: Any) -> str:
    """校验分享包并返回 kind；不合法时抛 ValueError（给路由转 400）。

    顶层之外逐项校验 shots[i] 与 assets[i]：场景走 Scene DSL 校验、layout 走布局
    校验、字幕与词级时间戳做结构检查——坏的包必须整体拒绝（400 不入库），不能
    写进半个坏项目。
    """
    if not isinstance(package, dict):
        raise ValueError("分享包必须是 JSON 对象")
    if package.get("kind") != PACKAGE_KIND:
        raise ValueError(f"不是 VideoMaker 项目分享包（kind={package.get('kind')!r}）")
    if str(package.get("version")) != PACKAGE_VERSION:
        raise ValueError(f"不支持的分享包版本：{package.get('version')!r}")
    project = package.get("project")
    if not isinstance(project, dict) or not str(project.get("topic") or "").strip():
        raise ValueError("分享包缺少项目元数据或主题为空")
    shots = package.get("shots")
    if not isinstance(shots, list):
        raise ValueError("分享包缺少分镜列表")
    for index, item in enumerate(shots):
        _validate_shot_item(item, index)
    assets = package.get("assets")
    if assets is not None:
        if not isinstance(assets, list):
            raise ValueError("分享包的素材清单必须是数组")
        for index, item in enumerate(assets):
            _validate_asset_item(item, index)
    return str(package["kind"])


def _validate_shot_item(item: Any, index: int) -> None:
    where = f"shots[{index}]"
    if not isinstance(item, dict):
        raise ValueError(f"{where} 必须是对象")
    if not str(item.get("narration") or "").strip():
        raise ValueError(f"{where}.narration 不能为空")
    duration = item.get("duration")
    if duration is not None and not isinstance(duration, (int, float)):
        raise ValueError(f"{where}.duration 必须是数字")
    transition = item.get("transition")
    if transition is not None and not isinstance(transition, str):
        raise ValueError(f"{where}.transition 必须是字符串")
    scene = item.get("scene")
    if scene is not None:
        # Scene DSL 校验（含布局物化与跨字段检查）：导入的场景必须可直接预览与导出。
        from app.schemas.scene import validate_scene

        validation = validate_scene(scene)
        if not validation.success:
            detail = "；".join(validation.issue_lines()[:3])
            raise ValueError(f"{where}.scene 不合法：{detail}")
    layout = item.get("layout")
    if layout is not None:
        from app.schemas.scene import validate_layout

        layout_validation = validate_layout(layout)
        if not layout_validation.success:
            detail = "；".join(layout_validation.issue_lines()[:3])
            raise ValueError(f"{where}.layout 不合法：{detail}")
    _validate_time_cues(item.get("subtitles"), f"{where}.subtitles")
    _validate_time_cues(item.get("narration_cues"), f"{where}.narration_cues")


def _validate_time_cues(cues: Any, where: str) -> None:
    """字幕 / 词级时间戳的结构检查：条目是带数字 start/end 与文本 text 的对象。"""
    if cues is None:
        return
    if not isinstance(cues, list):
        raise ValueError(f"{where} 必须是数组")
    for cue_index, cue in enumerate(cues):
        if not isinstance(cue, dict):
            raise ValueError(f"{where}[{cue_index}] 必须是对象")
        start, end = cue.get("start"), cue.get("end")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
            raise ValueError(f"{where}[{cue_index}].start/end 必须是数字")
        if not isinstance(cue.get("text"), str):
            raise ValueError(f"{where}[{cue_index}].text 必须是字符串")


def _validate_asset_item(item: Any, index: int) -> None:
    where = f"assets[{index}]"
    if not isinstance(item, dict):
        raise ValueError(f"{where} 必须是对象")
    if not isinstance(item.get("key"), str) or not item["key"].strip():
        raise ValueError(f"{where}.key 必须是非空字符串")
    if item.get("kind") not in ("image", "video", "audio"):
        raise ValueError(f"{where}.kind 必须是 image / video / audio")
    filename = item.get("filename")
    if filename is not None and not isinstance(filename, str):
        raise ValueError(f"{where}.filename 必须是字符串")
