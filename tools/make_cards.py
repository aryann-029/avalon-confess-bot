"""Draws Avalon's original aurora-over-a-still-lake picture cards into assets/.
Run: python tools/make_cards.py   (needs Pillow, numpy and the Crimson Text font)"""
import os
import random
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 640
HZ = int(H * 0.62)                 # horizon
F = os.environ.get("CARD_FONT_DIR", "/usr/share/fonts/truetype/google-fonts/ofl/crimsontext/")  # Crimson Text fonts

def noise1d(rng, n, knots):
    k = rng.uniform(0, 1, knots + 3)
    xs = np.linspace(0, knots, n)
    i = xs.astype(int); t = xs - i; t = t * t * (3 - 2 * t)
    return k[i] * (1 - t) + k[i + 1] * t

def sky(seed):
    rng = np.random.default_rng(seed)
    y = np.linspace(0, 1, HZ)[:, None]
    top, bot = np.array([9, 8, 28]), np.array([62, 44, 100])
    img = (top + (bot - top) * (y ** 1.3)[..., None]) * np.ones((1, W, 1))
    rows = np.arange(HZ)[:, None].astype(np.float32)
    xs = np.linspace(0, 1, W)
    flip = rng.choice([-1, 1])
    for col, off, strength, h in [((110, 240, 210), 0.00, 1.35, 130),
                                   ((235, 140, 240), -0.08, 1.15, 110),
                                   ((150, 165, 255), 0.07, 0.55, 80)]:
        # a sweeping arc across the sky, like a ribbon of light
        t = xs if flip > 0 else 1 - xs
        arc = 0.78 - 0.52 * t + 0.09 * np.sin(t * 5.5 + 1.0) + off
        line = (arc + 0.035 * (noise1d(rng, W, 6) - 0.5)) * HZ
        d = rows - line[None, :]
        lower = np.exp(-(np.clip(d, 0, None) / 9.0) ** 2)
        upper = np.exp(np.clip(d, None, 0) / h)
        shape = np.where(d > 0, lower, upper)
        curtain = 0.45 + 0.55 * noise1d(rng, W, 90) ** 1.3
        reach = 0.15 + 0.85 * noise1d(rng, W, 4) ** 0.8
        a = shape * (curtain * reach)[None, :] * strength
        img = img + a[..., None] * np.array(col)[None, None, :] * 0.85
    sk = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    sk = sk.filter(ImageFilter.BoxBlur(1)).filter(ImageFilter.GaussianBlur(2))
    d = ImageDraw.Draw(sk, "RGBA")
    random.seed(seed)
    for _ in range(240):
        x, yy = random.uniform(0, W), random.uniform(0, HZ * 0.85)
        r = random.choice([0.5, 0.7, 0.9, 1.2, 1.6])
        d.ellipse([x - r, yy - r, x + r, yy + r], fill=(255, 248, 235, random.randint(100, 235)))
    # puffy cloud bank sitting on the horizon, lit from above
    cl = Image.new("L", (W // 2, HZ // 2), 0)
    cd = ImageDraw.Draw(cl)
    x = -30
    while x < W / 2 + 30:                       # clusters of puffs with gaps between them
        width = random.uniform(40, 120)
        for _ in range(int(width / 6)):
            cx = x + random.uniform(0, width)
            r = random.uniform(5, 13) * (1 + 0.7 * np.sin((cx - x) / width * 3.14))
            cy = HZ / 2 - r * random.uniform(0.2, 0.7) - 2
            cd.ellipse([cx - r * 1.3, cy - r, cx + r * 1.3, cy + r], fill=random.randint(170, 255))
        x += width + random.uniform(30, 110)
    cl = cl.filter(ImageFilter.GaussianBlur(3)).resize((W, HZ))
    shade = np.clip((np.linspace(0, 1, HZ)[:, None, None] - 0.75) / 0.25, 0, 1)
    cloud = (np.array([238, 214, 240]) * (1 - shade * 0.55) + np.array([120, 100, 150]) * shade * 0.55)
    cloud = Image.fromarray((cloud * np.ones((1, W, 1))).astype(np.uint8))
    sk = Image.composite(cloud, sk, cl.point(lambda v: int(v * 0.62)))
    return sk

def stone(d, cx, cy, rx, ry, seed):
    rnd = random.Random(seed)
    pts = []
    for k in range(18):
        a = k / 18 * 6.283
        f = 1 + rnd.uniform(-0.12, 0.12)
        pts.append((cx + rx * f * np.cos(a), cy + ry * f * np.sin(a) * (0.75 if np.sin(a) > 0 else 1)))
    d.polygon(pts, fill=(18, 18, 32, 255))
    d.chord([cx - rx * 0.85, cy - ry * 0.95, cx + rx * 0.7, cy + ry * 0.3], 190, 330, fill=(70, 66, 100, 200))

def card(seed, title, subtitle, out, middle=False):
    sk = sky(seed)
    hh = H - HZ
    refl = sk.crop((0, HZ - hh, W, HZ)).transpose(Image.FLIP_TOP_BOTTOM).filter(ImageFilter.GaussianBlur(3))
    arr = np.asarray(refl).astype(np.float32)
    fade = np.linspace(0.85, 0.30, hh)[:, None, None]
    arr = arr * fade + np.array([10, 12, 28]) * (1 - fade)
    arr[::3] *= 0.96                                            # faint ripples
    img = Image.new("RGB", (W, H)); img.paste(sk, (0, 0))
    img.paste(Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)), (0, HZ))
    d = ImageDraw.Draw(img, "RGBA")
    random.seed(seed + 3)
    spots = [(0.30, 0.55, 1.0), (0.38, 0.62, 0.6), (0.62, 0.70, 1.3), (0.70, 0.62, 0.7),
             (0.14, 0.82, 1.1), (0.88, 0.85, 1.6), (0.50, 0.90, 0.9)]
    for i, (fx, fy, sz) in enumerate(spots):
        cx = W * (fx + random.uniform(-0.04, 0.04)); cy = HZ + hh * fy
        s = (cy - HZ) / hh
        stone(d, cx, cy, (20 + 55 * s) * sz, (8 + 20 * s) * sz, seed * 10 + i)
    # legibility glow + title
    dy = H * 0.27 if middle else 0          # middle=True: centre the title block on the card
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).rounded_rectangle([W * 0.20, H * 0.05 + dy, W * 0.80, H * 0.40 + dy], radius=80, fill=255)
    glow = glow.filter(ImageFilter.GaussianBlur(55))
    img = Image.composite(Image.new("RGB", (W, H), (8, 6, 22)), img, glow.point(lambda v: int(v * 0.5)))
    d = ImageDraw.Draw(img)
    tf = ImageFont.truetype(F + "CrimsonText-SemiBold.ttf", 88)
    sf = ImageFont.truetype(F + "CrimsonText-Italic.ttf", 40)
    cream, lav, gold = (248, 240, 222), (226, 212, 244), (232, 205, 150)
    tw = d.textlength(title, font=tf)
    d.text(((W - tw) / 2, H * 0.085 + dy), title, font=tf, fill=cream)
    y = int(H * 0.275 + dy); half = 150
    d.line([W / 2 - half, y, W / 2 - 14, y], fill=gold, width=2); d.line([W / 2 + 14, y, W / 2 + half, y], fill=gold, width=2)
    d.polygon([(W / 2, y - 7), (W / 2 + 7, y), (W / 2, y + 7), (W / 2 - 7, y)], fill=gold)
    sw = d.textlength(subtitle, font=sf)
    d.text(((W - sw) / 2, H * 0.295 + dy), subtitle, font=sf, fill=lav)
    d.rounded_rectangle([22, 22, W - 22, H - 22], radius=16, outline=(214, 186, 128), width=2)
    img.save(out, quality=88)

A = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets") + os.sep
card(11, "A V A L O N   G A M E S", "gentle games for the night", A + "games.jpg")
card(23, "L E A D E R B O A R D", "the brightest stars", A + "top.jpg")
card(37, "A   F A L L I N G   S T A R", "catch it before it fades", A + "star.jpg", middle=True)
card(52, "M O O N W O R D", "find the word hidden in the sky", A + "moon.jpg")
print("ok")
