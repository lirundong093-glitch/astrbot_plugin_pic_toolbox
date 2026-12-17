"""宫格模块：等比缩小后平铺拼接（四宫格 2×2 / 九宫格 3×3）。

缩放只按边长等比压缩（2×2 → 边长 1/2，面积 1/4；3×3 → 边长 1/3，面积 1/9），
拼回后的画布尺寸与原图一致。

输出编码跟随源图格式，避免体积无谓膨胀：
- JPEG 源 → JPEG q92：拼图重复内容多但细节被重采样，存 PNG 会膨胀 2~3 倍
- GIF 源  → 量化回原调色板后交给 PIL optimize 保存：带帧间优化，
            体积约为手工全帧 LZW 写法的 1/3，帧时长、循环、透明索引均保留
- 其余    → PNG optimize + compress_level 9，无透明像素时存 RGB
"""

from PIL import Image

from .gif_utils import save_rgba_gif, unfold_frames

_JPEG_FORMATS = ("JPEG", "MPO")
JPEG_QUALITY = 92


def out_suffix(input_path: str) -> str:
    """按源图真实格式决定输出后缀（不看文件扩展名），动图（含动图 WebP）统一输出 GIF。"""
    try:
        with Image.open(input_path) as im:
            fmt = im.format
            is_anim = bool(getattr(im, "is_animated", False))
    except Exception:
        fmt = None
        is_anim = False
    if fmt == "GIF" or is_anim:
        return ".gif"
    if fmt in _JPEG_FORMATS:
        return ".jpg"
    return ".png"


def _tile_frame(frame: Image.Image, n: int) -> Image.Image:
    """把小图按 n×n 平铺成一张完整帧。"""
    frame = frame.convert("RGBA")
    width, height = frame.size
    tile_w = max(1, round(width / n))
    tile_h = max(1, round(height / n))
    tile = frame.resize((tile_w, tile_h), Image.LANCZOS)

    canvas = Image.new("RGBA", (tile_w * n, tile_h * n), (0, 0, 0, 0))
    for row in range(n):
        for col in range(n):
            # 直接整块贴（不传 mask），保留 tile 自身的 alpha 作为透明背景
            canvas.paste(tile, (col * tile_w, row * tile_h))
    return canvas


def _has_alpha(frame: Image.Image) -> bool:
    if frame.mode not in ("RGBA", "LA", "P"):
        return False
    if frame.mode == "P" and "transparency" not in frame.info:
        return False
    return frame.convert("RGBA").split()[-1].getextrema()[0] < 255


def _flatten_white(frame: Image.Image) -> Image.Image:
    """JPEG 没有 alpha 通道，透明区域铺白底。"""
    rgba = frame.convert("RGBA")
    bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    bg.alpha_composite(rgba)
    return bg.convert("RGB")


def make_grid(input_path: str, output_path: str, n: int) -> str:
    suffix = out_suffix(input_path)

    if suffix == ".gif":
        with Image.open(input_path) as gif:
            # 先取调色板 / 透明索引 / 循环，再展开帧（迭代后 gif 停在最后一帧）
            palette = list(gif.getpalette() or [])[:768]
            trans_idx = gif.info.get("transparency")
            src_loop = gif.info.get("loop", 0)
            frames, durations = unfold_frames(gif)
        save_rgba_gif(
            [_tile_frame(f, n) for f in frames],
            durations,
            output_path,
            loop=src_loop,
            source_palette=palette or None,
            source_trans_idx=trans_idx,
            optimize=True,
        )
        return output_path

    with Image.open(input_path) as img:
        tiled = _tile_frame(img, n)
        has_alpha = _has_alpha(img)
    if suffix == ".jpg":
        _flatten_white(tiled).save(output_path, "JPEG", quality=JPEG_QUALITY, optimize=True)
    else:
        out = tiled if has_alpha else tiled.convert("RGB")
        out.save(output_path, "PNG", optimize=True, compress_level=9)
    return output_path


def grid_2x2(input_path: str, output_path: str) -> str:
    """四宫格：压缩至原图 1/4（边长 1/2）后 2×2 拼接。"""
    return make_grid(input_path, output_path, 2)


def grid_3x3(input_path: str, output_path: str) -> str:
    """九宫格：压缩至原图 1/9（边长 1/3）后 3×3 拼接。"""
    return make_grid(input_path, output_path, 3)
