"""素材上传管线（纯逻辑 + 伪造子进程的编排）：格式与签名校验、对象 key 命名、大小上限、
探测与缩略图的命令行。

对象存储换成内存实现，FFprobe / FFmpeg 不真正运行；
HTTP 路由的测试在 tests/integration/test_assets_api.py。
"""

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import app.services.assets as assets
from app.core.assets import (
    ASSET_KINDS,
    AssetValidationError,
    asset_key,
    display_name,
    kind_for,
    sniff_signature,
    thumb_key_for,
    verify_signature,
)
from tests.conftest import AUDIO_SUFFIXES, FILE_SIGNATURES, MemoryStorage

# 在 conftest 的 autouse 替换生效之前拿到原实现（模块导入发生在 fixture 之前）。
REAL_PROBE = assets.probe_media
REAL_THUMBNAIL = assets.make_thumbnail


class _Storage(MemoryStorage):
    """内存存储 + 记录内容类型，验证上传时的元数据。"""

    def __init__(self) -> None:
        super().__init__()
        self.content_types: list[tuple[str, str]] = []

    def put_file(self, key: str, path, content_type: str = "application/octet-stream") -> str:
        self.content_types.append((key, content_type))
        return super().put_file(key, path, content_type)


class _Upload:
    """只会按块吐数据的上传流；记录读取次数，验证超限时没有把整个文件读完。"""

    def __init__(self, filename: str, data: bytes) -> None:
        self.filename = filename
        self._data = data
        self.reads = 0

    async def read(self, size: int = -1) -> bytes:
        self.reads += 1
        if size is None or size < 0:
            chunk, self._data = self._data, b""
        else:
            chunk, self._data = self._data[:size], self._data[size:]
        return chunk


class _Session:
    """create_asset 需要的最小数据库面：返回项目、收集新增对象。"""

    def __init__(self, project_id: str = "p1") -> None:
        self.project = SimpleNamespace(id=project_id)
        self.added: list = []

    async def execute(self, _stmt):
        return SimpleNamespace(scalar_one_or_none=lambda: self.project)

    def add(self, obj) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        return None

    async def refresh(self, _obj) -> None:
        return None


@pytest.fixture
def pipeline(monkeypatch):
    """真实的上传编排 + 内存存储 + 伪造的探测与缩略图。返回 (存储, 命令记录)。"""
    storage = _Storage()
    calls: dict[str, object] = {}

    def fake_probe(path):
        calls["probe"] = path
        # 音频的流没有宽高。
        audio = path.suffix.lower() in AUDIO_SUFFIXES
        return assets.MediaInfo(
            width=None if audio else 640, height=None if audio else 480, duration=3.5
        )

    def fake_thumbnail(path, out_path, *, kind):
        calls["thumbnail"] = (path, out_path, kind)
        out_path.write_bytes(b"jpeg")
        return True

    monkeypatch.setattr(assets, "get_storage", lambda: storage)
    monkeypatch.setattr(assets, "probe_media", fake_probe)
    monkeypatch.setattr(assets, "make_thumbnail", fake_thumbnail)
    return storage, calls


# ---------------------------------------------------------------------------
# 格式与签名
# ---------------------------------------------------------------------------


def test_supported_formats_are_classified_by_extension() -> None:
    assert kind_for("a.PNG").name == "image"
    assert kind_for("clip.mov").name == "video"
    assert kind_for("voice.m4a").name == "audio"
    # SVG 可以内嵌脚本，预览与成片都会原样加载，所以不收。
    with pytest.raises(AssetValidationError, match="不支持的素材格式"):
        kind_for("logo.svg")
    with pytest.raises(AssetValidationError, match="图片"):
        kind_for("no-extension")
    for kind in ASSET_KINDS.values():
        assert 0 < kind.max_bytes
        assert set(kind.signatures) <= {
            "png",
            "jpeg",
            "webp",
            "gif",
            "mp4",
            "webm",
            "mp3",
            "wav",
            "ogg",
        }


def test_file_signature_tells_what_the_file_really_is() -> None:
    assert sniff_signature(FILE_SIGNATURES["png"]) == "png"
    assert sniff_signature(FILE_SIGNATURES["mp4"]) == "mp4"
    assert sniff_signature(FILE_SIGNATURES["mov"]) == "mp4"
    assert sniff_signature(FILE_SIGNATURES["m4a"]) == "mp4"
    assert sniff_signature(FILE_SIGNATURES["webm"]) == "webm"
    assert sniff_signature(FILE_SIGNATURES["wav"]) == "wav"
    assert sniff_signature(FILE_SIGNATURES["ogg"]) == "ogg"
    assert sniff_signature(FILE_SIGNATURES["mp3"]) == "mp3"
    assert sniff_signature(b"\xff\xfb\x90\x44") == "mp3"
    # AAC 裸流（ADTS）的同步字与 MP3 相同，靠 layer 位区分；这里不收。
    assert sniff_signature(b"\xff\xf1\x50\x80") is None
    assert sniff_signature(b"MZ\x90\x00\x03") is None
    assert sniff_signature(b"") is None


def test_content_must_match_the_extension() -> None:
    verify_signature(kind_for("a.png"), FILE_SIGNATURES["png"])
    verify_signature(kind_for("a.mov"), FILE_SIGNATURES["mov"])
    # 改了后缀的可执行文件、网页与其它类型的媒体都不收。
    with pytest.raises(AssetValidationError, match="不是图片"):
        verify_signature(kind_for("a.png"), b"MZ\x90\x00")
    with pytest.raises(AssetValidationError, match="与扩展名不符"):
        verify_signature(kind_for("a.png"), FILE_SIGNATURES["mp4"])
    with pytest.raises(AssetValidationError, match="不是视频"):
        verify_signature(kind_for("a.mp4"), FILE_SIGNATURES["png"])


def test_asset_keys_are_unique_safe_and_content_addressed_by_name() -> None:
    key = asset_key("proj-1", "abc123", "C:\\docs\\损失 曲线 (final).PNG")
    assert key == "assets/proj-1/abc123_损失_曲线_final.png"
    # jpeg 规范成 jpg；同一个文件再传一次是另一个 key（正在引用旧素材的场景不受影响）。
    assert asset_key("p", "t", "a.jpeg").endswith("t_a.jpg")
    assert asset_key("p", "t1", "a.jpg") != asset_key("p", "t2", "a.jpg")
    # 文件名里的路径分隔符与特殊字符不会让 key 逃出素材目录。
    long_key = asset_key("p", "t", "x" * 300 + ".mp4")
    assert long_key.startswith("assets/p/t_") and long_key.count("/") == 2
    assert "../" not in long_key
    assert thumb_key_for("assets/p/t_a.jpg") == "assets/p/t_a_thumb.jpg"


def test_display_name_strips_paths_and_limits_length() -> None:
    assert display_name("/tmp/upload/图表.png") == "图表.png"
    assert display_name("C:\\Users\\me\\图表.png") == "图表.png"
    assert len(display_name("x" * 500 + ".png")) == 120
    assert display_name("  ") == "未命名素材"


def test_in_use_message_names_the_shots() -> None:
    error = assets.AssetInUseError(
        [
            SimpleNamespace(id="s2", title="过程演示", order_index=2),
            SimpleNamespace(id="s0", title="", order_index=0),
        ]
    )
    assert error.usages == [
        {"id": "s2", "title": "过程演示", "order": 2},
        {"id": "s0", "title": "", "order": 0},
    ]
    assert (
        "2 个分镜" in error.message
        and "03 过程演示" in error.message
        and "01 未命名分镜" in error.message
    )


# ---------------------------------------------------------------------------
# 上传编排
# ---------------------------------------------------------------------------


async def test_upload_stores_the_file_a_thumbnail_and_metadata(pipeline) -> None:
    storage, calls = pipeline
    session = _Session("proj-1")
    upload = _Upload("曲线.png", FILE_SIGNATURES["png"] + b"\x00" * 100)

    asset = await assets.create_asset(session, "proj-1", upload)

    assert session.added == [asset]
    assert asset.kind == "image" and asset.name == "曲线.png"
    # 即使探测结果里带时长，图片也不记时长。
    assert asset.duration is None
    assert asset.key.startswith("assets/proj-1/") and asset.key.endswith("_曲线.png")
    assert asset.src == "media://" + asset.key
    assert asset.thumb_key == thumb_key_for(asset.key)
    assert asset.thumb_url == f"/api/media/{asset.thumb_key}"
    assert (asset.content_type, asset.size, asset.width, asset.height) == (
        "image/png",
        108,
        640,
        480,
    )
    # 原文件与缩略图都进了对象存储，缩略图按 JPEG 返回；探测的是落盘后的那一份。
    assert set(storage.objects) == {asset.key, asset.thumb_key}
    assert storage.objects[asset.key][0] == FILE_SIGNATURES["png"] + b"\x00" * 100
    assert sorted(storage.content_types) == sorted(
        [(asset.key, "image/png"), (asset.thumb_key, "image/jpeg")]
    )
    assert calls["thumbnail"][2] == "image"


async def test_audio_uploads_have_duration_but_no_thumbnail(pipeline) -> None:
    storage, _ = pipeline
    asset = await assets.create_asset(
        _Session(), "proj-1", _Upload("voice.mp3", FILE_SIGNATURES["mp3"] + b"\x00" * 9)
    )

    assert asset.kind == "audio"
    assert (asset.thumb_key, asset.width, asset.height, asset.duration) == (None, None, None, 3.5)
    assert list(storage.objects) == [asset.key]
    assert storage.content_types == [(asset.key, "audio/mpeg")]


async def test_upload_rejects_bad_files_before_touching_storage(pipeline) -> None:
    storage, _ = pipeline

    async def rejected(filename: str, data: bytes, match: str) -> None:
        with pytest.raises(AssetValidationError, match=match):
            await assets.create_asset(_Session(), "proj-1", _Upload(filename, data))
        assert storage.objects == {}

    await rejected("script.exe", b"MZ\x90\x00" + b"\x00" * 10, "不支持的素材格式")
    await rejected("photo.png", FILE_SIGNATURES["mp4"], "与扩展名不符")
    await rejected("empty.png", b"", "空的")


async def test_oversized_upload_stops_reading_at_the_limit(monkeypatch) -> None:
    storage = _Storage()
    monkeypatch.setattr(assets, "get_storage", lambda: storage)
    small = replace(kind_for("big.mp4"), max_bytes=10 * 1024)
    monkeypatch.setattr(assets, "kind_for", lambda _filename: small)
    # 5 MB 的流、每块 1 MB：第一块就超过 10 KB 上限，立即停止，后面 4 MB 根本不读。
    upload = _Upload("big.mp4", b"\x00" * (5 * 1024 * 1024))

    with pytest.raises(assets.AssetTooLargeError, match="视频素材的大小上限"):
        await assets.create_asset(_Session(), "proj-1", upload)

    assert upload.reads == 1
    assert storage.objects == {}


# ---------------------------------------------------------------------------
# 探测与缩略图的命令行（不真正运行 FFmpeg）
# ---------------------------------------------------------------------------


def _fake_ffmpeg(monkeypatch, *, stdout: str = "", ok: bool = True, writes: bool = True):
    calls: list[list[str]] = []

    def fake_run(command, **_kwargs):
        calls.append(command)
        if ok and writes and command[-1].endswith(".jpg"):
            Path(command[-1]).write_bytes(b"jpeg")
        return SimpleNamespace(
            returncode=0 if ok else 1, stdout=stdout, stderr="boom" if not ok else ""
        )

    monkeypatch.setattr(assets.subprocess, "run", fake_run)
    monkeypatch.setattr(assets, "probe_media", REAL_PROBE)
    monkeypatch.setattr(assets, "make_thumbnail", REAL_THUMBNAIL)
    monkeypatch.setattr(
        assets, "get_settings", lambda: SimpleNamespace(ffmpeg_bin="ff", ffprobe_bin="fp")
    )
    return calls


def test_probe_media_reads_size_and_duration_from_ffprobe(monkeypatch, tmp_path) -> None:
    calls = _fake_ffmpeg(
        monkeypatch,
        stdout=json.dumps(
            {
                "streams": [{"codec_type": "audio"}, {"width": 1280, "height": 720}],
                "format": {"duration": "12.5"},
            }
        ),
    )

    info = assets.probe_media(tmp_path / "a.mp4")

    assert info == assets.MediaInfo(width=1280, height=720, duration=12.5)
    assert calls[0][0] == "fp" and "stream=width,height:format=duration" in calls[0]


def test_probe_media_failures_are_not_fatal(monkeypatch, tmp_path) -> None:
    _fake_ffmpeg(monkeypatch, stdout="not json", ok=False)
    assert assets.probe_media(tmp_path / "a.mp4") == assets.MediaInfo()
    # JPEG 的 format.duration 是 "0.000000"：图片没有时长，不能把 0 存下来。
    _fake_ffmpeg(
        monkeypatch,
        stdout=json.dumps(
            {"streams": [{"width": 720, "height": 1280}], "format": {"duration": "0.000000"}}
        ),
    )
    assert assets.probe_media(tmp_path / "a.jpg") == assets.MediaInfo(width=720, height=1280)
    _fake_ffmpeg(monkeypatch, stdout=json.dumps({"streams": [], "format": {"duration": "N/A"}}))
    assert assets.probe_media(tmp_path / "a.mp4") == assets.MediaInfo()


def test_thumbnail_command_seeks_only_for_video(monkeypatch, tmp_path) -> None:
    calls = _fake_ffmpeg(monkeypatch)

    out = tmp_path / "thumbs"
    assert assets.make_thumbnail(tmp_path / "a.png", out / "t.jpg", kind="image") is True
    assert assets.make_thumbnail(tmp_path / "a.mp4", out / "v.jpg", kind="video") is True

    image, video = calls[0], calls[1]
    assert "-ss" not in image and video[video.index("-ss") + 1] == "0.5"
    for command in (image, video):
        assert command[:1] == ["ff"] and "-frames:v" in command
        # 小图不放大，高度取偶数。
        assert "min(480\\,iw):-2" in command[command.index("-vf") + 1]
    # FFmpeg 失败、或者成功了却没产出文件：缩略图缺失，上传照常成功。
    _fake_ffmpeg(monkeypatch, ok=False)
    assert assets.make_thumbnail(tmp_path / "a.png", out / "t2.jpg", kind="image") is False
    _fake_ffmpeg(monkeypatch, writes=False)
    assert assets.make_thumbnail(tmp_path / "a.png", out / "t3.jpg", kind="image") is False
