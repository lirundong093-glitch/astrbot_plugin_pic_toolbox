"""图片处理工具箱：反色、调速、@用户反色（参照 pic_mirror 的指令解析模式）"""

import asyncio
import os
import re
import time
import uuid
from PIL import Image
from urllib.parse import unquote, urlparse

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.event.filter import EventMessageType
from astrbot.api.star import Context, Star
from pathlib import Path
from astrbot.core.utils.astrbot_path import get_astrbot_data_path

from .meme import gif_speed, invert, flip, petpet, mirror, shoot, do, lash, behead, rotate

QQ_AVATAR_URL = "http://q1.qlogo.cn/g?b=qq&nk={qq}&s=640"
TMP_DIR = Path(get_astrbot_data_path()) / "plugin_data" / "pic_toolbox"
os.makedirs(TMP_DIR, exist_ok=True)

# ── 工具函数 ────────────────────────────────────

def _download_sync(url: str, path: str) -> bool:
    import requests
    import shutil

    try:
        source = str(url)

        # AstrBot/QQ 适配器有时会把图片（尤其是表情包/GIF）落到本地临时目录，
        # Comp.Image.file 里拿到的是类似 /root/data/temp/media_image_xxx.gif 的本地路径。
        # 这种路径不能交给 requests.get()，否则会报 “No scheme supplied”。
        if os.path.exists(source):
            shutil.copyfile(source, path)
            return True

        parsed = urlparse(source)
        if parsed.scheme == "file":
            local_path = _local_reference_to_path(source)
            if not local_path.exists():
                raise FileNotFoundError(local_path)
            shutil.copyfile(str(local_path), path)
            return True

        if not parsed.scheme:
            raise ValueError(f"本地图片文件不存在或不可访问: {source}")
        if parsed.scheme not in ("http", "https"):
            raise ValueError(f"不支持的图片来源协议: {parsed.scheme}")

        r = requests.get(source, timeout=30, headers={"User-Agent": "AstrBot/pic_toolbox"})
        r.raise_for_status()
        with open(path, "wb") as f:
            f.write(r.content)
        return True
    except Exception as e:
        logger.error(f"[pic_toolbox] 获取图片失败: {e}")
        return False

def _local_reference_to_path(file_path: str) -> Path:
    """将普通路径或 file URI 转换为本地路径。"""
    if not isinstance(file_path, str):
        raise ValueError("本地路径必须是字符串")

    parsed = urlparse(file_path)
    if parsed.scheme.lower() != "file":
        return Path(file_path)

    netloc = unquote(parsed.netloc or "")
    path = unquote(parsed.path or "")
    if re.fullmatch(r"[A-Za-z]:", netloc):
        return Path(f"{netloc}{path}")
    if re.match(r"^/[A-Za-z]:/", path):
        path = path[1:]
    if netloc and netloc.lower() != "localhost":
        path = f"//{netloc}{path}"
    return Path(path)

def _is_gif(path: str) -> bool:
    try:
        with Image.open(path) as im:
            return getattr(im, "is_animated", False)
    except Exception:
        return path.lower().endswith(".gif")


# ── 插件主体 ─────────────────────────────────────

class PicToolboxPlugin(Star):
    def __init__(self, context: Context, config: dict = None):
        super().__init__(context)
        if config is None:
            config = {}
        self._enable_at_avatar = config.get("enable_at_avatar", True)
        self._match_mode = config.get("match_mode", False)
        self._gif_speed_allow_frame_drop = config.get("gif_speed_allow_frame_drop", False)
        # 启动时清理旧临时文件（进程崩溃残留）
        self._cleanup_stale_tempfiles()

    # ── 参照 pic_mirror 的指令解析 ─────────────
    @filter.event_message_type(EventMessageType.ALL)
    async def handle_all_commands(self, event: AstrMessageEvent):
        """手动解析 @用户 指令 或 指令 @用户，避免 / 前缀和 @ 标记冲突。"""
        msg = event.message_str.strip()

        # 解析指令和 @ 目标（参照 pic_mirror 两阶段解析）
        actual_cmd = msg
        at_qq = self._extract_at_qq(event)

        if " @" in msg:
            parts = msg.split("@", 1)
            actual_cmd = parts[0].strip()
        elif msg.startswith("@"):
            parts = msg.split(None, 2)
            if len(parts) >= 2:
                actual_cmd = parts[1].strip()

        # 去掉可能的前导 /
        cmd_text = actual_cmd.lstrip("/").strip()

        # ── 反色 ────────────────────────────
        if cmd_text == "反色":
            image_url = None

            # 头像：@用户
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)

            # 引用/直接图片
            if not image_url:
                image_url = self._extract_image_url(event)

            if not image_url:
                return

            event.stop_event()
            async for r in self._download_and_process(event, image_url, invert.invert_image, "反色"):
                yield r
            return

        # ── 左右翻转 ─────────────────────────
        if cmd_text == "左右翻转":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return

            image_url = None
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_url:
                image_url = self._extract_image_url(event)
            if not image_url:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_url, flip.flip_horizontal, "左右翻转"):
                yield r
            return

        # ── 上下翻转 ─────────────────────────
        if cmd_text == "上下翻转":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return

            image_url = None
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_url:
                image_url = self._extract_image_url(event)
            if not image_url:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_url, flip.flip_vertical, "上下翻转"):
                yield r
            return

        # ── 顺时针 ─────────────────────────
        if cmd_text == "顺时针":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return

            image_url = None
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_url:
                image_url = self._extract_image_url(event)
            if not image_url:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_url, rotate.rotate_clockwise, "顺时针"):
                yield r
            return

        # ── 逆时针 ─────────────────────────
        if cmd_text == "逆时针":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return

            image_url = None
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_url:
                image_url = self._extract_image_url(event)
            if not image_url:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_url, rotate.rotate_counterclockwise, "逆时针"):
                yield r
            return

        # ── 左对称 ───────────────────────────
        if cmd_text == "左对称":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return
            image_url = None
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_url:
                image_url = self._extract_image_url(event)
            if not image_url:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_url, mirror.mirror_left, "左对称"):
                yield r
            return

        # ── 右对称 ───────────────────────────
        if cmd_text == "右对称":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return
            image_url = None
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_url:
                image_url = self._extract_image_url(event)
            if not image_url:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_url, mirror.mirror_right, "右对称"):
                yield r
            return

        # ── 上对称 ───────────────────────────
        if cmd_text == "上对称":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return
            image_url = None
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_url:
                image_url = self._extract_image_url(event)
            if not image_url:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_url, mirror.mirror_top, "上对称"):
                yield r
            return

        # ── 下对称 ───────────────────────────
        if cmd_text == "下对称":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return
            image_url = None
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_url:
                image_url = self._extract_image_url(event)
            if not image_url:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_url, mirror.mirror_bottom, "下对称"):
                yield r
            return

        # ── 摸头 ────────────────────────────
        if cmd_text == "摸头":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return

            image_url = None
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_url:
                image_url = self._extract_image_url(event)
            if not image_url:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_url, petpet.generate_petpet, "摸头"):
                yield r
            return

        # ── 发射 ────────────────────────────
        if cmd_text == "发射":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return
            image_url = None
            if at_qq and self._enable_at_avatar:
                image_url = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_url:
                image_url = self._extract_image_url(event)
            if not image_url:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_url, shoot.generate_shoot, "发射"):
                yield r
            return

        # ── 操你（双头像）─────────────────────
        if cmd_text == "操你":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return
            if not at_qq:
                yield event.plain_result("请 @ 一个目标！")
                return
            event.stop_event()
            async for r in self._dual_avatar(event, at_qq, do.generate_do):
                yield r
            return

        # ── 抽你（双头像）─────────────────────
        if cmd_text == "抽你":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return
            if not at_qq:
                yield event.plain_result("请 @ 一个目标！")
                return
            event.stop_event()
            async for r in self._dual_avatar(event, at_qq, lash.generate_lash):
                yield r
            return

        # ── 杀（单头像）─────────────────────
        if cmd_text == "杀":
            if not self._match_mode and not actual_cmd.startswith("/"):
                return
            if not at_qq or not self._enable_at_avatar:
                return
            event.stop_event()
            image_url = QQ_AVATAR_URL.format(qq=at_qq)
            async for r in self._download_and_process(event, image_url, behead.generate_behead, "杀"):
                yield r
            return

        # ── 调速（需精准匹配模式 或 显式 /）──
        speed_match = re.match(r"^调速\s+([\d.]+)$", actual_cmd)
        if speed_match:
            if not self._match_mode and not actual_cmd.startswith("/"):
                return
            image_url = self._extract_image_url(event)
            if not image_url:
                return
            try:
                speed = gif_speed.parse_speed(speed_match.group(1))
            except ValueError as e:
                yield event.plain_result(str(e))
                return
            event.stop_event()
            allow_drop = self._gif_speed_allow_frame_drop
            speed_result = {"warning": None}
            def proc(inp, out):
                _, actual_speed, warning = gif_speed.adjust_gif_speed(
                    inp, out, speed, allow_frame_drop=allow_drop
                )
                speed_result["warning"] = warning
            async for r in self._download_and_process(
                event, image_url, proc, "调速",
                get_prefix=lambda: speed_result["warning"],
            ):
                yield r

    # ── 从组件提取 ────────────────────────────
    @staticmethod
    def _extract_at_qq(event: AstrMessageEvent) -> str | None:
        for comp in event.get_messages():
            if isinstance(comp, Comp.At):
                for attr in ("qq", "target", "user_id", "id"):
                    qq = getattr(comp, attr, None)
                    if qq:
                        return str(qq)
        return None

    @staticmethod
    def _extract_image_url(event: AstrMessageEvent) -> str | None:
        for comp in event.get_messages():
            if isinstance(comp, Comp.Reply):
                chain = getattr(comp, "chain", None) or []
                for rc in chain:
                    if isinstance(rc, Comp.Image):
                        source = PicToolboxPlugin._extract_from_image_component(rc, event)
                        if source:
                            return source
        for comp in event.get_messages():
            if isinstance(comp, Comp.Image):
                source = PicToolboxPlugin._extract_from_image_component(comp, event)
                if source:
                    return source
        return None

    @staticmethod
    def _extract_from_image_component(component: Comp.Image, event=None) -> str | None:
        # AstrBot 4.26.0+ 会将媒体落到本地，并把路径放入 path/file。
        for attr_name in ["path", "file", "url", "data", "content"]:
            if hasattr(component, attr_name):
                attr_value = getattr(component, attr_name)
                if isinstance(attr_value, str) and attr_value:
                    return PicToolboxPlugin._recover_original_gif(event, attr_value)
        return None

    @staticmethod
    def _get_trusted_event_media_paths(event) -> list[str]:
        """获取 AstrBot 为当前事件登记的临时媒体路径。"""
        paths = getattr(event, "_temporary_local_files", None)
        if not isinstance(paths, (list, tuple, set)):
            return []
        return [str(path) for path in paths if isinstance(path, (str, Path))]

    @staticmethod
    def _recover_original_gif(event, source: str) -> str:
        """在 AstrBot 4.26.0 的 JPEG 预处理结果前找回原始 GIF。"""
        if event is None:
            return source

        try:
            source_path = _local_reference_to_path(source)
        except (OSError, ValueError):
            return source

        if (
            source_path.suffix.lower() not in {".jpg", ".jpeg"}
            or not source_path.name.startswith("media_image_")
        ):
            return source

        tracked_paths = PicToolboxPlugin._get_trusted_event_media_paths(event)
        try:
            source_resolved = source_path.resolve()
        except OSError:
            return source

        for index, tracked in enumerate(tracked_paths):
            try:
                tracked_path = _local_reference_to_path(tracked).resolve()
                if tracked_path != source_resolved or index == 0:
                    continue
                original_path = _local_reference_to_path(tracked_paths[index - 1]).resolve()
                if not original_path.is_file():
                    return source
                with original_path.open("rb") as file:
                    if file.read(6) in {b"GIF87a", b"GIF89a"}:
                        logger.debug("[pic_toolbox] 从 AstrBot 临时文件记录中恢复原始 GIF")
                        return str(original_path)
            except OSError:
                return source

        return source

    async def _download_and_process(self, event: AstrMessageEvent,
                                     image_url: str, processor, label: str,
                                     get_prefix=None):
        uid = uuid.uuid4().hex[:8]  # 每次请求唯一标识，避免并发冲突
        input_path = os.path.join(TMP_DIR, f"pt_in_{os.getpid()}_{uid}.tmp")
        output_path = None
        loop = asyncio.get_event_loop()
        ok = await loop.run_in_executor(None, _download_sync, image_url, input_path)
        if not ok:
            try:
                os.remove(input_path)
            except OSError:
                pass
            yield event.plain_result("图片下载失败，请稍后重试。")
            return

        ext = ".gif" if _is_gif(input_path) else ".png"
        output_path = os.path.join(TMP_DIR, f"pt_out_{os.getpid()}_{uid}{ext}")

        try:
            await loop.run_in_executor(None, processor, input_path, output_path)
        except Exception as e:
            logger.error(f"[pic_toolbox] {label} 失败: {e}")
            try:
                os.remove(output_path)
            except OSError:
                pass
            yield event.plain_result(f"处理失败: {e}")
            return
        finally:
            try:
                os.remove(input_path)
            except OSError:
                pass

        if get_prefix:
            prefix_text = get_prefix()
        else:
            prefix_text = None
        if prefix_text:
            yield event.chain_result([
                Comp.Plain(prefix_text + "\n"),
                Comp.Image(file=str(output_path)),
            ])
        else:
            yield event.chain_result([Comp.Image(file=str(output_path))])
        # 延迟 10s 后清理输出文件（给 QQ 足够时间上传）
        out = output_path
        async def _cleanup():
            await asyncio.sleep(10)
            try:
                os.remove(out)
                logger.debug(f"[pic_toolbox] 清理临时文件: {os.path.basename(out)}")
            except OSError:
                pass
        asyncio.ensure_future(_cleanup())

    async def _dual_avatar(self, event: AstrMessageEvent, at_qq: str, processor):
        """双头像处理：指令者 + 被 @ 者。"""
        sender_qq = event.get_sender_id()
        loop = asyncio.get_event_loop()
        uid = uuid.uuid4().hex[:8]
        c_path = os.path.join(TMP_DIR, f"pt_da_c_{os.getpid()}_{uid}.png")
        t_path = os.path.join(TMP_DIR, f"pt_da_t_{os.getpid()}_{uid}.png")
        o_path = os.path.join(TMP_DIR, f"pt_da_o_{os.getpid()}_{uid}.gif")

        def _clean_inputs():
            for p in (c_path, t_path):
                try:
                    os.remove(p)
                except OSError:
                    pass

        ok1 = await loop.run_in_executor(None, _download_sync, QQ_AVATAR_URL.format(qq=sender_qq), c_path)
        ok2 = await loop.run_in_executor(None, _download_sync, QQ_AVATAR_URL.format(qq=at_qq), t_path)
        if ok1 and ok2:
            try:
                processor(c_path, t_path, o_path)
                yield event.chain_result([Comp.Image(file=str(o_path))])
            except Exception as e:
                yield event.plain_result(f"失败: {e}")
                try:
                    os.remove(o_path)
                except OSError:
                    pass
            _clean_inputs()
            out = o_path
            async def _cleanup():
                await asyncio.sleep(10)
                try:
                    os.remove(out)
                    logger.debug(f"[pic_toolbox] 清理临时文件: {os.path.basename(out)}")
                except OSError:
                    pass
            asyncio.ensure_future(_cleanup())
        else:
            _clean_inputs()
            yield event.plain_result("下载失败")

    @staticmethod
    def _cleanup_stale_tempfiles():
        """清除进程崩溃后残留的旧临时文件（超过 1 小时的）。"""
        import time
        now = time.time()
        cutoff = now - 3600
        try:
            for fname in os.listdir(TMP_DIR):
                if fname.startswith("pt_") and not fname.endswith((".py", ".pyc")):
                    fpath = os.path.join(TMP_DIR, fname)
                    try:
                        if os.path.getmtime(fpath) < cutoff:
                            os.remove(fpath)
                            logger.info(f"[pic_toolbox] 清理残留: {fname}")
                    except OSError:
                        pass
        except OSError:
            pass

    async def terminate(self):
        pass
