"""The app icon (Start menu, Desktop, sign-in shortcut): Shiro's face, drawn with Pillow."""
from pathlib import Path


def face(size=256, ring="#34c46a"):
    from PIL import Image, ImageDraw  # noqa: PLC0415
    s = size / 96                                  # drawn on a 96-unit grid, like the floating icon
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)

    def circle(cx, cy, r, **kw):
        d.ellipse(((cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s), **kw)

    cx, cy, r = 48, 52, 30
    circle(cx, cy, 40, outline=ring, width=max(1, round(4 * s)))
    for side in (-1, 1):                            # ears
        d.polygon([((cx + side * r * 0.95) * s, (cy - r * 0.15) * s),
                   ((cx + side * r * 0.95) * s, (cy - r * 1.15) * s),
                   ((cx + side * r * 0.3) * s, (cy - r * 0.9) * s)], fill="#efe7dc")
    circle(cx, cy + 3, r, fill=(0, 0, 0, 40))       # shadow
    circle(cx, cy, r, fill="#fbfaf7")               # head
    for side in (-1, 1):
        circle(cx + side * r * 0.36, cy - r * 0.12, 4.2, fill="#2b2b2b")     # eyes
        circle(cx + side * r * 0.36 + 1.2, cy - r * 0.12 - 1.4, 1.2, fill="white")
        circle(cx + side * r * 0.62, cy + r * 0.25, 4, fill=(255, 150, 150, 90))   # cheeks
    d.ellipse(((cx - 4.2) * s, (cy + r * 0.22 - 3.2) * s, (cx + 4.2) * s, (cy + r * 0.22 + 3.2) * s),
              fill="#2b2b2b")                                                  # nose
    return image


def write_ico(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    face(256).save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return path
