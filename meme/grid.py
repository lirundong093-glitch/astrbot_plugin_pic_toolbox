"""宫格模块：等比缩小后平铺拼接（四宫格 2×2 / 九宫格 3×3）。

缩放只按边长等比压缩（2×2 → 边长 1/2，面积 1/4；3×3 → 边长 1/3，面积 1/9），
拼回后的画布尺寸与原图基本一致。静态图输出 PNG，GIF 逐帧处理后复用原调色板保存，
保留帧时长、循环次数与透明通道。
"""

from PIL import Image

from .gif_utils import is_gif, save_rgba_gif, unfold_frames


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


def make_grid(input_path: str, output_path: str, n: int) -> str:
    if is_gif(input_path):
        gif = Image.open(input_path)
        src_palette = gif.getpalette()
        src_trans = gif.info.get("transparency")
        frames, durations = unfold_frames(gif)
        out_frames = [_tile_frame(frame, n) for frame in frames]

        save_rgba_gif(
            out_frames,
            durations,
            output_path,
            loop=gif.info.get("loop", 0),
            source_palette=src_palette,
            source_trans_idx=src_trans,
        )
        return output_path

    img = Image.open(input_path).convert("RGBA")
    _tile_frame(img, n).save(output_path, "PNG")
    return output_path


def grid_2x2(input_path: str, output_path: str) -> str:
    """四宫格：压缩至原图 1/4（边长 1/2）后 2×2 拼接。"""
    return make_grid(input_path, output_path, 2)


def grid_3x3(input_path: str, output_path: str) -> str:
    """九宫格：压缩至原图 1/9（边长 1/3）后 3×3 拼接。"""
    return make_grid(input_path, output_path, 3)
