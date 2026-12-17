"""镜像对称模块：左/右/上/下半边对称，支持静态图和 GIF"""

from PIL import Image
from .gif_utils import is_gif, unfold_frames, save_rgba_gif


def _mirror_static(img: Image.Image, keep: str) -> Image.Image:
    """对单帧执行半边对称"""
    w, h = img.size
    if keep == "left":
        half = img.crop((0, 0, w // 2, h))
        flipped = half.transpose(Image.FLIP_LEFT_RIGHT)
        result = Image.new("RGBA", (w, h))
        result.paste(half, (0, 0))
        result.paste(flipped, (w // 2, 0))
    elif keep == "right":
        half = img.crop((w // 2, 0, w, h))
        flipped = half.transpose(Image.FLIP_LEFT_RIGHT)
        result = Image.new("RGBA", (w, h))
        result.paste(flipped, (0, 0))
        result.paste(half, (w // 2, 0))
    elif keep == "top":
        half = img.crop((0, 0, w, h // 2))
        flipped = half.transpose(Image.FLIP_TOP_BOTTOM)
        result = Image.new("RGBA", (w, h))
        result.paste(half, (0, 0))
        result.paste(flipped, (0, h // 2))
    else:  # bottom
        half = img.crop((0, h // 2, w, h))
        flipped = half.transpose(Image.FLIP_TOP_BOTTOM)
        result = Image.new("RGBA", (w, h))
        result.paste(flipped, (0, 0))
        result.paste(half, (0, h // 2))
    return result


def _mirror_gif(input_path: str, output_path: str, keep: str) -> str:
    with Image.open(input_path) as gif:
        src_palette = gif.getpalette()
        src_trans = gif.info.get("transparency")
        src_loop = gif.info.get("loop", 0)
        frames, durations = unfold_frames(gif)
    mirrored = [_mirror_static(f, keep) for f in frames]

    save_rgba_gif(mirrored, durations, output_path, loop=src_loop,
                  source_palette=src_palette,
                  source_trans_idx=src_trans,
                  optimize=True)
    return output_path


def mirror_left(input_path: str, output_path: str) -> str:
    """左半边对称到右边"""
    if is_gif(input_path):
        return _mirror_gif(input_path, output_path, "left")
    with Image.open(input_path) as raw:
        img = raw.convert("RGBA")
    _mirror_static(img, "left").save(output_path, "PNG")
    return output_path


def mirror_right(input_path: str, output_path: str) -> str:
    """右半边对称到左边"""
    if is_gif(input_path):
        return _mirror_gif(input_path, output_path, "right")
    with Image.open(input_path) as raw:
        img = raw.convert("RGBA")
    _mirror_static(img, "right").save(output_path, "PNG")
    return output_path


def mirror_top(input_path: str, output_path: str) -> str:
    """上半边对称到下边"""
    if is_gif(input_path):
        return _mirror_gif(input_path, output_path, "top")
    with Image.open(input_path) as raw:
        img = raw.convert("RGBA")
    _mirror_static(img, "top").save(output_path, "PNG")
    return output_path


def mirror_bottom(input_path: str, output_path: str) -> str:
    """下半边对称到上边"""
    if is_gif(input_path):
        return _mirror_gif(input_path, output_path, "bottom")
    with Image.open(input_path) as raw:
        img = raw.convert("RGBA")
    _mirror_static(img, "bottom").save(output_path, "PNG")
    return output_path
