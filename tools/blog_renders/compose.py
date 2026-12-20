"""Compose transparent KiCad renders onto blog backgrounds, and build contact sheets."""
import sys
from pathlib import Path
from PIL import Image, ImageFilter, ImageDraw, ImageFont

SRC = Path(sys.argv[1])
OUT = SRC / "final"
OUT.mkdir(exist_ok=True)


def crop(im, pad=0.06):
    bb = im.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    im = im.crop(bb)
    p = int(max(im.size) * pad)
    c = Image.new("RGBA", (im.width + 2 * p, im.height + 2 * p), (0, 0, 0, 0))
    c.alpha_composite(im, (p, p))
    return c


def gradient(size, top, bottom):
    w, h = size
    g = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(h - 1, 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return g.resize(size).convert("RGBA")


def with_shadow(im, bg, offset=(0.012, 0.03), blur=0.025, strength=110):
    w, h = im.size
    a = im.getchannel("A").point(lambda v: strength if v > 8 else 0)
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.putalpha(a)
    sh = sh.filter(ImageFilter.GaussianBlur(max(w, h) * blur))
    out = bg.copy()
    out.alpha_composite(sh, (int(w * offset[0]), int(h * offset[1])))
    out.alpha_composite(im)
    return out


BGS = {
    "white": lambda s: Image.new("RGBA", s, (255, 255, 255, 255)),
    "lightgrey": lambda s: gradient(s, (246, 247, 249), (214, 218, 224)),
    "dark": lambda s: gradient(s, (58, 62, 70), (20, 22, 26)),
}

FRAME = 16 / 9


def frame(im):
    """Pad to 16:9 so all blog images share one aspect."""
    w, h = im.size
    if w / h < FRAME:
        nw, nh = int(h * FRAME), h
    else:
        nw, nh = w, int(w / FRAME)
    c = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
    c.alpha_composite(im, ((nw - w) // 2, (nh - h) // 2))
    return c


def compose(name, im):
    im = frame(crop(im))
    for bg, f in BGS.items():
        out = with_shadow(im, f(im.size))
        out.convert("RGB").save(OUT / f"{name}__{bg}.png", optimize=True)
    im.save(OUT / f"{name}__transparent.png", optimize=True)


def contact(files, path, cols=3, tw=640):
    thumbs = []
    for f in files:
        im = Image.open(f).convert("RGBA")
        im.thumbnail((tw, tw))
        bg = Image.new("RGBA", im.size, (200, 200, 200, 255))
        bg.alpha_composite(im)
        d = ImageDraw.Draw(bg)
        d.rectangle([0, 0, bg.width, 22], fill=(0, 0, 0, 170))
        d.text((6, 4), f.stem, fill=(255, 255, 255, 255), font=ImageFont.load_default(16))
        thumbs.append(bg)
    th = max(t.height for t in thumbs)
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 8), rows * (th + 8)), (255, 255, 255))
    for i, t in enumerate(thumbs):
        sheet.paste(t, ((i % cols) * (tw + 8), (i // cols) * (th + 8)))
    sheet.save(path)


if __name__ == "__main__":
    mode = sys.argv[2] if len(sys.argv) > 2 else "compose"
    if mode == "compose":
        for f in sorted(SRC.glob("*_clear.png")):
            im = Image.open(f).convert("RGBA")
            # KiCad casts the board shadow even without --floor: keep only opaque pixels
            im.putalpha(im.getchannel("A").point(lambda v: 255 if v >= 235 else 0))
            compose(f.stem.replace("_clear", ""), im)
    elif mode == "contact":
        files = [SRC / n for n in sys.argv[4:]]
        contact(files, Path(sys.argv[3]))
