#!/usr/bin/env python3
"""One Image: The Cat Is Innocent.

A serene orange tabby meditates dead-centre, eyes closed, paws neatly
together -- while the Christmas tree lies toppled sideways behind it,
baubles scattered across the floor, and the tree's gold star sits
crookedly on the cat's head. Pure standard library: a small scanline
rasteriser draws flat shapes at 2x and box-downsamples for smooth
edges, then a zlib/struct PNG encoder writes /output/entry.png.
Deterministic: no randomness, no network, no input.
"""

import math
import os
import struct
import zlib

W = H = 1024
SS = 2                      # supersample factor
CW, CH = W * SS, H * SS

# Palette: warm cream room, deep green tree, loud orange cat.
WALL = (247, 232, 201)
WALL_SHADE = (238, 217, 178)
FLOOR = (196, 138, 90)
FLOOR_DARK = (172, 114, 70)
BASEBOARD = (255, 250, 238)
INK = (74, 44, 32)          # warm brown outline
GREEN = (34, 120, 66)
GREEN_DARK = (22, 92, 48)
GREEN_LIGHT = (58, 150, 84)
TRUNK = (122, 78, 46)
RED = (214, 40, 48)
RED_DARK = (168, 26, 36)
GOLD = (245, 183, 49)
GOLD_DARK = (214, 144, 26)
CAT = (244, 145, 52)
CAT_DARK = (216, 108, 32)
CAT_LIGHT = (255, 196, 120)
CREAM = (255, 240, 214)
PINK = (244, 140, 150)
WHITE = (255, 255, 255)


class Canvas:
    """RGB bytearray canvas; all coordinates are in final-image units."""

    def __init__(self):
        self.px = bytearray(CW * CH * 3)

    def _span(self, y, x0, x1, colour):
        if y < 0 or y >= CH:
            return
        x0 = max(0, x0)
        x1 = min(CW - 1, x1)
        if x1 < x0:
            return
        row = y * CW * 3
        self.px[row + x0 * 3:row + (x1 + 1) * 3] = bytes(colour) * (x1 - x0 + 1)

    def rect(self, x, y, w, h, colour):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self._span(yy, int(x * SS), int((x + w) * SS) - 1, colour)

    def ellipse(self, cx, cy, rx, ry, colour):
        y0 = int((cy - ry) * SS)
        y1 = int((cy + ry) * SS)
        for yy in range(y0, y1 + 1):
            t = ((yy / SS) - cy) / ry
            if abs(t) >= 1.0:
                continue
            half = rx * math.sqrt(1.0 - t * t)
            self._span(yy, int((cx - half) * SS), int((cx + half) * SS), colour)

    def outlined_ellipse(self, cx, cy, rx, ry, colour, outline=INK, ow=5):
        self.ellipse(cx, cy, rx + ow, ry + ow, outline)
        self.ellipse(cx, cy, rx, ry, colour)

    def polygon(self, pts, colour):
        ys = [p[1] for p in pts]
        y0 = int(min(ys) * SS)
        y1 = int(max(ys) * SS)
        n = len(pts)
        for yy in range(y0, y1 + 1):
            y = yy / SS
            nodes = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if (y1p <= y < y2p) or (y2p <= y < y1p):
                    nodes.append(x1 + (y - y1p) * (x2 - x1) / (y2p - y1p))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(yy, int(nodes[i] * SS), int(nodes[i + 1] * SS), colour)

    def line(self, x1, y1, x2, y2, width, colour):
        """Thick round-capped segment, evaluated in its bounding box."""
        r = width / 2.0
        bx0 = int((min(x1, x2) - r - 1) * SS)
        bx1 = int((max(x1, x2) + r + 1) * SS)
        by0 = int((min(y1, y2) - r - 1) * SS)
        by1 = int((max(y1, y2) + r + 1) * SS)
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy or 1.0
        for yy in range(max(0, by0), min(CH - 1, by1) + 1):
            y = yy / SS
            run_start = None
            for xx in range(max(0, bx0), min(CW - 1, bx1) + 1):
                x = xx / SS
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / length2))
                ddx = x - (x1 + t * dx)
                ddy = y - (y1 + t * dy)
                inside = ddx * ddx + ddy * ddy <= r * r
                if inside and run_start is None:
                    run_start = xx
                elif not inside and run_start is not None:
                    self._span(yy, run_start, xx - 1, colour)
                    run_start = None
            if run_start is not None:
                self._span(yy, run_start, min(CW - 1, bx1), colour)

    def polyline(self, pts, width, colour):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      width, colour)

    def arc(self, cx, cy, rx, ry, a0, a1, width, colour, steps=40):
        pts = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polyline(pts, width, colour)

    def outlined_polygon(self, pts, colour, outline=INK, ow=5):
        self.polygon(pts, colour)
        self.polyline(pts + [pts[0]], ow * 2, outline)

    def downsample(self):
        out = bytearray(W * H * 3)
        for y in range(H):
            for x in range(W):
                r = g = b = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * CW + x * SS) * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        r += self.px[i]
                        g += self.px[i + 1]
                        b += self.px[i + 2]
                o = (y * W + x) * 3
                n = SS * SS
                out[o] = r // n
                out[o + 1] = g // n
                out[o + 2] = b // n
        return bytes(out)


def star_points(cx, cy, r_out, r_in, tilt_deg):
    pts = []
    for i in range(10):
        r = r_out if i % 2 == 0 else r_in
        a = math.radians(tilt_deg - 90 + i * 36)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def bauble(c, cx, cy, r, colour, dark):
    c.outlined_ellipse(cx, cy, r, r, colour, ow=4)
    c.ellipse(cx, cy + r * 0.45, r * 0.82, r * 0.5, dark)
    c.ellipse(cx - r * 0.35, cy - r * 0.38, r * 0.28, r * 0.2, WHITE)


def draw_room(c):
    c.rect(0, 0, W, 770, WALL)
    c.rect(0, 0, W, 90, WALL_SHADE)                 # soft ceiling band
    c.rect(0, 742, W, 28, BASEBOARD)
    c.rect(0, 770, W, H - 770, FLOOR)
    for i, y in enumerate(range(812, H, 56)):       # floorboards
        c.rect(0, y, W, 5, FLOOR_DARK)
        c.rect((i * 317) % W, y - 51, 5, 51, FLOOR_DARK)
    # A plain round rug under the scene ties the composition together.
    c.outlined_ellipse(512, 905, 430, 92, (178, 62, 58), ow=4)
    c.ellipse(512, 905, 392, 78, (196, 84, 76))
    c.ellipse(512, 905, 330, 60, (178, 62, 58))


def draw_fallen_tree(c):
    # The tree lies on its side: trunk and stand at the left, foliage a
    # huge triangle running diagonally up to a bare tip at the right.
    # Stand, tipped with the trunk: a red pot on its side, legs splayed.
    c.outlined_polygon([(44, 560), (140, 606), (128, 716), (36, 676)],
                       RED_DARK, ow=4)
    c.line(70, 692, 34, 776, 20, INK)
    c.line(104, 700, 158, 766, 20, INK)
    c.line(52, 606, 132, 646, 8, RED)
    # Trunk, horizontal, running from the stand into the foliage base.
    c.outlined_polygon([(124, 606), (320, 576), (330, 652), (134, 692)],
                       TRUNK, ow=4)
    c.line(160, 632, 308, 606, 7, (96, 58, 34))
    # Foliage: three tiered triangles along one fallen diagonal axis,
    # widest at the base (lower left), narrowing to the bare tip at the
    # right. No vertical edge anywhere, so nothing reads as upright.
    tiers = [
        ([(150, 376), (520, 548), (292, 862)], GREEN_DARK),
        ([(336, 414), (712, 552), (452, 806)], GREEN),
        ([(552, 452), (962, 512), (626, 706)], GREEN_LIGHT),
    ]
    for pts, colour in tiers:
        c.outlined_polygon(pts, colour, ow=5)
    # Jagged branch shading inside the foliage.
    for x, y, s in [(300, 560, 84), (430, 660, 96), (580, 570, 80),
                    (712, 588, 66), (340, 740, 72), (828, 548, 50)]:
        c.polyline([(x - s, y), (x - s * 0.4, y + 26), (x, y),
                    (x + s * 0.4, y + 26), (x + s, y)], 9, GREEN_DARK)
    # Garland swooping across the fallen tree.
    garland = [(226, 500), (348, 606), (468, 508), (592, 612),
               (706, 528), (826, 584), (922, 528)]
    c.polyline(garland, 13, GOLD_DARK)
    c.polyline(garland, 7, GOLD)
    # Baubles still clinging to the branches.
    for cx, cy, r, col, dark in [
            (286, 540, 30, RED, RED_DARK), (398, 716, 32, GOLD, GOLD_DARK),
            (486, 548, 27, GOLD, GOLD_DARK), (648, 646, 29, RED, RED_DARK),
            (748, 552, 25, RED, RED_DARK), (860, 550, 22, GOLD, GOLD_DARK),
            (262, 676, 26, GOLD, GOLD_DARK)]:
        bauble(c, cx, cy, r, col, dark)
    # Bare tip where the star used to be: a little empty peg.
    c.line(946, 510, 984, 500, 12, TRUNK)


def draw_scatter(c):
    # Escaped baubles rolling across the floor, pine needles everywhere.
    for cx, cy, r, col, dark in [
            (150, 918, 34, RED, RED_DARK), (262, 956, 27, GOLD, GOLD_DARK),
            (806, 928, 32, GOLD, GOLD_DARK), (912, 884, 28, RED, RED_DARK),
            (700, 968, 24, RED, RED_DARK), (96, 838, 24, GOLD, GOLD_DARK)]:
        bauble(c, cx, cy, r, col, dark)
    for x, y in [(120, 880), (210, 900), (330, 930), (760, 880),
                 (860, 940), (640, 920), (180, 972), (940, 952)]:
        c.line(x, y, x + 34, y + 8, 6, GREEN_DARK)
        c.line(x + 8, y + 14, x + 40, y + 6, 6, GREEN)


def draw_cat(c):
    # Soft shadow so the sitter is planted, not floating.
    c.ellipse(512, 918, 250, 46, (150, 92, 58))
    # Tail curled tidily around the feet: a smooth ellipse arc passing
    # in front of the paws, tip tucked up at the right. Drawn first so
    # the body and paws sit over its roots.
    tail = []
    for i in range(41):
        a = math.radians(168 - 156 * i / 40)
        tail.append((512 + 222 * math.cos(a), 842 + 104 * math.sin(a)))
    tail.append((726, 792))
    c.polyline(tail, 66, INK)
    c.polyline(tail, 52, CAT)
    # Tabby rings across the visible front of the tail.
    for deg in (128, 96, 64, 34):
        a = math.radians(deg)
        cx, cy = 512 + 222 * math.cos(a), 842 + 104 * math.sin(a)
        c.line(cx - 6, cy - 24, cx + 8, cy + 24, 13, CAT_DARK)
    # Body: a prim pear, upright like a little statue.
    c.outlined_ellipse(512, 672, 196, 238, CAT, ow=6)
    c.ellipse(512, 712, 118, 168, CREAM)            # belly
    # Haunches either side.
    c.outlined_ellipse(356, 812, 78, 104, CAT, ow=5)
    c.outlined_ellipse(668, 812, 78, 104, CAT, ow=5)
    # Body stripes on the flanks.
    for sx, sy in [(352, 640), (344, 706), (672, 640), (680, 706)]:
        c.arc(sx, sy, 44, 30, -50, 50, 13, CAT_DARK)
    # Front legs straight down, paws neatly together.
    for lx in (468, 556):
        c.outlined_ellipse(lx, 802, 37, 104, CAT, ow=5)
        c.outlined_ellipse(lx, 902, 52, 30, CAT_LIGHT, ow=5)
        c.line(lx - 16, 888, lx - 16, 908, 6, INK)
        c.line(lx + 16, 888, lx + 16, 908, 6, INK)
    # One red bauble trapped innocently beside the right paw.
    bauble(c, 640, 916, 30, RED, RED_DARK)
    # Ears, tall and alert despite the serenity.
    c.outlined_polygon([(392, 330), (368, 150), (512, 252)], CAT, ow=6)
    c.outlined_polygon([(632, 330), (656, 150), (512, 252)], CAT, ow=6)
    c.polygon([(404, 300), (392, 196), (476, 258)], PINK)
    c.polygon([(620, 300), (632, 196), (548, 258)], PINK)
    # Head, chin up.
    c.outlined_ellipse(512, 392, 176, 158, CAT, ow=6)
    c.ellipse(512, 462, 104, 78, CREAM)             # muzzle patch
    # Forehead tabby stripes.
    for sx in (462, 512, 562):
        c.line(sx, 252, sx, 306, 14, CAT_DARK)
    c.line(356, 414, 402, 422, 12, CAT_DARK)        # cheek stripes
    c.line(668, 414, 622, 422, 12, CAT_DARK)
    # Serenely closed eyes: two calm downward curves.
    c.arc(438, 392, 40, 30, 15, 165, 11, INK)
    c.arc(586, 392, 40, 30, 15, 165, 11, INK)
    # Tiny nose and a small, blameless mouth.
    c.outlined_polygon([(492, 448), (532, 448), (512, 472)], PINK, ow=3)
    c.arc(488, 472, 24, 18, 0, 140, 8, INK)
    c.arc(536, 472, 24, 18, 40, 180, 8, INK)
    # Whiskers, perfectly composed.
    for x1, y1, x2, y2 in [(420, 452, 300, 428), (420, 474, 306, 480),
                           (604, 452, 724, 428), (604, 474, 718, 480)]:
        c.line(x1, y1, x2, y2, 6, INK)
    # Faint blush: butter wouldn't melt.
    c.ellipse(408, 452, 34, 18, (250, 170, 140))
    c.ellipse(616, 452, 34, 18, (250, 170, 140))
    # THE GIVEAWAY: the tree's gold star, perched crookedly on one ear.
    star = star_points(648, 168, 96, 42, 24)
    c.outlined_polygon(star, GOLD, outline=GOLD_DARK, ow=6)
    c.ellipse(648, 168, 20, 20, GOLD_DARK)
    # Two little sparkles: the star is still shining, on the wrong head.
    for sx, sy, s in [(772, 96, 26), (556, 66, 20)]:
        c.polygon([(sx, sy - s), (sx + s * 0.28, sy - s * 0.28),
                   (sx + s, sy), (sx + s * 0.28, sy + s * 0.28),
                   (sx, sy + s), (sx - s * 0.28, sy + s * 0.28),
                   (sx - s, sy), (sx - s * 0.28, sy - s * 0.28)], GOLD)


def write_png(path, rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main():
    c = Canvas()
    draw_room(c)
    draw_fallen_tree(c)
    draw_scatter(c)
    draw_cat(c)
    rgb = c.downsample()
    out = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
        write_png(out, rgb)
    except OSError:
        out = "entry.png"
        write_png(out, rgb)
    print("wrote", out)


if __name__ == "__main__":
    main()
