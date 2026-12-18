"""Draws Avalon's promo poster (assets/promo.jpg) in the same night-sky style as the banner.
Run: python tools/make_promo.py   (needs Pillow, numpy and the Crimson Text font)"""
import math
import os
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

S = 2                                   # draw at 2x, then shrink: smooth edges
W, H = 1920 * S, 1080 * S               # 16:9
F = os.environ.get("CARD_FONT_DIR", "/usr/share/fonts/truetype/google-fonts/ofl/crimsontext/")
CREAM, GOLD, LAV, DIM = (246, 236, 214), (226, 196, 130), (200, 180, 240), (170, 155, 205)
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "promo.jpg")


def font(name, size):
    return ImageFont.truetype(F + name, size * S)


def background():
    y = np.linspace(0, 1, H)[:, None, None]
    top, mid, bot = np.array([14, 10, 36]), np.array([44, 28, 78]), np.array([70, 46, 110])
    img = np.where(y < 0.6, top + (mid - top) * (y / 0.6), mid + (bot - mid) * ((y - 0.6) / 0.4))
    img = img * np.ones((1, W, 1))
    # a soft violet haze low on the page
    yy, xx = np.mgrid[0:H, 0:W]
    haze = np.exp(-(((xx - W * 0.5) / (W * 0.6)) ** 2 + ((yy - H * 0.95) / (H * 0.25)) ** 2))
    img = img + haze[..., None] * np.array([60, 40, 90]) * 0.6
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


def sparkle(d, x, y, r, a=230):
    d.line([(x - r, y), (x + r, y)], fill=(255, 248, 235, a), width=S)
    d.line([(x, y - r), (x, y + r)], fill=(255, 248, 235, a), width=S)
    d.ellipse([x - S, y - S, x + S, y + S], fill=(255, 250, 240, 255))


def centred(d, y, text, f, fill, spacing=0, cx=None):
    cx = W / 2 if cx is None else cx
    if spacing:
        widths = [d.textlength(c, font=f) for c in text]
        total = sum(widths) + spacing * (len(text) - 1)
        x = cx - total / 2
        for c, w in zip(text, widths):
            d.text((x, y), c, font=f, fill=fill)
            x += w + spacing
        return
    d.text((cx - d.textlength(text, font=f) / 2, y), text, font=f, fill=fill)


def moon(img, cx, cy, r):
    glow = Image.new("L", img.size, 0)
    ImageDraw.Draw(glow).ellipse([cx - r * 1.5, cy - r * 1.5, cx + r * 1.5, cy + r * 1.5], fill=90)
    glow = glow.filter(ImageFilter.GaussianBlur(r * 0.5))
    img = Image.composite(Image.new("RGB", img.size, (120, 100, 170)), img, glow)
    m = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(m)
    md.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    md.ellipse([cx - r * 0.55, cy - r * 1.12, cx + r * 1.35, cy + r * 0.78], fill=0)   # bite → crescent
    return Image.composite(Image.new("RGB", img.size, (240, 222, 170)), img, m)


# small line icons drawn in gold (no emoji font needed)
def icon_quill(d, x, y, s):
    # a feather: leaf-shaped vane along a diagonal shaft, with a short nib
    ang = math.radians(-50)
    ca, sa = math.cos(ang), math.sin(ang)
    pts = []
    for k in range(41):
        t = k / 40                                  # along the vane, 0 → 1
        w = math.sin(math.pi * t) ** 0.8 * s * 0.24
        pts.append((t, w))
    outline = [(t, w) for t, w in pts] + [(t, -w * 0.75) for t, w in reversed(pts)]
    L = s * 1.05
    poly = [(x - L * .38 * ca + t * L * ca - w * sa, y - L * .38 * sa + t * L * sa + w * ca) for t, w in outline]
    d.polygon(poly, outline=GOLD, width=3 * S)
    d.line([(x - L * .62 * ca, y - L * .62 * sa), (x + L * .55 * ca, y + L * .55 * sa)], fill=GOLD, width=3 * S)


def icon_link(d, x, y, s):
    for dx in (-s * .28, s * .28):
        d.rounded_rectangle([x + dx - s * .42, y - s * .22, x + dx + s * .42, y + s * .22], radius=s * .22,
                            outline=GOLD, width=3 * S)


def icon_moon(d, x, y, s):
    d.arc([x - s * .55, y - s * .55, x + s * .55, y + s * .55], 70, 290, fill=GOLD, width=3 * S)
    d.arc([x - s * .2, y - s * .62, x + s * .7, y + s * .45], 105, 255, fill=GOLD, width=3 * S)


def icon_star(d, x, y, s):
    pts = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5
        rr = s * (.58 if k % 2 == 0 else .25)
        pts.append((x + rr * math.cos(a), y + rr * math.sin(a)))
    d.polygon(pts, outline=GOLD, width=3 * S)


def main():
    random.seed(7)
    u = lambda v: v * S                                    # design units (1920×1080) → pixels
    cx = u(540)                                            # centre of the left column
    img = background()
    img = moon(img, cx, u(268), u(105))
    d = ImageDraw.Draw(img, "RGBA")
    keep_clear = [(u(150), u(413), u(930), u(773)),        # title, tagline, line
                  (u(260), u(823), u(820), u(933)),        # handle
                  (u(1000), u(233), u(1830), u(893))]      # feature list
    for _ in range(620):                                   # star dust, kept off the text
        x, y = random.uniform(0, W), random.uniform(0, H)
        if any(a <= x <= c and b <= y <= e for a, b, c, e in keep_clear):
            continue
        r = random.choice([.6, .8, 1.0, 1.3, 1.8]) * S
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 248, 235, random.randint(70, 220)))
    for x, y, r in [(110, 110, 11), (330, 300, 8), (800, 150, 12), (960, 520, 9), (120, 640, 10),
                    (1780, 120, 13), (1860, 520, 8), (1700, 950, 12), (930, 960, 9)]:
        sparkle(d, u(x), u(y), r * S)
    m = u(36)                                              # double gold frame
    d.rounded_rectangle([m, m, W - m, H - m], radius=u(26), outline=GOLD + (210,), width=2 * S)
    d.rounded_rectangle([m + u(9), m + u(9), W - m - u(9), H - m - u(9)], radius=u(20),
                        outline=GOLD + (110,), width=S)
    d.line([(u(980), u(253)), (u(980), u(893))], fill=GOLD + (90,), width=S)   # column divider

    centred(d, u(418), "AVALON", font("CrimsonText-SemiBold.ttf", 124), CREAM, spacing=u(30), cx=cx)
    yl = u(601)
    d.line([(cx - u(250), yl), (cx - u(22), yl)], fill=GOLD, width=2 * S)
    d.line([(cx + u(22), yl), (cx + u(250), yl)], fill=GOLD, width=2 * S)
    d.polygon([(cx, yl - u(9)), (cx + u(9), yl), (cx, yl + u(9)), (cx - u(9), yl)], fill=GOLD)
    centred(d, u(625), "a quiet place for unsaid words", font("CrimsonText-Italic.ttf", 52), LAV, cx=cx)
    centred(d, u(719), "CONFESS  ·  LISTEN  ·  PLAY  ·  BELONG", font("CrimsonText-Regular.ttf", 27),
            GOLD, spacing=2 * S, cx=cx)

    hf = font("CrimsonText-SemiBold.ttf", 50)               # the handle, in a soft pill
    handle, py = "@AvalonConfessBot", u(841)
    tw = d.textlength(handle, font=hf)
    d.rounded_rectangle([cx - tw / 2 - u(40), py - u(12), cx + tw / 2 + u(40), py + u(68)],
                        radius=u(40), fill=(226, 196, 130, 40), outline=GOLD, width=2 * S)
    centred(d, py - u(2), handle, hf, CREAM, cx=cx)

    rows = [(icon_quill, "Confess anonymously", "Share what you carry — no name, ever."),
            (icon_link, "Your secret inbox link", "Friends message you anonymously."),
            (icon_moon, "Word games for groups", "WordSeek · Word Chain · Scramble"),
            (icon_star, "Earn Stardust", "Climb your group's leaderboard.")]
    tf, sf = font("CrimsonText-SemiBold.ttf", 52), font("CrimsonText-Regular.ttf", 36)
    x0, y = u(1110), u(265)
    for draw_icon, title, sub in rows:
        icx, icy = x0, y + u(44)
        d.ellipse([icx - u(46), icy - u(46), icx + u(46), icy + u(46)], fill=(255, 255, 255, 14),
                  outline=GOLD + (150,), width=2 * S)
        draw_icon(d, icx, icy, u(44))
        d.text((x0 + u(80), y), title, font=tf, fill=CREAM)
        d.text((x0 + u(80), y + u(60)), sub, font=sf, fill=DIM)
        y += u(158)

    img = img.resize((W // S, H // S), Image.LANCZOS)
    img.save(OUT, quality=92)
    print("wrote", OUT, img.size)


if __name__ == "__main__":
    main()
