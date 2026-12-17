"""图片处理工具箱：反色、调速、@用户反色（参照 pic_mirror 的指令解析模式）"""

import asyncio
import os
import re
import shutil
import time
import uuid
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname
from PIL import Image

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.event.filter import EventMessageType
from astrbot.api.star import Context, Star
from pathlib import Path
from astrbot.core.utils.astrbot_path import get_astrbot_data_path
from astrbot.core.utils.media_utils import MediaResolver

from .meme import gif_speed, invert, flip, petpet, mirror, shoot, do, lash, behead, rotate, grid

QQ_AVATAR_URL = "http://q1.qlogo.cn/g?b=qq&nk={qq}&s=640"
TMP_DIR = Path(get_astrbot_data_path()) / "plugin_data" / "pic_toolbox"
os.makedirs(TMP_DIR, exist_ok=True)

# ── 工具函数 ────────────────────────────────────

def _remove(path: str) -> bool:
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def _schedule_cleanup(path: str, delay: float = 10.0) -> None:
    """延迟删除临时文件，给 QQ 上传留出时间。"""
    async def _cleanup():
        await asyncio.sleep(delay)
        if _remove(path):
            logger.debug(f"[pic_toolbox] 清理临时文件: {os.path.basename(path)}")
    asyncio.create_task(_cleanup())


def _is_gif(path: str) -> bool:
    try:
        with Image.open(path) as im:
            return getattr(im, "is_animated", False)
    except Exception:
        return path.lower().endswith(".gif")


def _file_uri_to_path(uri: str) -> str:
    """将 file:// URI 转为本地路径，兼容标准三斜杠与双斜杠 Windows 盘符（file://C:/...）。"""
    parsed = urlparse(uri)
    netloc = unquote(parsed.netloc or "")
    path = unquote(parsed.path or "")
    if netloc and netloc.lower() != "localhost":
        if re.fullmatch(r"[A-Za-z]:", netloc):
            return url2pathname(f"/{netloc}{path}")
        return url2pathname(f"//{netloc}{path}")
    return url2pathname(path)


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
    @staticmethod
    def _extract_command_text(event: AstrMessageEvent) -> str:
        """从事件文本中剥离前导/尾随 @ 提及，保留纯指令与参数。"""
        actual_cmd = (getattr(event, "message_str", None) or "").strip()
        if not actual_cmd:
            return ""

        # 若消息段中存在带昵称的 Comp.At（含空格昵称如 "@My Bot"），先精确剥离这些 @昵称 token
        get_messages = getattr(event, "get_messages", None)
        if callable(get_messages):
            at_names: list[str] = []
            for comp in get_messages():
                if isinstance(comp, Comp.At):
                    name = getattr(comp, "name", None)
                    if isinstance(name, str) and name.strip():
                        at_names.append(name.strip())
            for name in sorted(set(at_names), key=len, reverse=True):
                mention = f"@{name}"
                pattern = r"(?:^|\s+)" + re.escape(mention) + r"(?=\s|$)"
                actual_cmd = re.sub(pattern, " ", actual_cmd).strip()

        # 先剥离所有前导 @xxx 提及（兼容 "@bot /调速 0.5 @someone"、"@bot /反色 @target"）
        while actual_cmd.startswith("@"):
            parts = actual_cmd.split(None, 1)
            if len(parts) < 2:
                return ""
            actual_cmd = parts[1].strip()

        # 再剥离尾随 " @target"（严格按 " @" 切分，避免误切首个 "@"）
        if " @" in actual_cmd:
            actual_cmd = actual_cmd.split(" @", 1)[0].strip()

        return actual_cmd

    @staticmethod
    def _has_slash_prefix(event: AstrMessageEvent, actual_cmd: str) -> bool:
        """判断指令是否带有显式 / 前缀（兼容宿主 wake_prefix=["/"] 提前剥离前导 /）。"""
        if actual_cmd.startswith("/"):
            return True
        get_extra = getattr(event, "get_extra", None)
        return callable(get_extra) and get_extra("_consumed_wake_prefix") == "/"

    @filter.event_message_type(EventMessageType.ALL)
    async def handle_all_commands(self, event: AstrMessageEvent):
        """手动解析 @用户 指令 或 指令 @用户，避免 / 前缀和 @ 标记冲突。"""
        actual_cmd = self._extract_command_text(event)
        at_qq = self._extract_at_qq(event)
        has_slash = self._has_slash_prefix(event, actual_cmd)

        # 去掉可能的前导 /
        cmd_text = actual_cmd.lstrip("/").strip()

        # ── 反色 ────────────────────────────
        if cmd_text == "反色":
            image_ref = None

            # 头像：@用户
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)

            # 引用/直接图片
            if not image_ref:
                image_ref = self._extract_image_ref(event)

            if not image_ref:
                return

            event.stop_event()
            async for r in self._download_and_process(event, image_ref, invert.invert_image, "反色"):
                yield r
            return

        # ── 左右翻转 ─────────────────────────
        if cmd_text == "左右翻转":
            if not self._match_mode and not has_slash:
                return

            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, flip.flip_horizontal, "左右翻转"):
                yield r
            return

        # ── 上下翻转 ─────────────────────────
        if cmd_text == "上下翻转":
            if not self._match_mode and not has_slash:
                return

            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, flip.flip_vertical, "上下翻转"):
                yield r
            return

        # ── 顺时针 ─────────────────────────
        if cmd_text == "顺时针":
            if not self._match_mode and not has_slash:
                return

            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, rotate.rotate_clockwise, "顺时针"):
                yield r
            return

        # ── 逆时针 ─────────────────────────
        if cmd_text == "逆时针":
            if not self._match_mode and not has_slash:
                return

            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, rotate.rotate_counterclockwise, "逆时针"):
                yield r
            return

        # ── 左对称 ───────────────────────────
        if cmd_text == "左对称":
            if not self._match_mode and not has_slash:
                return
            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, mirror.mirror_left, "左对称"):
                yield r
            return

        # ── 右对称 ───────────────────────────
        if cmd_text == "右对称":
            if not self._match_mode and not has_slash:
                return
            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, mirror.mirror_right, "右对称"):
                yield r
            return

        # ── 上对称 ───────────────────────────
        if cmd_text == "上对称":
            if not self._match_mode and not has_slash:
                return
            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, mirror.mirror_top, "上对称"):
                yield r
            return

        # ── 下对称 ───────────────────────────
        if cmd_text == "下对称":
            if not self._match_mode and not has_slash:
                return
            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, mirror.mirror_bottom, "下对称"):
                yield r
            return

        # ── 四宫格 ───────────────────────────
        if cmd_text == "四宫格":
            if not self._match_mode and not has_slash:
                return
            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, grid.grid_2x2, "四宫格",
                                                      suffix_fn=grid.out_suffix):
                yield r
            return

        # ── 九宫格 ───────────────────────────
        if cmd_text == "九宫格":
            if not self._match_mode and not has_slash:
                return
            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, grid.grid_3x3, "九宫格",
                                                      suffix_fn=grid.out_suffix):
                yield r
            return

        # ── 摸头 ────────────────────────────
        if cmd_text == "摸头":
            if not self._match_mode and not has_slash:
                return

            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, petpet.generate_petpet, "摸头"):
                yield r
            return

        # ── 发射 ────────────────────────────
        if cmd_text == "发射":
            if not self._match_mode and not has_slash:
                return
            image_ref = None
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._download_and_process(event, image_ref, shoot.generate_shoot, "发射"):
                yield r
            return

        # ── 操你（双头像）─────────────────────
        if cmd_text == "操你":
            if not self._match_mode and not has_slash:
                return
            if not at_qq:
                event.stop_event()
                yield event.plain_result("请 @ 一个目标！")
                return
            event.stop_event()
            async for r in self._dual_avatar(event, at_qq, do.generate_do):
                yield r
            return

        # ── 抽你（双头像）─────────────────────
        if cmd_text == "抽你":
            if not self._match_mode and not has_slash:
                return
            if not at_qq:
                event.stop_event()
                yield event.plain_result("请 @ 一个目标！")
                return
            event.stop_event()
            async for r in self._dual_avatar(event, at_qq, lash.generate_lash):
                yield r
            return

        # ── 杀（单头像）─────────────────────
        if cmd_text == "杀":
            if not self._match_mode and not has_slash:
                return
            if not at_qq or not self._enable_at_avatar:
                return
            event.stop_event()
            image_ref = QQ_AVATAR_URL.format(qq=at_qq)
            async for r in self._download_and_process(event, image_ref, behead.generate_behead, "杀"):
                yield r
            return

        # ── 提取（原图 / 头像 / GIF 以文件发送）──
        if cmd_text == "提取":
            if not self._match_mode and not has_slash:
                return

            image_ref = None
            stem = "image"
            if at_qq and self._enable_at_avatar:
                image_ref = QQ_AVATAR_URL.format(qq=at_qq)
                stem = f"avatar_{at_qq}"
            if not image_ref:
                image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            event.stop_event()
            async for r in self._extract_as_file(event, image_ref, stem):
                yield r
            return

        # ── 调速（需精准匹配模式 或 显式 /）──
        # 显式 / 触发时放宽参数匹配以拦截 /调速 -1 / abc / 0.5 2 等非法输入，防止穿透到 LLM；
        # 非斜杠精准匹配模式仅匹配数值形态参数，避免误拦日常对话。
        speed_pattern = r"^调速\s+(.+)$" if has_slash else r"^调速\s+([+-]?[\d.]+)$"
        speed_match = re.match(speed_pattern, cmd_text)
        if speed_match:
            if not self._match_mode and not has_slash:
                return
            image_ref = self._extract_image_ref(event)
            if not image_ref:
                return
            try:
                speed = gif_speed.parse_speed(speed_match.group(1).strip())
            except ValueError as e:
                event.stop_event()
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
                event, image_ref, proc, "调速",
                get_prefix=lambda: speed_result["warning"],
            ):
                yield r

    # ── 从组件提取 ────────────────────────────
    @staticmethod
    def _extract_at_qq(event: AstrMessageEvent) -> str | None:
        get_self_id = getattr(event, "get_self_id", None)
        raw_self_id = get_self_id() if callable(get_self_id) else None
        self_id = str(raw_self_id) if raw_self_id else None
        fallback_self: str | None = None
        for comp in event.get_messages():
            if isinstance(comp, Comp.At):
                for attr in ("qq", "target", "user_id", "id"):
                    qq = getattr(comp, attr, None)
                    if qq:
                        qq_str = str(qq)
                        if self_id and qq_str == self_id:
                            if fallback_self is None:
                                fallback_self = qq_str
                        else:
                            return qq_str
                        break
        return fallback_self

    @staticmethod
    def _pick_image_ref(comp: object) -> str | None:
        """从 Image 组件提取可用媒体引用：优先已落盘的 AstrBot 4.30 本地临时路径，再回退 url/file/path。"""
        raw_file = getattr(comp, "file", None)
        raw_path = getattr(comp, "path", None)
        raw_url = getattr(comp, "url", None)

        # AstrBot 4.29+/4.30 预处理可能将消息图片落盘到临时路径（file 或 path），
        # 优先使用真实存在的本地文件，避免远端 QQ CDN URL 过期导致下载失败。
        for cand in (raw_path, raw_file, raw_url):
            if isinstance(cand, str):
                text = cand.strip()
                if not text or text.startswith(("http://", "https://", "base64://", "data:")):
                    continue
                probe = _file_uri_to_path(text) if text.startswith("file://") else text
                if os.path.isfile(probe):
                    return probe

        for cand in (raw_url, raw_file, raw_path):
            if isinstance(cand, str) and cand.strip():
                return cand.strip()
        return None

    @classmethod
    def _extract_image_ref(cls, event: AstrMessageEvent) -> str | None:
        """取引用图或当前消息的图片引用，可能是 http 链接、file:// 或本地路径。"""
        for comp in event.get_messages():
            if isinstance(comp, Comp.Reply):
                chain = getattr(comp, "chain", None) or []
                for rc in chain:
                    if isinstance(rc, Comp.Image):
                        ref = cls._pick_image_ref(rc)
                        if ref:
                            return ref
        for comp in event.get_messages():
            if isinstance(comp, Comp.Image):
                ref = cls._pick_image_ref(comp)
                if ref:
                    return ref
        return None

    async def _download_and_process(self, event: AstrMessageEvent,
                                     image_ref: str, processor, label: str,
                                     get_prefix=None, suffix_fn=None):
        uid = uuid.uuid4().hex[:8]  # 每次请求唯一标识，避免并发冲突
        loop = asyncio.get_running_loop()
        output_path: str | None = None
        # 交给核心 MediaResolver 统一解析：http(s)/file:///base64/本地路径都支持。
        # 远程资源会落临时文件并由 as_path() 在退出时清理；本地路径原样使用，不复制。
        try:
            async with MediaResolver(image_ref, media_type="image").as_path() as source:
                input_path = str(source.path)
                if suffix_fn:
                    ext = suffix_fn(input_path)
                else:
                    ext = ".gif" if _is_gif(input_path) else ".png"
                output_path = os.path.join(TMP_DIR, f"pt_out_{os.getpid()}_{uid}{ext}")

                try:
                    await loop.run_in_executor(None, processor, input_path, output_path)
                except Exception as e:
                    logger.error(f"[pic_toolbox] {label} 失败: {e}")
                    _remove(output_path)
                    yield event.plain_result(f"处理失败: {e}")
                    return
        except Exception as e:
            if output_path:
                _remove(output_path)
            logger.error(f"[pic_toolbox] {label} 获取图片失败: {e}")
            yield event.plain_result("图片下载失败，请稍后重试。")
            return

        prefix_text = get_prefix() if get_prefix else None
        # 必须先调度清理再 yield：事件被 stop_event() 后 pipeline 会提前 aclose 生成器，
        # yield 之后的代码不会执行，放在后面等于永远不清理。
        _schedule_cleanup(output_path)
        if prefix_text:
            yield event.chain_result([
                Comp.Plain(prefix_text + "\n"),
                Comp.Image(file=str(output_path)),
            ])
        else:
            yield event.chain_result([Comp.Image(file=str(output_path))])

    async def _dual_avatar(self, event: AstrMessageEvent, at_qq: str, processor):
        """双头像处理：指令者 + 被 @ 者。"""
        sender_qq = event.get_sender_id()
        loop = asyncio.get_running_loop()
        uid = uuid.uuid4().hex[:8]
        o_path = os.path.join(TMP_DIR, f"pt_da_o_{os.getpid()}_{uid}.gif")

        try:
            async with (
                MediaResolver(QQ_AVATAR_URL.format(qq=sender_qq), media_type="image").as_path() as c_src,
                MediaResolver(QQ_AVATAR_URL.format(qq=at_qq), media_type="image").as_path() as t_src,
            ):
                try:
                    await loop.run_in_executor(
                        None, processor, str(c_src.path), str(t_src.path), o_path
                    )
                except Exception as e:
                    logger.error(f"[pic_toolbox] 双头像处理失败: {e}")
                    _remove(o_path)
                    yield event.plain_result(f"失败: {e}")
                    return
        except Exception as e:
            _remove(o_path)
            logger.error(f"[pic_toolbox] 头像获取失败: {e}")
            yield event.plain_result("下载失败")
            return

        _schedule_cleanup(o_path)
        yield event.chain_result([Comp.Image(file=str(o_path))])

    async def _extract_as_file(self, event: AstrMessageEvent, image_ref: str, stem: str):
        """把头像 / 图片 / GIF 原样复制后以文件发送，不重新编码，保留原始画质与动图帧。"""
        uid = uuid.uuid4().hex[:8]
        loop = asyncio.get_running_loop()
        out_path: str | None = None
        try:
            async with MediaResolver(image_ref, media_type="image").as_path() as source:
                src = Path(source.path)
                suffix = src.suffix or (".gif" if _is_gif(str(src)) else ".png")
                name = f"{stem}_{uid}{suffix}"
                out_path = os.path.join(TMP_DIR, f"pt_file_{os.getpid()}_{uid}{suffix}")
                await loop.run_in_executor(None, shutil.copyfile, str(src), out_path)
        except Exception as e:
            if out_path:
                _remove(out_path)
            logger.error(f"[pic_toolbox] 提取失败: {e}")
            yield event.plain_result("图片获取失败，请稍后重试。")
            return

        # 文件上传耗时比图片长，留 60s 再清理；同样必须在 yield 之前调度
        _schedule_cleanup(out_path, delay=60)
        # NapCat 的文件消息段必须同时带 file 和 url(file://)，只给 file 会报「文件消息缺少参数」
        yield event.chain_result([
            Comp.File(name=name, file=out_path, url=Path(out_path).as_uri()),
        ])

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
