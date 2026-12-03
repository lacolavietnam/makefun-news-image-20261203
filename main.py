#!/usr/bin/env python3
"""THE WORLD TODAY -- a broadsheet front page for Thursday 3 December 2026.

This program draws a whole newspaper front page at run time and writes it to
/output/entry.png (or $MAKEFUN_OUTPUT_DIR/entry.png outside the grader).

Everything is drawn by this file alone, with the Python 3.13 standard library
only: a small software rasterizer (flat fills, distance-stroked lines, scanline
polygons), a hand-built stroke font for every headline and label, and its own
PNG encoder.  The page is rendered at 2048x2048 and box-downsampled to
1024x1024 so edges stay clean.  All pseudo-random detail (snow, stars, body
text bars) comes from a fixed-seed generator, so two runs write the same
bytes.

The page: a masthead and the date up top; a lead story on a winter storm
(lighthouse beam and a ferry in snow); then six smaller illustrated stories --
an orbital station docking, a desert solar park, a markets rally, the flu
season, the Alpine ski opener and a glowing deep-sea fish.
"""

import math
import os
import zlib
from array import array

# --------------------------------------------------------------------------
# Canvas
# --------------------------------------------------------------------------

SS = 2                      # supersample factor
W = H = 1024 * SS           # render size; final image is 1024x1024
FB = array("f", [0.0]) * (W * H * 3)
CLIP = [0, 0, W, H]         # current clipping rectangle


class Rng:
    """Deterministic linear congruential generator (fixed seeds only)."""

    def __init__(self, seed):
        self.state = seed & 0x7FFFFFFF

    def next(self):
        self.state = (self.state * 1103515245 + 12345) & 0x7FFFFFFF
        return self.state

    def frac(self):
        return self.next() / 2147483648.0

    def between(self, a, b):
        return a + (b - a) * self.frac()


def blend_px(x, y, col, a):
    if a <= 0.0:
        return
    if x < CLIP[0] or x >= CLIP[2] or y < CLIP[1] or y >= CLIP[3]:
        return
    i = (y * W + x) * 3
    if a >= 1.0:
        FB[i] = col[0]
        FB[i + 1] = col[1]
        FB[i + 2] = col[2]
    else:
        ia = 1.0 - a
        FB[i] = FB[i] * ia + col[0] * a
        FB[i + 1] = FB[i + 1] * ia + col[1] * a
        FB[i + 2] = FB[i + 2] * ia + col[2] * a


def fill_rect(x0, y0, x1, y1, col, a=1.0):
    x0 = max(CLIP[0], int(x0))
    y0 = max(CLIP[1], int(y0))
    x1 = min(CLIP[2], int(x1))
    y1 = min(CLIP[3], int(y1))
    if x1 <= x0 or y1 <= y0:
        return
    if a >= 1.0:
        seg = array("f", list(col) * (x1 - x0))
        n = len(seg)
        for y in range(y0, y1):
            i = (y * W + x0) * 3
            FB[i:i + n] = seg
    else:
        for y in range(y0, y1):
            for x in range(x0, x1):
                blend_px(x, y, col, a)


def fill_circle(cx, cy, r, col, a=1.0):
    x0 = max(CLIP[0], int(cx - r - 1))
    x1 = min(CLIP[2], int(cx + r + 2))
    y0 = max(CLIP[1], int(cy - r - 1))
    y1 = min(CLIP[3], int(cy + r + 2))
    rr = r + 0.5
    for y in range(y0, y1):
        dy = y - cy
        for x in range(x0, x1):
            d = math.hypot(x - cx, dy)
            if d < rr:
                cov = 1.0 if d <= r - 0.5 else rr - d
                blend_px(x, y, col, a * cov)


def fill_poly(points, col, a=1.0):
    """Scanline polygon fill (hard edges; the downsample softens them)."""
    ys = [p[1] for p in points]
    y0 = max(CLIP[1], int(min(ys)))
    y1 = min(CLIP[3], int(max(ys)) + 1)
    n = len(points)
    for y in range(y0, y1):
        yc = y + 0.5
        xs = []
        for i in range(n):
            xa, ya = points[i]
            xb, yb = points[(i + 1) % n]
            if (ya <= yc < yb) or (yb <= yc < ya):
                xs.append(xa + (yc - ya) * (xb - xa) / (yb - ya))
        if len(xs) < 2:
            continue
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            xa = max(CLIP[0], int(xs[k]))
            xb = min(CLIP[2], int(xs[k + 1]) + 1)
            for x in range(xa, xb):
                blend_px(x, y, col, a)


def fill_ellipse(cx, cy, rx, ry, col, a=1.0):
    pts = []
    for i in range(28):
        t = 2.0 * math.pi * i / 28
        pts.append((cx + rx * math.cos(t), cy + ry * math.sin(t)))
    fill_poly(pts, col, a)


def stroke_line(x0, y0, x1, y1, col, r, a=1.0):
    """Thick line with round caps, anti-aliased by distance coverage."""
    minx = max(CLIP[0], int(min(x0, x1) - r - 1))
    maxx = min(CLIP[2], int(max(x0, x1) + r + 2))
    miny = max(CLIP[1], int(min(y0, y1) - r - 1))
    maxy = min(CLIP[3], int(max(y0, y1) + r + 2))
    dx, dy = x1 - x0, y1 - y0
    l2 = dx * dx + dy * dy
    rr = r + 0.5
    rr2 = rr * rr
    for y in range(miny, maxy):
        for x in range(minx, maxx):
            if l2 == 0.0:
                d2 = (x - x0) ** 2 + (y - y0) ** 2
            else:
                t = ((x - x0) * dx + (y - y0) * dy) / l2
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                px, py = x0 + t * dx, y0 + t * dy
                d2 = (x - px) ** 2 + (y - py) ** 2
            if d2 < rr2:
                d = math.sqrt(d2)
                cov = 1.0 if d <= r - 0.5 else rr - d
                blend_px(x, y, col, a * cov)


def stroke_poly(points, col, r, a=1.0, close=False):
    for i in range(len(points) - 1):
        stroke_line(points[i][0], points[i][1],
                    points[i + 1][0], points[i + 1][1], col, r, a)
    if close and len(points) > 2:
        stroke_line(points[-1][0], points[-1][1],
                    points[0][0], points[0][1], col, r, a)


def stroke_circle(cx, cy, rad, col, r, a=1.0):
    pts = []
    for i in range(36):
        t = 2.0 * math.pi * i / 36
        pts.append((cx + rad * math.cos(t), cy + rad * math.sin(t)))
    stroke_poly(pts, col, r, a, close=True)


def lerp(c0, c1, t):
    return (c0[0] + (c1[0] - c0[0]) * t,
            c0[1] + (c1[1] - c0[1]) * t,
            c0[2] + (c1[2] - c0[2]) * t)


def bands(x, y, w, h, c0, c1, n=26):
    """Vertical colour gradient made of flat bands."""
    for i in range(n):
        fill_rect(x, y + i * h / n, x + w, y + (i + 1) * h / n + 1,
                  lerp(c0, c1, i / (n - 1)))


# --------------------------------------------------------------------------
# Stroke font.  Glyphs are polylines on a 6-wide, 9-tall grid (y down, the
# cap top is 0 and the baseline is 9).  Lowercase is set as small caps, the
# way a broadsheet sets its decks.
# --------------------------------------------------------------------------

FONT = {
    "A": [[(0, 9), (3, 0), (6, 9)], [(1.4, 5.8), (4.6, 5.8)]],
    "B": [[(0, 0), (0, 9)],
          [(0, 0), (3.4, 0), (4.8, 1.2), (4.8, 3.2), (3.4, 4.4), (0, 4.4)],
          [(0, 4.4), (3.8, 4.4), (5.2, 5.6), (5.2, 7.6), (3.8, 9), (0, 9)]],
    "C": [[(5.4, 2.2), (3.8, 0.4), (1.6, 0.4), (0.2, 2.2), (0.2, 6.8),
           (1.6, 8.6), (3.8, 8.6), (5.4, 6.8)]],
    "D": [[(0, 0), (0, 9)],
          [(0, 0), (3.2, 0), (5.4, 2.4), (5.4, 6.6), (3.2, 9), (0, 9)]],
    "E": [[(5.6, 0), (0, 0), (0, 9), (5.6, 9)], [(0, 4.5), (4.4, 4.5)]],
    "F": [[(5.6, 0), (0, 0), (0, 9)], [(0, 4.5), (4.2, 4.5)]],
    "G": [[(5.4, 2.2), (3.8, 0.4), (1.6, 0.4), (0.2, 2.2), (0.2, 6.8),
           (1.6, 8.6), (3.9, 8.6), (5.4, 7), (5.4, 5), (3.4, 5)]],
    "H": [[(0, 0), (0, 9)], [(6, 0), (6, 9)], [(0, 4.5), (6, 4.5)]],
    "I": [[(3, 0), (3, 9)], [(1, 0), (5, 0)], [(1, 9), (5, 9)]],
    "J": [[(5.4, 0), (5.4, 6.8), (3.8, 8.6), (1.6, 8.6), (0.2, 7)]],
    "K": [[(0, 0), (0, 9)], [(5.6, 0), (0.6, 4.6)], [(1.4, 3.8), (5.8, 9)]],
    "L": [[(0, 0), (0, 9), (5.6, 9)]],
    "M": [[(0, 9), (0, 0), (3, 4.6), (6, 0), (6, 9)]],
    "N": [[(0, 9), (0, 0), (6, 9), (6, 0)]],
    "O": [[(1.6, 0.4), (4.4, 0.4), (5.8, 2.2), (5.8, 6.8), (4.4, 8.6),
           (1.6, 8.6), (0.2, 6.8), (0.2, 2.2), (1.6, 0.4)]],
    "P": [[(0, 9), (0, 0), (3.8, 0), (5.4, 1.6), (5.4, 3.6), (3.8, 5),
           (0, 5)]],
    "Q": [[(1.6, 0.4), (4.4, 0.4), (5.8, 2.2), (5.8, 6.8), (4.4, 8.6),
           (1.6, 8.6), (0.2, 6.8), (0.2, 2.2), (1.6, 0.4)],
          [(3.8, 6.6), (6, 9)]],
    "R": [[(0, 9), (0, 0), (3.8, 0), (5.4, 1.6), (5.4, 3.6), (3.8, 5),
           (0, 5)], [(3.4, 5), (5.8, 9)]],
    "S": [[(5.4, 1.6), (3.8, 0.3), (1.9, 0.3), (0.4, 1.6), (0.4, 3.2),
           (1.7, 4.4), (4.3, 5.6), (5.6, 6.9), (5.6, 7.4), (4, 8.7),
           (1.9, 8.7), (0.4, 7.4)]],
    "T": [[(0, 0), (6, 0)], [(3, 0), (3, 9)]],
    "U": [[(0, 0), (0, 6.6), (1.6, 8.6), (4.4, 8.6), (6, 6.6), (6, 0)]],
    "V": [[(0, 0), (3, 9), (6, 0)]],
    "W": [[(0, 0), (1.2, 9), (3, 4), (4.8, 9), (6, 0)]],
    "X": [[(0, 0), (6, 9)], [(6, 0), (0, 9)]],
    "Y": [[(0, 0), (3, 4.4), (6, 0)], [(3, 4.4), (3, 9)]],
    "Z": [[(0, 0), (6, 0), (0, 9), (6, 9)]],
    "0": [[(1.4, 0.4), (4.2, 0.4), (5.4, 2.2), (5.4, 6.8), (4.2, 8.6),
           (1.4, 8.6), (0.2, 6.8), (0.2, 2.2), (1.4, 0.4)],
          [(1.2, 7.8), (4.4, 1.2)]],
    "1": [[(1.4, 1.8), (3.2, 0), (3.2, 9)], [(1.2, 9), (5, 9)]],
    "2": [[(0.4, 1.8), (1.8, 0.3), (4, 0.3), (5.6, 1.8), (5.6, 3.4),
           (0.2, 9), (5.8, 9)]],
    "3": [[(0.4, 1.6), (2, 0.3), (4.2, 0.3), (5.4, 1.8), (4, 4.3),
           (2.2, 4.3)],
          [(4, 4.3), (5.6, 5.8), (5.6, 7.4), (4.2, 8.7), (2, 8.7),
           (0.4, 7.2)]],
    "4": [[(3.8, 9), (3.8, 0), (0, 6.2), (6, 6.2)]],
    "5": [[(5.4, 0), (0.6, 0), (0.6, 4.2), (3.6, 4.2), (5.4, 5.8),
           (5.4, 7.4), (3.8, 8.7), (1.4, 8.7), (0.2, 7.6)]],
    "6": [[(5.2, 1.6), (3.4, 0.3), (1.6, 0.8), (0.4, 3), (0.4, 6.6),
           (1.8, 8.6), (4.2, 8.6), (5.5, 7), (5.5, 5.6), (4.2, 4.4),
           (0.4, 4.4)]],
    "7": [[(0.2, 0), (5.8, 0), (2.6, 9)]],
    "8": [[(1.9, 0.3), (4.1, 0.3), (5.2, 1.6), (4.1, 4.2), (1.9, 4.2),
           (0.8, 1.6), (1.9, 0.3)],
          [(1.7, 4.2), (4.3, 4.2), (5.6, 6.4), (4.3, 8.7), (1.7, 8.7),
           (0.4, 6.4), (1.7, 4.2)]],
    "9": [[(0.8, 7.4), (2.6, 8.7), (4.4, 8.2), (5.6, 6), (5.6, 2.4),
           (4.2, 0.4), (1.8, 0.4), (0.5, 2), (0.5, 3.6), (1.8, 4.8),
           (5.6, 4.8)]],
    ".": [[(2.1, 7.5), (2.1, 8.8)], [(3.2, 7.5), (3.2, 8.8)],
          [(4.3, 7.5), (4.3, 8.8)]],
    ",": [[(3.4, 7.4), (2.7, 9.3)]],
    ":": [[(3, 2.4)], [(3, 7.2)]],
    ";": [[(3, 2.4)], [(3.4, 7), (2.7, 9)]],
    "-": [[(1, 4.5), (5, 4.5)]],
    "'": [[(3.1, 0), (2.6, 1.9)]],
    "!": [[(3, 0), (3, 6.2)], [(3, 8.3)]],
    "?": [[(0.6, 1.8), (2, 0.3), (4.2, 0.3), (5.4, 1.8), (5.4, 3.2),
           (3, 5), (3, 6.4)], [(3, 8.3)]],
    "/": [[(1, 9), (5, 0)]],
    "(": [[(4.4, 0.6), (2.6, 2.6), (2.6, 6.4), (4.4, 8.4)]],
    ")": [[(1.6, 0.6), (3.4, 2.6), (3.4, 6.4), (1.6, 8.4)]],
    "+": [[(3, 2), (3, 7)], [(1, 4.5), (5, 4.5)]],
    "·": [[(3, 4.6)]],
    "°": [[(3, 0.5), (4.1, 1), (4.5, 2), (4, 3.1), (2.9, 3.5), (1.9, 3),
           (1.5, 2), (2, 0.9), (3, 0.5)]],
}

ADV = {"I": 5.2, ".": 3.4, ",": 3.4, ":": 3.4, ";": 3.4, "'": 3.2,
       "!": 3.4, "·": 3.6, "°": 4.4, "(": 4.6, ")": 4.6, "1": 6.2}


def adv_of(ch):
    return ADV.get(ch, 7.6)


def text_w(s, cap):
    unit = cap / 9.0
    return sum(adv_of(c) for c in s.upper()) * unit


def draw_text(x, y, s, cap, col, bold=False, align="l", a=1.0):
    """Draw text with its cap top at y; returns the drawn width."""
    s = s.upper()
    w = text_w(s, cap)
    if align == "c":
        x -= w / 2
    elif align == "r":
        x -= w
    unit = cap / 9.0
    r = unit * (0.95 if bold else 0.64)
    cx = x
    for ch in s:
        if ch == " ":
            cx += 4.6 * unit
            continue
        glyph = FONT.get(ch)
        if glyph:
            for line in glyph:
                pts = [(cx + px * unit, y + py * unit) for px, py in line]
                if len(pts) == 1:
                    stroke_line(pts[0][0], pts[0][1], pts[0][0], pts[0][1],
                                col, r, a)
                else:
                    stroke_poly(pts, col, r, a)
        cx += adv_of(ch) * unit
    return w


def wrap_text(s, cap, maxw):
    words = s.upper().split()
    lines = []
    cur = ""
    for wd in words:
        trial = wd if not cur else cur + " " + wd
        if text_w(trial, cap) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def draw_wrapped(x, y, s, cap, col, maxw, lh, bold=False, align="l"):
    lines = wrap_text(s, cap, maxw)
    for i, ln in enumerate(lines):
        draw_text(x, y + i * lh, ln, cap, col, bold, align)
    return len(lines)


def bar_block(x, y, w, rows, lh, seed, col, hgt=8):
    """A column of body text suggested by ruled bars, never fake letters."""
    rng = Rng(seed)
    for i in range(rows):
        ln = w * (0.86 + 0.14 * rng.frac())
        if i == rows - 1:
            ln = w * (0.4 + 0.3 * rng.frac())
        fill_rect(x, y + i * lh, x + ln, y + i * lh + hgt, col, 0.5)


# --------------------------------------------------------------------------
# Palette
# --------------------------------------------------------------------------

PAPER = (243, 236, 220)
PAPER_D = (232, 222, 198)
INK = (28, 25, 21)
MUTE = (96, 89, 74)
RULE = (122, 113, 94)
RED = (166, 42, 34)
BLUE = (36, 72, 120)
TEAL = (28, 96, 96)
GREEN = (34, 122, 70)
OCHRE = (196, 138, 44)
WHITE = (250, 249, 245)


def frame(x, y, w, h, col=INK, lw=4):
    fill_rect(x, y, x + w, y + lw, col)
    fill_rect(x, y + h - lw, x + w, y + h, col)
    fill_rect(x, y, x + lw, y + h, col)
    fill_rect(x + w - lw, y, x + w, y + h, col)


def picture(x, y, w, h, painter):
    """Run a painter inside a framed, clipped box."""
    global CLIP
    old = CLIP
    CLIP = [max(0, int(x)), max(0, int(y)),
            min(W, int(x + w)), min(H, int(y + h))]
    painter(x, y, w, h)
    CLIP = old
    frame(x, y, w, h, INK, 5)


# --------------------------------------------------------------------------
# Illustrations
# --------------------------------------------------------------------------

def paint_storm(x, y, w, h):
    # Sky and sea, banded.
    bands(x, y, w, h * 0.62, (26, 38, 60), (96, 112, 134))
    bands(x, y + h * 0.62, w, h * 0.38, (26, 66, 76), (14, 38, 50))
    rng = Rng(101)
    # Distant headland, right.
    fill_poly([(x + w * 0.86, y + h * 0.62), (x + w * 0.94, y + h * 0.47),
               (x + w, y + h * 0.52), (x + w, y + h * 0.62)], (20, 28, 42), 0.65)
    # Rocks, lower left.
    rocks = [(x, y + h), (x, y + h * 0.60), (x + w * 0.09, y + h * 0.50),
             (x + w * 0.19, y + h * 0.60), (x + w * 0.25, y + h * 0.78),
             (x + w * 0.27, y + h)]
    fill_poly(rocks, (40, 38, 36))
    fill_poly([(x, y + h * 0.60), (x + w * 0.09, y + h * 0.50),
               (x + w * 0.19, y + h * 0.60), (x + w * 0.155, y + h * 0.655),
               (x + w * 0.085, y + h * 0.565), (x, y + h * 0.665)],
              (238, 240, 244), 0.9)
    # Lighthouse.
    lx = x + w * 0.115
    base = y + h * 0.565
    top = y + h * 0.10
    wb, wt = w * 0.036, w * 0.024
    fill_poly([(lx - wb, base), (lx - wt, top), (lx + wt, top),
               (lx + wb, base)], (238, 236, 228))
    for f0, f1 in ((0.30, 0.44), (0.62, 0.76)):
        ya = base + (top - base) * f0
        yb = base + (top - base) * f1
        wa = wb + (wt - wb) * f0
        wc = wb + (wt - wb) * f1
        fill_poly([(lx - wa, ya), (lx + wa, ya), (lx + wc, yb),
                   (lx - wc, yb)], RED)
    lamp_y = top - h * 0.055
    fill_rect(lx - wt * 1.5, lamp_y, lx + wt * 1.5, top, (24, 24, 26))
    fill_rect(lx - wt * 0.95, lamp_y + 3, lx + wt * 0.95, top - 3,
              (255, 232, 150))
    fill_poly([(lx - wt * 1.9, lamp_y), (lx + wt * 1.9, lamp_y),
               (lx, lamp_y - h * 0.075)], (24, 24, 26))
    # The beam, sweeping right across the snow.
    lamp = (lx + wt * 0.6, lamp_y + h * 0.028)
    fill_poly([lamp, (x + w * 0.99, y + h * 0.10),
               (x + w * 0.99, y + h * 0.47)], (255, 240, 178), 0.16)
    fill_poly([lamp, (x + w * 0.99, y + h * 0.20),
               (x + w * 0.99, y + h * 0.37)], (255, 244, 196), 0.16)
    fill_circle(lamp[0], lamp[1], h * 0.045, (255, 240, 170), 0.35)
    # Ferry, riding the swell at right.
    fx, fy = x + w * 0.585, y + h * 0.80
    fw, fh = w * 0.335, h * 0.30
    fill_poly([(fx, fy - fh * 0.30), (fx + fw, fy - fh * 0.30),
               (fx + fw * 0.90, fy + fh * 0.28), (fx + fw * 0.10, fy + fh * 0.28)],
              (26, 26, 32))
    fill_rect(fx + fw * 0.02, fy - fh * 0.30, fx + fw * 0.98, fy - fh * 0.16,
              (178, 44, 36))
    fill_rect(fx + fw * 0.10, fy - fh * 0.62, fx + fw * 0.80, fy - fh * 0.30,
              (240, 238, 230))
    fill_rect(fx + fw * 0.20, fy - fh * 0.88, fx + fw * 0.62, fy - fh * 0.62,
              (240, 238, 230))
    for i in range(6):
        fill_rect(fx + fw * (0.15 + i * 0.105), fy - fh * 0.54,
                  fx + fw * (0.21 + i * 0.105), fy - fh * 0.40, (30, 44, 62))
    fill_rect(fx + fw * 0.66, fy - fh * 1.02, fx + fw * 0.76, fy - fh * 0.62,
              (24, 24, 26))
    fill_rect(fx + fw * 0.66, fy - fh * 1.02, fx + fw * 0.76, fy - fh * 0.90,
              (178, 44, 36))
    stroke_line(fx + fw * 0.30, fy - fh * 0.62, fx + fw * 0.30, fy - fh * 1.06,
                (20, 20, 22), 3.5)
    for i in range(3):
        fill_circle(fx + fw * (0.74 + i * 0.045), fy - fh * (1.10 + i * 0.13),
                    fh * (0.10 + i * 0.05), (210, 214, 218), 0.30)
    # Foam and wave strokes.
    for i in range(26):
        wx = x + rng.between(w * 0.30, w * 0.99)
        wy = y + h * rng.between(0.68, 0.97)
        ln = rng.between(14, 44)
        stroke_line(wx, wy, wx + ln, wy - 3, (235, 242, 244), 3.2, 0.55)
    stroke_poly([(fx - fw * 0.05, fy + fh * 0.30), (fx + fw * 0.2, fy + fh * 0.40),
                 (fx + fw * 0.55, fy + fh * 0.30)], (240, 246, 248), 5, 0.7)
    # Snowfall.
    for i in range(300):
        sx = x + rng.between(0, w)
        sy = y + rng.between(0, h * 0.94)
        fill_circle(sx, sy, rng.between(1.6, 3.4), (245, 248, 252), 0.85)


def paint_station(x, y, w, h):
    fill_rect(x, y, x + w, y + h, (14, 20, 42))
    rng = Rng(202)
    for i in range(70):
        fill_circle(x + rng.between(0, w), y + rng.between(0, h * 0.8),
                    rng.between(1.0, 2.2), (230, 236, 250), 0.8)
    # Earth, a great arc along the bottom.
    fill_circle(x + w * 0.5, y + h * 2.45, h * 1.95, (46, 98, 170))
    fill_ellipse(x + w * 0.30, y + h * 0.90, w * 0.10, h * 0.07, (74, 150, 96), 0.85)
    fill_ellipse(x + w * 0.66, y + h * 0.97, w * 0.13, h * 0.08, (74, 150, 96), 0.85)
    cx, cy = x + w * 0.46, y + h * 0.46
    # Solar wings.
    for sgn in (-1, 1):
        px0 = cx + sgn * w * 0.10
        px1 = cx + sgn * w * 0.335
        fill_rect(min(px0, px1), cy - h * 0.17, max(px0, px1), cy + h * 0.17,
                  (40, 78, 148))
        for i in range(1, 4):
            gx = px0 + (px1 - px0) * i / 4
            stroke_line(gx, cy - h * 0.17, gx, cy + h * 0.17, (140, 180, 225), 2)
        stroke_line(px0, cy - h * 0.17, px0, cy + h * 0.17, (140, 180, 225), 2)
    stroke_line(cx - w * 0.335, cy, cx + w * 0.335, cy, (168, 176, 190), 5)
    # Central module and docking ring.
    fill_rect(cx - w * 0.085, cy - h * 0.20, cx + w * 0.085, cy + h * 0.20,
              (203, 208, 216))
    frame(cx - w * 0.085, cy - h * 0.20, w * 0.17, h * 0.40, (90, 98, 112), 3)
    stroke_circle(cx, cy, h * 0.315, (172, 180, 194), 6)
    stroke_circle(cx, cy, h * 0.315, INK, 2)
    fill_circle(cx, cy, h * 0.075, (250, 214, 120))
    # Approaching capsule, upper right, with a dotted path.
    ax, ay = x + w * 0.845, y + h * 0.20
    for i in range(5):
        t = i / 5
        fill_circle(ax - t * w * 0.20, ay + t * h * 0.17, 2.4, (200, 210, 225), 0.8)
    # Capsule: nose toward the station (lower left), thruster behind it.
    fill_poly([(ax - w * 0.085, ay + h * 0.02), (ax - w * 0.045, ay - h * 0.075),
               (ax + w * 0.035, ay - h * 0.075), (ax + w * 0.035, ay + h * 0.075),
               (ax - w * 0.045, ay + h * 0.075)], (232, 234, 238))
    fill_circle(ax - w * 0.018, ay, h * 0.042, (70, 110, 160))
    fill_poly([(ax + w * 0.035, ay - h * 0.045), (ax + w * 0.085, ay),
               (ax + w * 0.035, ay + h * 0.045)], (250, 160, 60), 0.85)


def paint_solar(x, y, w, h):
    bands(x, y, w, h * 0.58, (168, 205, 232), (214, 232, 240), 14)
    fill_circle(x + w * 0.82, y + h * 0.24, h * 0.15, (250, 198, 70))
    for i in range(8):
        t = 2 * math.pi * i / 8
        stroke_line(x + w * 0.82 + math.cos(t) * h * 0.20,
                    y + h * 0.24 + math.sin(t) * h * 0.20,
                    x + w * 0.82 + math.cos(t) * h * 0.27,
                    y + h * 0.24 + math.sin(t) * h * 0.27, (250, 198, 70), 5)
    fill_rect(x, y + h * 0.58, x + w, y + h, (203, 160, 92))
    fill_rect(x, y + h * 0.58, x + w, y + h * 0.615, (188, 144, 78))
    rows = [(0.625, 0.095, 5), (0.735, 0.11, 5), (0.845, 0.12, 5)]
    for fy, ph, count in rows:
        pw = w * 0.165
        gap = (w * 0.94 - pw * count) / (count - 1)
        for i in range(count):
            px = x + w * 0.03 + i * (pw + gap)
            py = y + h * fy
            fill_poly([(px, py), (px + pw, py - h * 0.035),
                       (px + pw, py - h * 0.035 + h * ph),
                       (px, py + h * ph)], (30, 54, 100))
            for g in range(1, 3):
                gy = py - h * 0.035 * (1 - g / 3) + h * ph * g / 3
                stroke_line(px + 3, gy + h * 0.012, px + pw - 3,
                            gy - h * 0.023, (130, 168, 214), 2)
            stroke_line(px + pw * 0.5, py + h * ph, px + pw * 0.5,
                        py + h * ph + 6, (90, 70, 44), 4)


def paint_markets(x, y, w, h):
    fill_rect(x, y, x + w, y + h, (250, 248, 240))
    gx0, gy0 = x + w * 0.09, y + h * 0.10
    gx1, gy1 = x + w * 0.96, y + h * 0.88
    for i in range(1, 5):
        gy = gy0 + (gy1 - gy0) * i / 5
        stroke_line(gx0, gy, gx1, gy, (206, 200, 182), 2)
    for i in range(1, 7):
        gx = gx0 + (gx1 - gx0) * i / 7
        stroke_line(gx, gy0, gx, gy1, (206, 200, 182), 2)
    heights = [0.20, 0.30, 0.26, 0.42, 0.55]
    for i, hf in enumerate(heights):
        bx = gx0 + (gx1 - gx0) * (0.06 + i * 0.185)
        bw = (gx1 - gx0) * 0.115
        fill_rect(bx, gy1 - (gy1 - gy0) * hf, bx + bw, gy1, (110, 142, 188), 0.75)
    pts = [(gx0 + (gx1 - gx0) * fx, gy1 - (gy1 - gy0) * fy)
           for fx, fy in ((0.03, 0.18), (0.22, 0.30), (0.38, 0.24),
                          (0.55, 0.45), (0.72, 0.58), (0.86, 0.74),
                          (0.965, 0.86))]
    stroke_poly(pts, GREEN, 7)
    for px, py in pts:
        fill_circle(px, py, 6, GREEN)
        fill_circle(px, py, 2.6, WHITE)
    ex, ey = pts[-1]
    fill_poly([(ex, ey), (ex - 26, ey + 2), (ex - 6, ey + 20)], GREEN)
    stroke_line(gx0, gy0, gx0, gy1, INK, 4)
    stroke_line(gx0, gy1, gx1, gy1, INK, 4)
    draw_text(x + w * 0.115, y + h * 0.075, "+2.4", h * 0.21, GREEN, bold=True)


def paint_flu(x, y, w, h):
    fill_rect(x, y, x + w, y + h, (238, 243, 236))
    cx, cy = x + w * 0.22, y + h * 0.5
    stroke_circle(cx, cy, h * 0.335, RED, 7)
    fill_rect(cx - w * 0.028, cy - h * 0.20, cx + w * 0.028, cy + h * 0.20, RED)
    fill_rect(cx - w * 0.105, cy - h * 0.075, cx + w * 0.105, cy + h * 0.075, RED)
    # Thermometer.
    tx = x + w * 0.60
    stroke_line(tx, y + h * 0.16, tx, y + h * 0.66, INK, 13)
    stroke_line(tx, y + h * 0.40, tx, y + h * 0.66, RED, 8)
    fill_circle(tx, y + h * 0.76, h * 0.135, RED)
    for i in range(4):
        ty = y + h * (0.22 + i * 0.13)
        stroke_line(tx + w * 0.035, ty, tx + w * 0.085, ty, INK, 4)
    # Drifting virus motes.
    rng = Rng(303)
    for i in range(3):
        vx = x + w * rng.between(0.76, 0.93)
        vy = y + h * rng.between(0.2, 0.75)
        vr = h * 0.075
        fill_circle(vx, vy, vr, (140, 165, 110), 0.9)
        for k in range(6):
            t = 2 * math.pi * k / 6
            stroke_line(vx + math.cos(t) * vr, vy + math.sin(t) * vr,
                        vx + math.cos(t) * vr * 1.45, vy + math.sin(t) * vr * 1.45,
                        (140, 165, 110), 3.5, 0.9)


def paint_ski(x, y, w, h):
    bands(x, y, w, h * 0.55, (172, 208, 236), (208, 230, 244), 12)
    fill_poly([(x, y + h * 0.52), (x + w * 0.24, y + h * 0.16),
               (x + w * 0.46, y + h * 0.52)], (172, 192, 208))
    fill_poly([(x + w * 0.30, y + h * 0.55), (x + w * 0.58, y + h * 0.10),
               (x + w * 0.88, y + h * 0.55)], (240, 246, 250))
    fill_poly([(x + w * 0.58, y + h * 0.10), (x + w * 0.88, y + h * 0.55),
               (x + w * 0.70, y + h * 0.55)], (206, 218, 230))
    fill_rect(x, y + h * 0.55, x + w, y + h, (246, 249, 251))
    # Pines.
    for fx, fs in ((0.06, 0.30), (0.155, 0.22), (0.90, 0.28), (0.80, 0.19)):
        bx, by = x + w * fx, y + h * 0.94
        fill_rect(bx - 3, by - h * fs * 0.25, bx + 3, by, (96, 70, 44))
        for lvl in range(3):
            tw = w * 0.052 * fs * (1 - lvl * 0.26) * 3.2
            ty = by - h * fs * (0.2 + lvl * 0.26)
            fill_poly([(bx - tw / 2, ty), (bx + tw / 2, ty),
                       (bx, ty - h * fs * 0.34)], (34, 92, 54))
    # Lift line and chairs.
    stroke_line(x + w * 0.04, y + h * 0.13, x + w * 0.97, y + h * 0.44, INK, 3)
    for t in (0.3, 0.62):
        lx = x + w * (0.04 + 0.93 * t)
        ly = y + h * (0.13 + 0.31 * t)
        stroke_line(lx, ly, lx, ly + h * 0.10, INK, 3)
        fill_rect(lx - w * 0.022, ly + h * 0.10, lx + w * 0.022, ly + h * 0.155,
                  (178, 44, 36))
    # Skier, mid-slope.
    sx, sy = x + w * 0.47, y + h * 0.70
    stroke_line(sx - w * 0.075, sy + h * 0.125, sx + w * 0.06, sy + h * 0.165,
                INK, 4.5)
    stroke_line(sx - w * 0.045, sy + h * 0.14, sx + w * 0.09, sy + h * 0.10,
                INK, 4.5)
    stroke_line(sx, sy, sx + w * 0.018, sy - h * 0.115, INK, 6)
    stroke_line(sx + w * 0.018, sy - h * 0.115, sx + w * 0.052, sy - h * 0.03,
                RED, 8)
    stroke_line(sx + w * 0.018, sy - h * 0.115, sx - w * 0.028, sy - h * 0.045,
                RED, 8)
    stroke_line(sx + w * 0.045, sy - h * 0.05, sx + w * 0.085, sy + h * 0.045,
                INK, 3.5)
    fill_circle(sx + w * 0.026, sy - h * 0.155, h * 0.052, (240, 200, 150))
    fill_poly([(sx + w * 0.002, sy - h * 0.185), (sx + w * 0.052, sy - h * 0.185),
               (sx + w * 0.048, sy - h * 0.135), (sx + w * 0.006, sy - h * 0.135)],
              (36, 72, 120))


def paint_fish(x, y, w, h):
    fill_rect(x, y, x + w, y + h, (8, 18, 38))
    rng = Rng(404)
    for i in range(46):
        fill_circle(x + rng.between(0, w), y + rng.between(0, h),
                    rng.between(0.9, 2.0), (170, 200, 230), 0.5)
    for i in range(6):
        bx = x + w * rng.between(0.6, 0.95)
        by = y + h * rng.between(0.15, 0.8)
        stroke_circle(bx, by, rng.between(4, 9), (170, 200, 230), 2, 0.5)
    cx, cy = x + w * 0.42, y + h * 0.56
    # Tail and body.
    fill_poly([(cx + w * 0.16, cy - h * 0.05), (cx + w * 0.30, cy - h * 0.24),
               (cx + w * 0.315, cy + h * 0.14), (cx + w * 0.16, cy + h * 0.06)],
              (22, 34, 58))
    fill_ellipse(cx, cy, w * 0.185, h * 0.30, (26, 40, 66))
    stroke_poly([(cx - w * 0.185 + w * 0.185 * math.cos(t),
                  cy + h * 0.30 * math.sin(t))
                 for t in [i * 0.35 for i in range(19)]], (96, 128, 168), 3, 0.8)
    # Open mouth with teeth, facing left.
    fill_poly([(cx - w * 0.175, cy - h * 0.13), (cx - w * 0.055, cy + h * 0.02),
               (cx - w * 0.165, cy + h * 0.17)], (6, 10, 22))
    for i in range(4):
        txp = cx - w * (0.165 - i * 0.028)
        fill_poly([(txp, cy - h * (0.115 - i * 0.028)), (txp + w * 0.016,
                   cy - h * (0.115 - i * 0.028)), (txp + w * 0.008,
                   cy - h * (0.045 - i * 0.02))], (238, 240, 244))
    fill_circle(cx - w * 0.055, cy - h * 0.115, h * 0.038, (220, 232, 245))
    # The lure: a stalk and its glowing bulb.
    stroke_poly([(cx - w * 0.02, cy - h * 0.27), (cx - w * 0.10, cy - h * 0.44),
                 (cx - w * 0.185, cy - h * 0.42)], (120, 150, 185), 4)
    gx, gy = cx - w * 0.20, cy - h * 0.40
    fill_circle(gx, gy, h * 0.115, (255, 244, 180), 0.16)
    fill_circle(gx, gy, h * 0.075, (255, 244, 180), 0.30)
    fill_circle(gx, gy, h * 0.042, (255, 248, 205))
    # A small companion fish in the dark.
    fx2, fy2 = x + w * 0.80, y + h * 0.34
    fill_ellipse(fx2, fy2, w * 0.055, h * 0.085, (40, 60, 92), 0.85)
    fill_poly([(fx2 + w * 0.05, fy2 - h * 0.02), (fx2 + w * 0.095, fy2 - h * 0.07),
               (fx2 + w * 0.095, fy2 + h * 0.05)], (40, 60, 92), 0.85)
    fill_circle(fx2 - w * 0.03, fy2 - h * 0.015, 3, (220, 232, 245), 0.9)


# --------------------------------------------------------------------------
# The page
# --------------------------------------------------------------------------

def kicker(x, y, s):
    draw_text(x, y, s, 25, RED, bold=True)


def rule(x, y, w, thick=5, col=INK):
    fill_rect(x, y, x + w, y + thick, col)


def draw_page():
    fill_rect(0, 0, W, H, PAPER)
    # Outer double frame.
    stroke_poly([(30, 30), (W - 30, 30), (W - 30, H - 30), (30, H - 30)],
                INK, 3, close=True)
    stroke_poly([(44, 44), (W - 44, 44), (W - 44, H - 44), (44, H - 44)],
                INK, 1.6, close=True)

    M = 78                      # page margin
    R = W - M                   # right edge of the text block

    # --- Header strip ------------------------------------------------------
    draw_text(M, 60, "VOL. IX - NO. 334", 26, MUTE, bold=True)
    draw_text(W / 2, 60, "WORLD EDITION", 26, MUTE, bold=True, align="c")
    draw_text(R, 60, "LATE CITY FINAL", 26, MUTE, bold=True, align="r")
    rule(M, 104, R - M, 7)
    fill_rect(M, 118, R, 120, INK)

    # --- Masthead ----------------------------------------------------------
    draw_text(W / 2, 140, "THE WORLD TODAY", 152, INK, bold=True, align="c")
    rule(M, 322, R - M, 3, RULE)
    rule(M, 332, R - M, 9)

    # --- Dateline bar ------------------------------------------------------
    draw_text(M, 362, "WEATHER: SNOW IN THE NORTH", 24, MUTE, bold=True)
    draw_text(W / 2, 358, "THURSDAY, DECEMBER 3, 2026", 42, RED,
              bold=True, align="c")
    draw_text(R, 362, "ONE IMAGE, ONE DAY", 24, MUTE, bold=True, align="r")
    rule(M, 422, R - M, 3, RULE)

    # --- Lead story --------------------------------------------------------
    LX, LW = M, 1252            # lead column: x .. x+LW
    kicker(LX, 440, "THE LEAD - NORTHERN COAST")
    draw_text(LX, 492, "WINTER STORM LASHES", 82, INK, bold=True)
    draw_text(LX, 592, "THE NORTHERN COAST", 82, INK, bold=True)
    draw_text(LX, 692, "BY THE WORLD DESK · NORTHERN PORTS · THURSDAY",
              26, MUTE, bold=True)
    picture(LX, 724, 1032, 372, paint_storm)
    draw_text(LX + 516, 1114,
              "THE LIGHTHOUSE BEAM SWEEPS THE HARBOUR AS A FERRY",
              24, MUTE, align="c")
    draw_text(LX + 516, 1146, "RIDES OUT THE GALE", 24, MUTE, align="c")
    # Narrow body column beside the picture.
    bar_block(LX + 1072, 732, 180, 22, 16.5, 55, INK)

    # --- Right rail --------------------------------------------------------
    RX, RW = 1406, 566
    rule(RX, 448, RW, 6)
    draw_text(RX, 468, "AT A GLANCE", 38, INK, bold=True)
    rule(RX, 518, RW, 2.5, RULE)
    glance = [
        ("STORM", "Ferries held as snow closes the northern ports"),
        ("SPACE", "A crew of four docks with the orbital station at dawn"),
        ("MARKETS", "Shares climb for a third day as December opens"),
        ("HEALTH", "Flu cases rise early; clinics extend their hours"),
    ]
    gy = 536
    for head, deck in glance:
        draw_text(RX, gy, head, 25, RED, bold=True)
        draw_wrapped(RX, gy + 33, deck, 22, INK, RW, 29)
        gy += 114
    rule(RX, gy + 4, RW, 2.5, RULE)
    draw_text(RX, gy + 20, "WEATHER AROUND THE WORLD", 26, INK, bold=True)
    cities = [("REYKJAVIK", "-2° SNOW"), ("LONDON", "6° RAIN"),
              ("CAIRO", "24° SUN"), ("SYDNEY", "29° CLEAR"),
              ("NEW YORK", "3° WIND")]
    wy = gy + 58
    for city, cond in cities:
        draw_text(RX, wy, city, 22, INK, bold=True)
        draw_text(RX + RW, wy, cond, 22, MUTE, bold=True, align="r")
        wy += 27

    rule(M, 1200, R - M, 3, RULE)

    # --- Second row: space, energy, markets -------------------------------
    cols = [M, 717, 1358]
    cw = 614
    stories2 = [
        ("SPACE", paint_station, "STATION WELCOMES ITS NEW CREW", 61),
        ("ENERGY", paint_solar, "DESERT SOLAR PARK SWITCHES ON", 62),
        ("MARKETS", paint_markets, "MARKETS RALLY FOR A THIRD DAY", 63),
    ]
    for cx, (kick, painter, head, seed) in zip(cols, stories2):
        picture(cx, 1228, cw, 180, painter)
        kicker(cx, 1422, kick)
        lines = wrap_text(head, 37, cw)
        for i, ln in enumerate(lines[:2]):
            draw_text(cx, 1466 + i * 46, ln, 37, INK, bold=True)
        bar_block(cx, 1562, cw, 2, 17, seed, INK)

    rule(M, 1596, R - M, 3, RULE)

    # --- Third row: health, sport, oceans ---------------------------------
    stories3 = [
        ("HEALTH", paint_flu, "FLU SEASON ARRIVES EARLY"),
        ("SPORT", paint_ski, "SKI SEASON OPENS IN THE ALPS"),
        ("OCEANS", paint_fish, "GLOWING FISH IN THE DEEP SEA"),
    ]
    for cx, (kick, painter, head) in zip(cols, stories3):
        picture(cx, 1624, cw, 164, painter)
        kicker(cx, 1802, kick)
        lines = wrap_text(head, 34, cw)
        for i, ln in enumerate(lines[:2]):
            draw_text(cx, 1842 + i * 44, ln, 34, INK, bold=True)

    # --- Footer ------------------------------------------------------------
    rule(M, 1932, R - M, 3, RULE)
    draw_text(W / 2, 1944,
              "THE DAY IN NUMBERS · -8° IN THE NORTH · 4 ASTRONAUTS DOCK"
              " · MARKETS +2.4", 20, BLUE, bold=True, align="c")
    draw_text(W / 2, 1974,
              "THE WORLD TODAY · THURSDAY, DECEMBER 3, 2026 · DRAWN FROM"
              " THE DAY'S WIRES", 19, MUTE, bold=True, align="c")


# --------------------------------------------------------------------------
# Downsample and PNG encoding
# --------------------------------------------------------------------------

def downsample():
    ow = W // SS
    out = array("f", [0.0]) * (ow * ow * 3)
    for y in range(ow):
        for x in range(ow):
            acc = [0.0, 0.0, 0.0]
            for dy in range(SS):
                base = ((y * SS + dy) * W + x * SS) * 3
                for dx in range(SS):
                    i = base + dx * 3
                    acc[0] += FB[i]
                    acc[1] += FB[i + 1]
                    acc[2] += FB[i + 2]
            o = (y * ow + x) * 3
            n = SS * SS
            out[o] = acc[0] / n
            out[o + 1] = acc[1] / n
            out[o + 2] = acc[2] / n
    return ow, out


def encode_png(w, h, px):
    raw = bytearray()
    prev = bytearray(w * 3)
    for y in range(h):
        row = bytearray(w * 3)
        base = y * w * 3
        for i in range(w * 3):
            v = int(px[base + i] + 0.5)
            row[i] = 0 if v < 0 else (255 if v > 255 else v)
        # Pick the cheapest of filters None/Sub/Up by signed-byte magnitude.
        best = None
        for ftype in (0, 1, 2):
            if ftype == 0:
                cand = bytes(row)
            elif ftype == 1:
                cand = bytes((row[i] - (row[i - 3] if i >= 3 else 0)) & 0xFF
                             for i in range(len(row)))
            else:
                cand = bytes((row[i] - prev[i]) & 0xFF
                             for i in range(len(row)))
            score = sum(b if b < 128 else 256 - b for b in cand)
            if best is None or score < best[0]:
                best = (score, ftype, cand)
        raw.append(best[1])
        raw.extend(best[2])
        prev = row

    def chunk(tag, data):
        c = zlib.crc32(tag)
        c = zlib.crc32(data, c) & 0xFFFFFFFF
        return len(data).to_bytes(4, "big") + tag + data + \
            c.to_bytes(4, "big")

    ihdr = w.to_bytes(4, "big") + h.to_bytes(4, "big") + \
        bytes([8, 2, 0, 0, 0])
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + \
        chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")


def main():
    draw_page()
    w, px = downsample()
    data = encode_png(w, w, px)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as fh:
        fh.write(data)
    print("wrote", path, len(data), "bytes")


if __name__ == "__main__":
    main()
