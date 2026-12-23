"""Profile pictures for the Avalon channel and the community chat (assets/pfp-*.jpg).

Same night sky as the bot's cards: deep violet, a soft aurora, star dust, a gold crescent and a
gold ring. Telegram crops profile pictures to a circle, so everything sits inside it.
Fonts (SIL Open Font License, Google Fonts): Great Vibes and Cinzel — set PFP_FONT_DIR.
Run: python tools/make_pfps.py
"""
import math
import os
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

S = 2
N = 1024 * S                                   # square canvas, drawn at 2x then shrunk
C = N / 2
FD = os.environ.get("PFP_FONT_DIR", "/tmp/fonts/")
CREAM, GOLD, LAV = (247, 237, 216), (226, 196, 130), (205, 188, 245)
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")


def sky(seed):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:N, 0:N] / N
    r = np.sqrt((xx - .5) ** 2 + (yy - .5) ** 2)
    base = np.array([40, 26, 74]) * (1 - r[..., None] * 1.1) + np.array([12, 8, 30]) * (r[..., None] * 1.1)
    # aurora: two soft curved bands, teal and pink, across the upper half
    band1 = np.exp(-((yy - (.30 + .10 * np.sin(xx * 5.5 + .6))) / .055) ** 2)
    band2 = np.exp(-((yy - (.36 + .08 * np.sin(xx * 4.2 + 2.1))) / .075) ** 2)
    # uneven curtains: a few sine waves of random frequency, softly mixed, so no regular comb
    streaks = sum(rng.uniform(.3, 1) * np.sin(xx * f + rng.uniform(0, 6.3))
                  for f in rng.uniform(18, 70, 6))
    streaks = 0.82 + 0.18 * streaks / np.abs(streaks).max()
    img = base + band1[..., None] * streaks[..., None] * np.array([70, 150, 170]) * .55 \
        + band2[..., None] * streaks[..., None] * np.array([170, 90, 190]) * .55
    # a calm horizon of light low down, like the lake in the bot's cards
    img += np.exp(-((yy - .80) / .12) ** 2)[..., None] * np.array([60, 45, 95]) * .5
    img = np.clip(img, 0, 255).astype(np.uint8)
    return Image.fromarray(img).filter(ImageFilter.GaussianBlur(3 * S))


def glow_ellipse(img, box, colour, blur, strength=120):
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).ellipse(box, fill=strength)
    m = m.filter(ImageFilter.GaussianBlur(blur))
    return Image.composite(Image.new("RGB", img.size, colour), img, m)


def crescent(img, cx, cy, r):
    img = glow_ellipse(img, [cx - r * 1.9, cy - r * 1.9, cx + r * 1.9, cy + r * 1.9], (150, 120, 200), r * .8, 110)
    m = Image.new("L", img.size, 0)
    d = ImageDraw.Draw(m)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    d.ellipse([cx - r * .45, cy - r * 1.15, cx + r * 1.45, cy + r * .75], fill=0)
    return Image.composite(Image.new("RGB", img.size, (242, 224, 172)), img, m)


def stars(d, seed, keep_clear):
    rnd = random.Random(seed)
    for _ in range(900):
        x, y = rnd.uniform(0, N), rnd.uniform(0, N * .78)
        if any(a <= x <= c and b <= y <= e for a, b, c, e in keep_clear):
            continue
        rr = rnd.choice([.6, .8, 1.0, 1.4, 1.9]) * S
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(255, 248, 235, rnd.randint(60, 230)))
    for fx, fy, rr in [(.30, .20, 9), (.74, .24, 11), (.22, .42, 7), (.80, .45, 8), (.66, .14, 6)]:
        x, y, rr = N * fx, N * fy, rr * S
        d.line([(x - rr, y), (x + rr, y)], fill=(255, 248, 235, 235), width=S)
        d.line([(x, y - rr), (x, y + rr)], fill=(255, 248, 235, 235), width=S)


def centred(d, y, text, f, fill, spacing=0):
    if spacing:
        ws = [d.textlength(ch, font=f) for ch in text]
        x = C - (sum(ws) + spacing * (len(text) - 1)) / 2
        for ch, w in zip(text, ws):
            d.text((x, y), ch, font=f, fill=fill)
            x += w + spacing
    else:
        d.text((C - d.textlength(text, font=f) / 2, y), text, font=f, fill=fill)


def envelope(d, cx, cy, w):
    """A sealed letter — confessions."""
    h = w * .64
    box = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
    d.rounded_rectangle(box, radius=w * .06, outline=GOLD, width=3 * S)
    d.line([(box[0] + 4 * S, box[1] + 4 * S), (cx, cy + h * .08), (box[2] - 4 * S, box[1] + 4 * S)],
           fill=GOLD, width=3 * S, joint="curve")
    r = w * .11                                               # wax seal with a tiny heart
    d.ellipse([cx - r, cy + h * .08 - r, cx + r, cy + h * .08 + r], fill=(176, 92, 120), outline=GOLD, width=2 * S)
    hy, hs = cy + h * .08, r * .45
    d.polygon([(cx, hy + hs), (cx - hs, hy - hs * .1), (cx - hs * .5, hy - hs * .7), (cx, hy - hs * .3),
               (cx + hs * .5, hy - hs * .7), (cx + hs, hy - hs * .1)], fill=CREAM)


def bubbles(d, cx, cy, w):
    """Two overlapping speech bubbles — the community chat."""
    for dx, dy, s, tail in ((-w * .17, -w * .05, 1.0, "left"), (w * .19, w * .07, .82, "right")):
        bw, bh = w * .58 * s, w * .40 * s
        x0, y0 = cx + dx - bw / 2, cy + dy - bh / 2
        d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=bh * .45, fill=(40, 26, 70, 255),
                            outline=GOLD, width=3 * S)
        tx = x0 + bw * (.22 if tail == "left" else .78)
        sign = -1 if tail == "left" else 1
        d.polygon([(tx - bw * .08, y0 + bh - 2 * S), (tx + sign * bw * .10, y0 + bh + bh * .30),
                   (tx + bw * .08, y0 + bh - 2 * S)], fill=(40, 26, 70, 255))
        d.line([(tx - bw * .08, y0 + bh - 1 * S), (tx + sign * bw * .10, y0 + bh + bh * .30),
                (tx + bw * .08, y0 + bh - 1 * S)], fill=GOLD, width=3 * S, joint="curve")
        for k in (-1, 0, 1):                                  # "…" inside
            px, py, pr = x0 + bw / 2 + k * bw * .17, y0 + bh / 2, bw * .045
            d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=CREAM)


def pfp(seed, subtitle, motif, out):
    img = sky(seed)
    img = glow_ellipse(img, [C - N * .30, N * .40, C + N * .30, N * .64], (25, 14, 45), N * .07, 150)  # text backdrop
    img = crescent(img, C, N * .215, N * .075)
    d = ImageDraw.Draw(img, "RGBA")
    stars(d, seed, keep_clear=[(N * .18, N * .38, N * .82, N * .70), (N * .38, N * .12, N * .62, N * .32)])
    # gold rings, inside Telegram's circular crop
    for rr, a, wdt in ((N * .455, 230, 3 * S), (N * .438, 110, S)):
        d.ellipse([C - rr, C - rr, C + rr, C + rr], outline=GOLD + (a,), width=wdt)
    title = ImageFont.truetype(FD + "GreatVibes-Regular.ttf.ttf", 250 * S)
    centred(d, N * .36, "Avalon", title, CREAM)
    yl = N * .625
    d.line([(C - N * .20, yl), (C - N * .025, yl)], fill=GOLD, width=2 * S)
    d.line([(C + N * .025, yl), (C + N * .20, yl)], fill=GOLD, width=2 * S)
    k = 9 * S
    d.polygon([(C, yl - k), (C + k, yl), (C, yl + k), (C - k, yl)], fill=GOLD)
    sub = ImageFont.truetype(FD + "Cinzel.ttf", 46 * S)
    centred(d, N * .645, subtitle, sub, LAV, spacing=10 * S)
    motif(d, C, N * .80, N * .17)
    img = img.resize((N // S, N // S), Image.LANCZOS)
    img.save(os.path.join(OUT, out), quality=93)
    print("wrote", out)


if __name__ == "__main__":
    pfp(11, "CONFESSIONS", envelope, "pfp-channel.jpg")
    pfp(23, "COMMUNITY", bubbles, "pfp-chat.jpg")
