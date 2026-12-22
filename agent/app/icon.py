"""Drawing the orb with Pillow: the app icon (Start menu, Desktop, sign-in shortcut) and
previews. The live orb in the app is drawn by Qt from the same shapes (look.orb_frame)."""
from pathlib import Path

from agent.app import look


def render_orb(state="listening", t=0.0, size=256, hover=False, background=(0, 0, 0, 0)):
    from PIL import Image, ImageDraw, ImageFilter  # noqa: PLC0415
    ss = 4                                         # draw 4x bigger, then shrink: smooth edges
    scale = size / look.ICON * ss
    w = size * ss
    frame = look.orb_frame(state, t, hover=hover)
    cx = cy = w / 2

    def box(r):
        return (cx - r * scale, cy - r * scale, cx + r * scale, cy + r * scale)

    image = Image.new("RGBA", (w, w), background)
    # glow: a blurred disc
    glow_r, rgb, alpha = frame["glow"]
    glow = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse(box(glow_r * 0.8), fill=rgb + (int(255 * alpha),))
    image.alpha_composite(glow.filter(ImageFilter.GaussianBlur(6 * scale)))
    d = ImageDraw.Draw(image)
    # dark glass behind the rings
    d.ellipse(box(25), fill=(8, 16, 28, 235))
    # arcs (Pillow angles go clockwise from 3 o'clock; ours go counter-clockwise)
    layer = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    for radius, width, start, span, colour, a in frame["arcs"]:
        if span >= 360:
            ld.ellipse(box(radius), outline=colour + (int(255 * a),), width=max(1, int(width * scale)))
        else:
            ld.arc(box(radius), start=-(start + span), end=-start, fill=colour + (int(255 * a),),
                   width=max(1, int(width * scale)))
    for x, y, r, colour, a in frame["dots"]:
        ld.ellipse((cx + (x - r) * scale, cy + (y - r) * scale, cx + (x + r) * scale, cy + (y + r) * scale),
                   fill=colour + (int(255 * a),))
    image.alpha_composite(layer)
    # core: bright centre fading to the colour
    core_r, rgb, bright = frame["core"]
    steps = 24
    for i in range(steps, 0, -1):
        k = i / steps
        mix = tuple(int(c + (255 - c) * (1 - k) ** 2 * bright) for c in rgb)
        d.ellipse(box(core_r * k), fill=mix + (255,))          # solid: an icon must not look washed out
    return image.resize((size, size), Image.LANCZOS)


def face(size=256, ring=None):           # kept for older callers
    return render_orb("listening", 0.4, size)


ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def fade_edges(image, inner=0.40, outer=0.49):
    """Fade the glow out before it reaches the edge. Cut off by the square, a faint glow
    shows as a box around the orb (on the desktop, in Start and when the icon is selected)."""
    from PIL import Image, ImageChops, ImageDraw  # noqa: PLC0415
    w = image.width
    mask = Image.new("L", image.size, 0)
    d = ImageDraw.Draw(mask)
    steps = 40
    for i in range(steps, -1, -1):
        r = (inner + (outer - inner) * i / steps) * w
        d.ellipse((w / 2 - r, w / 2 - r, w / 2 + r, w / 2 + r), fill=int(255 * (1 - i / steps)))
    alpha = ImageChops.multiply(image.getchannel("A"), mask)
    image.putalpha(alpha)
    return image


def app_icon_image(size=256):
    return fade_edges(render_orb("listening", 0.4, size))


def uninstall_icon_image(size=256):
    """The orb asleep (grey) with a red minus: clearly not the app itself."""
    from PIL import ImageDraw  # noqa: PLC0415
    image = fade_edges(render_orb("asleep", 0.4, size))
    d = ImageDraw.Draw(image)
    r = size * 0.19
    cx, cy = size * 0.74, size * 0.74
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(226, 59, 59, 255), outline=(255, 255, 255, 255),
              width=max(2, size // 40))
    bar_w, bar_h = r * 1.1, max(2, r * 0.32)
    d.rounded_rectangle((cx - bar_w / 2, cy - bar_h / 2, cx + bar_w / 2, cy + bar_h / 2), radius=bar_h / 2,
                        fill=(255, 255, 255, 255))
    return image


def write_ico(path, uninstall=None):
    """The app icon at `path`; the uninstall icon too, next to it (uninstall.ico), unless
    uninstall=False."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image = app_icon_image()
    image.save(path, sizes=ICO_SIZES)
    # a plain PNG too: the setup window's picture box can't read the PNG frames inside an .ico
    image.resize((128, 128)).save(path.with_suffix(".png"))
    if uninstall is not False:
        target = Path(uninstall) if uninstall else path.with_name("uninstall.ico")
        uninstall_icon_image().save(target, sizes=ICO_SIZES)
    return path
