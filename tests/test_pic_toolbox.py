"""Unit tests for pic_toolbox: AstrBot 4.30 local temp image paths, /调速 parsing, and image/GIF transforms."""

from __future__ import annotations

import importlib.util
import os
import sys
import types
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from PIL import Image


PLUGIN_ROOT = Path(__file__).resolve().parent.parent


def _load_plugin_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, types.ModuleType]:
    """Load pic_toolbox package with isolated astrbot stubs (no production path writes)."""
    comp_mod = types.ModuleType("astrbot.api.message_components")

    @dataclass
    class Plain:
        text: str

    @dataclass
    class ImageComp:
        file: str | None = None
        url: str | None = None
        path: str | None = None

    @dataclass
    class FileComp:
        name: str = ""
        file: str = ""
        url: str = ""

    @dataclass
    class At:
        qq: str | None = None
        target: str | None = None
        name: str | None = None

    @dataclass
    class Reply:
        chain: list[Any] | None = None

    comp_mod.Plain = Plain  # type: ignore[attr-defined]
    comp_mod.Image = ImageComp  # type: ignore[attr-defined]
    comp_mod.File = FileComp  # type: ignore[attr-defined]
    comp_mod.At = At  # type: ignore[attr-defined]
    comp_mod.Reply = Reply  # type: ignore[attr-defined]

    api_mod = types.ModuleType("astrbot.api")
    api_mod.message_components = comp_mod  # type: ignore[attr-defined]
    api_mod.logger = types.SimpleNamespace(
        debug=lambda *a, **kw: None,
        info=lambda *a, **kw: None,
        warning=lambda *a, **kw: None,
        error=lambda *a, **kw: None,
    )

    event_filter_mod = types.ModuleType("astrbot.api.event.filter")

    class EventMessageType:
        ALL = "all"

    event_filter_mod.EventMessageType = EventMessageType  # type: ignore[attr-defined]

    class _Filter:
        @staticmethod
        def event_message_type(_t: Any):
            return lambda fn: fn

    event_mod = types.ModuleType("astrbot.api.event")
    event_mod.filter = _Filter  # type: ignore[attr-defined]
    event_mod.AstrMessageEvent = object  # type: ignore[attr-defined]

    star_mod = types.ModuleType("astrbot.api.star")

    class Star:
        def __init__(self, context: Any = None) -> None:
            self.context = context

    star_mod.Context = object  # type: ignore[attr-defined]
    star_mod.Star = Star  # type: ignore[attr-defined]

    path_mod = types.ModuleType("astrbot.core.utils.astrbot_path")
    path_mod.get_astrbot_data_path = lambda: str(tmp_path / "astrbot_data")  # type: ignore[attr-defined]

    media_mod = types.ModuleType("astrbot.core.utils.media_utils")

    class _FakeMediaResolver:
        """Accepts local paths and file:// URIs just like AstrBot 4.30 MediaResolver."""

        def __init__(self, ref: str, media_type: str = "image") -> None:
            self.ref = ref
            self.media_type = media_type

        @asynccontextmanager
        async def as_path(self):
            from urllib.parse import unquote, urlparse
            from urllib.request import url2pathname

            text = str(self.ref)
            if text.startswith("file://"):
                local = Path(url2pathname(unquote(urlparse(text).path)))
            elif text.startswith(("http://", "https://")):
                raise AssertionError(f"Unexpected remote network fetch in local-path test: {text}")
            else:
                local = Path(text)
            if not local.is_file():
                raise FileNotFoundError(str(local))
            yield types.SimpleNamespace(path=local)

    media_mod.MediaResolver = _FakeMediaResolver  # type: ignore[attr-defined]

    for mod_name, mod_obj in (
        ("astrbot", types.ModuleType("astrbot")),
        ("astrbot.api", api_mod),
        ("astrbot.api.message_components", comp_mod),
        ("astrbot.api.event", event_mod),
        ("astrbot.api.event.filter", event_filter_mod),
        ("astrbot.api.star", star_mod),
        ("astrbot.core", types.ModuleType("astrbot.core")),
        ("astrbot.core.utils", types.ModuleType("astrbot.core.utils")),
        ("astrbot.core.utils.astrbot_path", path_mod),
        ("astrbot.core.utils.media_utils", media_mod),
    ):
        monkeypatch.setitem(sys.modules, mod_name, mod_obj)

    pkg_name = "pic_toolbox_test_pkg"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(PLUGIN_ROOT)]  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, pkg_name, pkg)

    spec = importlib.util.spec_from_file_location(f"{pkg_name}.main", PLUGIN_ROOT / "main.py")
    assert spec is not None and spec.loader is not None
    main_mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, f"{pkg_name}.main", main_mod)
    spec.loader.exec_module(main_mod)
    return main_mod, comp_mod


class _FakeEvent:
    def __init__(
        self,
        message_str: str,
        components: list[Any],
        sender_id: str = "10001",
        *,
        self_id: str | None = None,
        extras: dict[str, Any] | None = None,
    ) -> None:
        self.message_str = message_str
        self._components = components
        self._sender_id = sender_id
        self._self_id = self_id
        self._extras = dict(extras or {})
        self.stopped = False

    def get_messages(self) -> list[Any]:
        return list(self._components)

    def get_sender_id(self) -> str:
        return self._sender_id

    def get_self_id(self) -> str | None:
        return self._self_id

    def get_extra(self, key: str, default: Any = None) -> Any:
        return self._extras.get(key, default)

    def stop_event(self) -> None:
        self.stopped = True

    def plain_result(self, text: str) -> dict[str, Any]:
        return {"kind": "plain", "text": text}

    def chain_result(self, chain: list[Any]) -> dict[str, Any]:
        return {"kind": "chain", "chain": chain}


def _make_sample_png(path: Path) -> Path:
    im = Image.new("RGBA", (32, 24), (10, 40, 200, 255))
    im.save(path, "PNG")
    return path


def _make_sample_gif(path: Path, *, frames: int = 4, duration_ms: int = 100) -> Path:
    imgs = []
    for i in range(frames):
        im = Image.new("RGBA", (24, 24), (20, 40, 80, 255))
        # Paint a moving distinct colored square so GIF optimizer keeps every frame separate
        x0 = (i * 5) % 16
        for x in range(x0, x0 + 6):
            for y in range(4, 14):
                im.putpixel((x, y), (240, 40 + i * 40, 30, 255))
        imgs.append(im)
    imgs[0].save(
        path,
        save_all=True,
        append_images=imgs[1:],
        duration=[duration_ms] * frames,
        loop=0,
    )
    return path


@pytest.mark.asyncio
async def test_local_temp_image_paths_work_without_http_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AstrBot 4.30 localized temp paths (bare path, path attr, Reply chain, file:// URI) succeed."""
    main_mod, Comp = _load_plugin_module(tmp_path, monkeypatch)
    scheduled: list[str] = []
    monkeypatch.setattr(main_mod, "_schedule_cleanup", lambda p, delay=10.0: scheduled.append(p))

    plugin = main_mod.PicToolboxPlugin(context=object(), config={"match_mode": False})
    local_img = _make_sample_png(tmp_path / "media_image_430.png")

    # 1. Image with expired remote url + valid localized `file` temp path -> prefers local file (0 HTTP!)
    ev1 = _FakeEvent(
        "反色",
        [Comp.Image(url="https://expired.qq.invalid/img", file=str(local_img))],
    )
    out1 = [r async for r in plugin.handle_all_commands(ev1)]
    assert ev1.stopped is True
    assert len(out1) == 1 and out1[0]["kind"] == "chain"
    out_file1 = Path(out1[0]["chain"][0].file)
    assert out_file1.is_file()
    with Image.open(out_file1) as res_im:
        # Inverted (10, 40, 200) -> (245, 215, 55)
        assert res_im.convert("RGB").getpixel((0, 0)) == (245, 215, 55)

    # 2. Reply carrying Image with ONLY `path` set (AstrBot 4.30 pattern)
    ev2 = _FakeEvent(
        "/左右翻转",
        [Comp.Reply(chain=[Comp.Image(path=str(local_img))])],
    )
    out2 = [r async for r in plugin.handle_all_commands(ev2)]
    assert ev2.stopped is True
    assert len(out2) == 1 and Path(out2[0]["chain"][0].file).is_file()

    # 3. file:// URI (including space in path) preferred over expired remote url, and /提取 preserves file
    spaced_img = _make_sample_png(tmp_path / "temp folder" / "media image 430.png" if (tmp_path / "temp folder").mkdir(exist_ok=True) or True else tmp_path / "fallback.png")
    ev3 = _FakeEvent(
        "/提取",
        [Comp.Image(url="https://expired.qq.invalid/img", file=spaced_img.as_uri())],
    )
    out3 = [r async for r in plugin.handle_all_commands(ev3)]
    assert ev3.stopped is True
    assert len(out3) == 1 and Path(out3[0]["chain"][0].file).is_file()
    assert len(scheduled) == 3


@pytest.mark.asyncio
async def test_gif_speed_slash_and_leading_at_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`/调速 0.5` and `@bot /调速 2.0` both trigger properly and adjust GIF frame duration."""
    main_mod, Comp = _load_plugin_module(tmp_path, monkeypatch)
    monkeypatch.setattr(main_mod, "_schedule_cleanup", lambda p, delay=10.0: None)

    plugin = main_mod.PicToolboxPlugin(context=object(), config={"match_mode": False})
    gif_path = _make_sample_gif(tmp_path / "media_image_anim.gif", frames=4, duration_ms=100)

    # 1. `/调速 0.5` triggers even when match_mode=False
    ev_slow = _FakeEvent("/调速 0.5", [Comp.Image(file=str(gif_path))])
    out_slow = [r async for r in plugin.handle_all_commands(ev_slow)]
    assert ev_slow.stopped is True
    assert len(out_slow) == 1 and out_slow[0]["kind"] == "chain"
    slow_file = Path(out_slow[0]["chain"][0].file)
    assert slow_file.is_file()
    with Image.open(slow_file) as im_slow:
        assert im_slow.info.get("duration") == 200  # 100ms / 0.5 = 200ms

    # 2. `@bot /调速 2.0` must NOT drop the speed argument "2.0"
    ev_at_fast = _FakeEvent(
        "@bot /调速 2.0",
        [Comp.At(qq="99999"), Comp.Image(file=str(gif_path))],
    )
    out_fast = [r async for r in plugin.handle_all_commands(ev_at_fast)]
    assert ev_at_fast.stopped is True
    assert len(out_fast) == 1 and out_fast[0]["kind"] == "chain"
    fast_file = Path(out_fast[0]["chain"][0].file)
    assert fast_file.is_file()
    with Image.open(fast_file) as im_fast:
        assert im_fast.info.get("duration") == 50  # 100ms / 2.0 = 50ms

    # 3. Bare `调速 0.5` without `/` is ignored when match_mode=False
    ev_bare = _FakeEvent("调速 0.5", [Comp.Image(file=str(gif_path))])
    out_bare = [r async for r in plugin.handle_all_commands(ev_bare)]
    assert ev_bare.stopped is False
    assert out_bare == []

    # 4. Out-of-range speed returns user-friendly validation message
    ev_bad = _FakeEvent("/调速 9.9", [Comp.Image(file=str(gif_path))])
    out_bad = [r async for r in plugin.handle_all_commands(ev_bad)]
    assert len(out_bad) == 1 and out_bad[0]["kind"] == "plain" and "0.3 ~ 5.0" in out_bad[0]["text"]


@pytest.mark.asyncio
async def test_grid_rotate_mirror_and_zero_frame_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main_mod, Comp = _load_plugin_module(tmp_path, monkeypatch)
    monkeypatch.setattr(main_mod, "_schedule_cleanup", lambda p, delay=10.0: None)

    plugin = main_mod.PicToolboxPlugin(context=object(), config={"match_mode": True})
    png_path = _make_sample_png(tmp_path / "sample.png")
    gif_path = _make_sample_gif(tmp_path / "sample.gif")

    for cmd, src in (
        ("四宫格", png_path),
        ("九宫格", gif_path),
        ("顺时针", png_path),
        ("逆时针", gif_path),
        ("左对称", png_path),
        ("下对称", gif_path),
    ):
        ev = _FakeEvent(cmd, [Comp.Image(file=str(src))])
        res = [r async for r in plugin.handle_all_commands(ev)]
        assert ev.stopped is True, f"{cmd} did not trigger"
        assert len(res) == 1 and Path(res[0]["chain"][0].file).is_file()

    # Source file handles must be closed on Windows so deleting temp inputs never raises PermissionError
    png_path.unlink()
    gif_path.unlink()


def _make_sample_animated_webp(path: Path) -> Path:
    """Create a 3-frame transparent RGBA animated WebP with a moving triangle in non-overlapping positions."""
    positions = [(2, 2, (255, 0, 0, 255)), (14, 2, (0, 255, 0, 255)), (2, 14, (0, 0, 255, 255))]
    frames = []
    for x0, y0, color in positions:
        im = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        for x in range(x0, x0 + 6):
            for y in range(y0, y0 + 6):
                if (x - x0) + (y - y0) < 8:
                    im.putpixel((x, y), color)
        frames.append(im)
    frames[0].save(
        path,
        "WEBP",
        save_all=True,
        append_images=frames[1:],
        duration=[120, 120, 120],
        loop=0,
        lossless=True,
    )
    return path


@pytest.mark.asyncio
async def test_meme_generators_close_animated_handles_without_winerror32(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """petpet/shoot/do/lash/behead release animated GIF/WebP handles immediately and clean output on error."""
    main_mod, Comp = _load_plugin_module(tmp_path, monkeypatch)
    from pic_toolbox_test_pkg.meme import behead, do, lash, petpet, shoot

    # Single-input generators on multi-frame GIF & animated WebP
    for name, fn in (
        ("petpet", petpet.generate_petpet),
        ("shoot", shoot.generate_shoot),
        ("behead", behead.generate_behead),
    ):
        gif_in = _make_sample_gif(tmp_path / f"{name}_in.gif")
        webp_in = _make_sample_animated_webp(tmp_path / f"{name}_in.webp")
        out_gif = tmp_path / f"{name}_from_gif.gif"
        out_webp = tmp_path / f"{name}_from_webp.gif"
        fn(str(gif_in), str(out_gif))
        fn(str(webp_in), str(out_webp))
        assert out_gif.is_file() and out_webp.is_file()
        # Must unlink immediately on Windows without gc.collect() (0 WinError 32)
        gif_in.unlink()
        webp_in.unlink()

    # Dual-input generators on multi-frame GIF & animated WebP
    for name, fn in (("do", do.generate_do), ("lash", lash.generate_lash)):
        c_in = _make_sample_gif(tmp_path / f"{name}_c.gif")
        t_in = _make_sample_animated_webp(tmp_path / f"{name}_t.webp")
        out_file = tmp_path / f"{name}_out.gif"
        fn(str(c_in), str(t_in), str(out_file))
        assert out_file.is_file()
        c_in.unlink()
        t_in.unlink()

    # If MediaResolver.as_path() raises while exiting, output_path must be removed (0 leaked files)
    sample_png = _make_sample_png(tmp_path / "cleanup_probe.png")

    class _FailOnExitResolver:
        def __init__(self, ref: str, media_type: str = "image") -> None:
            self.ref = ref

        @asynccontextmanager
        async def as_path(self):
            yield types.SimpleNamespace(path=sample_png)
            raise PermissionError("simulated cleanup failure")

    monkeypatch.setattr(main_mod, "MediaResolver", _FailOnExitResolver)
    plugin = main_mod.PicToolboxPlugin(context=object(), config={"match_mode": False})
    ev = _FakeEvent("/反色", [Comp.Image(file=str(sample_png))])
    res = [r async for r in plugin.handle_all_commands(ev)]
    assert len(res) == 1 and res[0]["kind"] == "plain"
    leftover = list(Path(main_mod.TMP_DIR).glob("pt_out_*"))
    assert leftover == []


@pytest.mark.asyncio
async def test_leading_and_trailing_at_mentions_preserve_command_and_args(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`@bot /调速 0.5 @someone` and `@bot /反色 @target` preserve command and target."""
    main_mod, Comp = _load_plugin_module(tmp_path, monkeypatch)
    monkeypatch.setattr(main_mod, "_schedule_cleanup", lambda p, delay=10.0: None)

    plugin = main_mod.PicToolboxPlugin(context=object(), config={"match_mode": False})
    gif_path = _make_sample_gif(tmp_path / "dual_at.gif", frames=4, duration_ms=100)

    # 1. `@bot /调速 0.5 @someone`
    ev1 = _FakeEvent(
        "@bot /调速 0.5 @someone",
        [Comp.At(qq="10000"), Comp.At(qq="20000"), Comp.Image(file=str(gif_path))],
        self_id="10000",
    )
    out1 = [r async for r in plugin.handle_all_commands(ev1)]
    assert ev1.stopped is True
    assert len(out1) == 1 and out1[0]["kind"] == "chain"
    with Image.open(out1[0]["chain"][0].file) as im:
        assert im.info.get("duration") == 200

    # 2. `@bot /反色 @target` extracts command "/反色" and targets non-bot @target (qq=20000)
    captured_refs: list[str] = []

    async def _fake_download(self, event, image_ref, processor, label, **kwargs):
        captured_refs.append(image_ref)
        yield event.plain_result(f"ok:{label}")

    monkeypatch.setattr(main_mod.PicToolboxPlugin, "_download_and_process", _fake_download)

    ev2 = _FakeEvent(
        "@bot /反色 @target",
        [Comp.At(qq="10000", name="bot"), Comp.At(qq="20000", name="target")],
        self_id="10000",
    )
    out2 = [r async for r in plugin.handle_all_commands(ev2)]
    assert ev2.stopped is True
    assert out2 == [{"kind": "plain", "text": "ok:反色"}]
    assert captured_refs == [main_mod.QQ_AVATAR_URL.format(qq="20000")]

    # 3. Spaced bot nickname via Comp.At.name: `@My Bot /左右翻转 @Target User`
    ev3 = _FakeEvent(
        "@My Bot /左右翻转 @Target User",
        [Comp.At(qq="10000", name="My Bot"), Comp.At(qq="30000", name="Target User")],
        self_id="10000",
    )
    out3 = [r async for r in plugin.handle_all_commands(ev3)]
    assert ev3.stopped is True
    assert out3 == [{"kind": "plain", "text": "ok:左右翻转"}]
    assert captured_refs[-1] == main_mod.QQ_AVATAR_URL.format(qq="30000")


@pytest.mark.asyncio
async def test_gif_speed_invalid_args_stop_event_and_wake_prefix_slash_compat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Invalid /调速 args stop event; wake_prefix=['/'] stripped prefix still triggers."""
    main_mod, Comp = _load_plugin_module(tmp_path, monkeypatch)
    monkeypatch.setattr(main_mod, "_schedule_cleanup", lambda p, delay=10.0: None)

    plugin = main_mod.PicToolboxPlugin(context=object(), config={"match_mode": False})
    gif_path = _make_sample_gif(tmp_path / "speed_err.gif", frames=4, duration_ms=100)
    png_path = _make_sample_png(tmp_path / "wake_prefix.png")

    for bad_cmd in (
        "/调速 9.9",
        "/调速 0.1",
        "/调速 1.2.3",
        "/调速 -1",
        "/调速 abc",
        "/调速 0.5 2",
        "/调速 nan",
    ):
        ev = _FakeEvent(bad_cmd, [Comp.Image(file=str(gif_path))])
        out = [r async for r in plugin.handle_all_commands(ev)]
        assert ev.stopped is True, f"{bad_cmd} must call stop_event() to avoid LLM double-reply"
        assert len(out) == 1 and out[0]["kind"] == "plain", f"{bad_cmd} must return error message"

    # AstrBot wake_prefix=["/"] stripped leading "/" into event extra `_consumed_wake_prefix`
    ev_wp_flip = _FakeEvent(
        "左右翻转",
        [Comp.Image(file=str(png_path))],
        extras={"_consumed_wake_prefix": "/"},
    )
    out_wp_flip = [r async for r in plugin.handle_all_commands(ev_wp_flip)]
    assert ev_wp_flip.stopped is True
    assert len(out_wp_flip) == 1 and Path(out_wp_flip[0]["chain"][0].file).is_file()

    ev_wp_speed = _FakeEvent(
        "调速 0.5",
        [Comp.Image(file=str(gif_path))],
        extras={"_consumed_wake_prefix": "/"},
    )
    out_wp_speed = [r async for r in plugin.handle_all_commands(ev_wp_speed)]
    assert ev_wp_speed.stopped is True
    assert len(out_wp_speed) == 1 and Path(out_wp_speed[0]["chain"][0].file).is_file()

    # Without _consumed_wake_prefix and without `/`, bare command stays ignored when match_mode=False
    ev_no_slash = _FakeEvent("左右翻转", [Comp.Image(file=str(png_path))])
    assert [r async for r in plugin.handle_all_commands(ev_no_slash)] == []
    assert ev_no_slash.stopped is False


@pytest.mark.asyncio
async def test_animated_webp_grid_no_ghosting_and_two_slash_file_uri(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Animated WebP keeps animation in grid.py without ghosting; file://C:/... keeps drive letter."""
    main_mod, Comp = _load_plugin_module(tmp_path, monkeypatch)
    monkeypatch.setattr(main_mod, "_schedule_cleanup", lambda p, delay=10.0: None)
    from pic_toolbox_test_pkg.meme import gif_utils, grid

    webp_path = _make_sample_animated_webp(tmp_path / "anim_transparent.webp")

    # 1. unfold_frames must NOT smear frame 0 onto frame 1 for animated WebP
    with Image.open(webp_path) as im:
        frames, durations = gif_utils.unfold_frames(im)
    assert len(frames) == 3
    assert durations == [120, 120, 120]
    # Frame 0: red at (3,3), transparent at (15,3)
    assert frames[0].getpixel((3, 3))[3] > 200 and frames[0].getpixel((3, 3))[0] > 200
    assert frames[0].getpixel((15, 3))[3] == 0
    # Frame 1: transparent at (3,3) (NO ghosting from frame 0!), green at (15,3)
    assert frames[1].getpixel((3, 3))[3] == 0
    assert frames[1].getpixel((15, 3))[3] > 200 and frames[1].getpixel((15, 3))[1] > 200
    # Frame 2: transparent at (3,3) and (15,3), blue at (3,15)
    assert frames[2].getpixel((3, 3))[3] == 0
    assert frames[2].getpixel((15, 3))[3] == 0
    assert frames[2].getpixel((3, 15))[3] > 200 and frames[2].getpixel((3, 15))[2] > 200

    # 2. grid.py treats animated WebP as animated GIF output, preserves 3 frames without ghosting
    assert grid.out_suffix(str(webp_path)) == ".gif"
    grid_out = tmp_path / "webp_grid_2x2.gif"
    grid.grid_2x2(str(webp_path), str(grid_out))
    assert grid_out.is_file()
    with Image.open(grid_out) as out_im:
        assert getattr(out_im, "is_animated", False) is True
        assert getattr(out_im, "n_frames", 1) == 3
        out_frames, _ = gif_utils.unfold_frames(out_im)
    # In 2x2 grid of 24x24 (each tile 12x12):
    # Frame 0 triangle at (2..7, 2..7) -> tile (1..3, 1..3), Frame 1 at (14..19, 2..7) -> tile (7..9, 1..3)
    assert out_frames[1].getpixel((1, 1))[3] == 0  # Frame 0 position cleared (no ghosting)
    assert out_frames[1].getpixel((7, 1))[3] > 200 and out_frames[1].getpixel((7, 1))[1] > 150

    # 3. Two-slash Windows file://C:/... URI preserves drive letter and works end-to-end
    png_path = _make_sample_png(tmp_path / "two_slash_test.png")
    posix_str = png_path.resolve().as_posix()  # e.g. "C:/Users/.../two_slash_test.png"
    two_slash_uri = f"file://{posix_str}"
    picked = main_mod.PicToolboxPlugin._pick_image_ref(
        Comp.Image(url="https://expired.qq.invalid/img", file=two_slash_uri)
    )
    assert picked is not None and Path(picked).resolve() == png_path.resolve()

    plugin = main_mod.PicToolboxPlugin(context=object(), config={"match_mode": False})
    ev = _FakeEvent("/反色", [Comp.Image(url="https://expired.qq.invalid/img", file=two_slash_uri)])
    out = [r async for r in plugin.handle_all_commands(ev)]
    assert ev.stopped is True
    assert len(out) == 1 and Path(out[0]["chain"][0].file).is_file()

    # Unlink animated WebP immediately on Windows (0 handle leaks)
    webp_path.unlink()
