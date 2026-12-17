"""反色模块：静态图/GIF 反色处理"""

from PIL import Image, ImageOps
from .gif_utils import is_gif, unfold_frames, save_rgba_gif


def invert_image(input_path: str, output_path: str) -> str:
    with Image.open(input_path) as gif:
        if not is_gif(input_path):
            img = gif.convert("RGBA")
            r, g, b, a = img.split()
            ri, gi, bi = ImageOps.invert(Image.merge("RGB", (r, g, b))).split()
            Image.merge("RGBA", (ri, gi, bi, a)).save(output_path, "PNG")
            return output_path

        src_loop = gif.info.get("loop", 0)
        frames, durations = unfold_frames(gif)

    inverted = []
    for f in frames:
        r, g, b, a = f.split()
        ri, gi, bi = ImageOps.invert(Image.merge("RGB", (r, g, b))).split()
        inverted.append(Image.merge("RGBA", (ri, gi, bi, a)))

    save_rgba_gif(inverted, durations, output_path, loop=src_loop)
    return output_path
