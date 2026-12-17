#!/usr/bin/env python3
"""Brewed to Perfection: a sleepy owl barista pours a hilariously crooked
latte-art heart. Pure stdlib: own rasterizer + own PNG writer (zlib/struct).
Drawn at 2x supersample, box-downsampled to 1024x1024 for smooth edges.
Deterministic, no network, no fonts, no text.

v2 revision: the heart is an explicit asymmetric bezier outline (one lobe
~1.6x the other, deep top notch, comma-bent tip), rotated 17 degrees in
the coffee plane and then vertically squashed 0.55 so it lies flat INSIDE
an enlarged coffee ellipse with margin on every side. Rounded ruffled
tuft petals (no spikes, no hook), drowsy lid instead of a grumpy brow,
pitcher with a distinct spout lip + visible handle loop gripped by wing
finger bumps, curved apron with neck straps / waist bow / pocket spoon,
feet on the counter below the hem, steam only on the mug's right side,
lamp glow faded to a whisper.
"""
import math
import os
import struct
import zlib

SS = 2                 # supersample factor
W = H = 1024           # final size
CW, CH = W * SS, H * SS


def C(hexstr):
    h = hexstr.lstrip('#')
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ---- palette -------------------------------------------------------------
CREAM_BG   = C('#f7e3c2')
AMBER_BG   = C('#eecfa3')
WINDOW     = C('#fdf3d0')
WINDOW_FR  = C('#a9744f')
WOOD       = C('#9a6238')
WOOD_DARK  = C('#7c4c2a')
WOOD_TOP   = C('#b57e4c')
OWL        = C('#8a5a34')
OWL_DARK   = C('#6b4125')
OWL_LIGHT  = C('#a97a4b')
BELLY      = C('#f3e2c4')
FACE       = C('#f7ead0')
APRON      = C('#2e7d74')
APRON_DARK = C('#22635c')
APRON_LT   = C('#3f9a8f')
BEAK       = C('#f08c1e')
BEAK_DARK  = C('#c96f12')
CHEEK      = C('#f2a18a')
EYE_WHITE  = C('#fffdf6')
IRIS       = C('#3a2417')
STEEL      = C('#c9ced4')
STEEL_DARK = C('#8d959f')
STEEL_LT   = C('#e8ecf0')
MUG        = C('#c95f3d')
MUG_DARK   = C('#a34a2e')
MUG_LT     = C('#e07d55')
COFFEE     = C('#5a3520')
COFFEE_LT  = C('#74482c')
MILK       = C('#fffaf0')
CREMA      = C('#e8d9bd')
OUTLINE    = C('#54331c')


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.buf = bytearray(w * h * 3)

    def span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(round(x0)))
        x1 = min(self.w - 1, int(round(x1)))
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        self.buf[i:i + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)

    def rect(self, x, y, w, h, color):
        for yy in range(int(y), int(y + h)):
            self.span(yy, x, x + w - 1, color)

    def ellipse(self, cx, cy, rx, ry, color):
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self.span(y, cx - dx, cx + dx, color)

    def polygon(self, pts, color):
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(pts)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if yy1 == yy2:
                    continue
                if (yy1 <= y < yy2) or (yy2 <= y < yy1):
                    xs.append(x1 + (y - yy1) * (x2 - x1) / (yy2 - yy1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(y, xs[i], xs[i + 1], color)

    def stamp(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def thick_line(self, pts, width, color):
        r = width / 2
        step = max(1.0, r * 0.45)
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            dist = math.hypot(x2 - x1, y2 - y1)
            steps = max(1, int(dist / step))
            for s in range(steps + 1):
                t = s / steps
                self.stamp(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color)

    def blend_ellipse(self, cx, cy, rx, ry, color, alpha):
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(max(0, y0), min(self.h - 1, y1) + 1):
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            x0 = max(0, int(cx - dx))
            x1 = min(self.w - 1, int(cx + dx))
            base = (y * self.w + x0) * 3
            for x in range(x0, x1 + 1):
                i = base + (x - x0) * 3
                for k in range(3):
                    self.buf[i + k] = round(
                        self.buf[i + k] * (1 - alpha) + color[k] * alpha)


def P(x, y):
    """1024-space point -> canvas space."""
    return (x * SS, y * SS)


def pts(*coords):
    return [P(coords[i], coords[i + 1]) for i in range(0, len(coords), 2)]


def bez(p0, p1, p2, n=40):
    """Quadratic bezier in 1024-space -> canvas points."""
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append(P(u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                     u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
    return out


def cubic(p0, p1, p2, p3, n=28):
    """Cubic bezier in raw (unscaled) coordinates -> raw points."""
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0]
                    + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1]
                    + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def rot_ellipse_pts(cx, cy, rx, ry, deg, n=48):
    a = math.radians(deg)
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        out.append(P(cx + ex * math.cos(a) - ey * math.sin(a),
                     cy + ex * math.sin(a) + ey * math.cos(a)))
    return out


def rounded_rect_pts(x, y, w, h, r, n=8):
    out = []
    for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                       (x + r, y + h - r, 90), (x + r, y + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            out.append(P(cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def heart_pts(cx, cy, scale, tilt_deg, squash):
    """The crooked heart, built as an explicit outline so it READs as a
    heart first and wrong second. Natural space ~170 wide x 162 tall:
    left lobe ballooned (top y=-78, reaches x=-88), right lobe shrivelled
    to ~1/1.6 the size (top y=-52, reaches x=82), a deep visible notch at
    (-6,-28), and the bottom tip bent sideways to x=+34 like a comma.
    The outline is rotated tilt_deg IN the coffee plane, then squashed
    vertically by `squash` (perspective of the coffee surface), so the
    whole shape stays inside the coffee ellipse."""
    notch = (-6, -28)
    raw = []
    # notch -> over the big left lobe -> leftmost point
    raw += cubic(notch, (-34, -86), (-90, -84), (-88, -26))
    # left side sweeping down to the comma-bent tip (bent well sideways)
    raw += cubic((-88, -26), (-86, 30), (-24, 68), (44, 82))[1:]
    # right side back up (straighter, so the bend reads)
    raw += cubic((44, 82), (60, 40), (72, 12), (82, -16))[1:]
    # over the small right lobe, back into the notch
    raw += cubic((82, -16), (84, -50), (28, -64), notch)[1:]
    a = math.radians(tilt_deg)
    out = []
    for x, y in raw:
        x, y = x * scale, y * scale
        rx = x * math.cos(a) - y * math.sin(a)
        ry = (x * math.sin(a) + y * math.cos(a)) * squash
        out.append(P(cx + rx, cy + ry))
    return out


def petal(cv, cx, cy, rx, ry, deg, flip=False):
    """One rounded ruffled feather tuft: a solid dark scallop with only a
    whisper of lighter vane near the tip. (Hard outlines and centre shaft
    lines both read as coffee beans sitting on the head -- avoid.)"""
    a = math.radians(deg)
    if rx > ry:      # flopped sideways: long axis is x
        tx, ty = math.cos(a), math.sin(a)
    else:            # upright: long axis is y, tip up
        tx, ty = math.sin(a), -math.cos(a)
    if flip:
        tx, ty = -tx, -ty
    reach = max(rx, ry)
    cv.polygon(rot_ellipse_pts(cx, cy, rx, ry, deg), OWL_DARK)
    cv.polygon(rot_ellipse_pts(cx + tx * reach * 0.34, cy + ty * reach * 0.34,
                               rx * 0.46, ry * 0.50, deg),
               mix(OWL_DARK, OWL_LIGHT, 0.38))


def draw(cv):
    # ---- background: warm morning gradient -------------------------------
    for y in range(CH):
        t = y / CH
        cv.span(y, 0, CW - 1, mix(CREAM_BG, AMBER_BG, t))

    # ---- arched window, top-left ------------------------------------------
    arch = []
    for i in range(25):  # semicircle top
        a = math.pi + math.pi * i / 24
        arch.append(P(205 + 125 * math.cos(a), 235 + 125 * math.sin(a)))
    arch += pts(330, 470, 80, 470)
    cv.polygon([(x, y + 10 * SS) for x, y in arch], WINDOW_FR)
    inner = []
    for i in range(25):
        a = math.pi + math.pi * i / 24
        inner.append(P(205 + 108 * math.cos(a), 235 + 108 * math.sin(a)))
    inner += pts(313, 452, 97, 452)
    cv.polygon(inner, WINDOW)
    # pale sun + muntins
    cv.ellipse(*P(160, 190), 34 * SS, 34 * SS, C('#ffe9a8'))
    cv.thick_line(pts(205, 128, 205, 452), 9 * SS, WINDOW_FR)
    cv.thick_line(pts(97, 300, 313, 300), 9 * SS, WINDOW_FR)
    cv.rect(70 * SS, 462 * SS, 270 * SS, 16 * SS, WINDOW_FR)

    # ---- bunting, top-right ------------------------------------------------
    string = bez((560, 40), (780, 130), (1010, 30), 40)
    cv.thick_line(string, 4 * SS, C('#8a6a4a'))
    flag_cols = [C('#d98a68'), C('#7fb3a8'), C('#e6c26e'), C('#c97b84'),
                 C('#8fae7e'), C('#d98a68'), C('#7fb3a8')]
    for i, col in enumerate(flag_cols):
        t = 0.08 + i * 0.135
        u = 1 - t
        bx = u * u * 560 + 2 * u * t * 780 + t * t * 1010
        by = u * u * 40 + 2 * u * t * 130 + t * t * 30
        cv.polygon(pts(bx - 26, by + 2, bx + 26, by + 2, bx, by + 58), col)

    # ---- hanging lamp (glow faded to a whisper) ----------------------------
    cv.thick_line(pts(880, 0, 880, 120), 5 * SS, C('#6b4a2f'))
    cv.polygon(pts(880, 108, 800, 205, 960, 205), C('#3f7a70'))
    cv.ellipse(*P(880, 208), 80 * SS, 14 * SS, C('#2e5f56'))
    cv.ellipse(*P(880, 214), 26 * SS, 20 * SS, C('#ffe9a8'))
    cv.blend_ellipse(*P(880, 278), 82 * SS, 66 * SS, C('#ffdf9e'), 0.08)

    # ---- counter ------------------------------------------------------------
    cv.rect(0, 716 * SS, CW, 30 * SS, WOOD_TOP)
    cv.rect(0, 746 * SS, CW, CH - 746 * SS, WOOD)
    for i, yy in enumerate(range(800, 1024, 56)):
        cv.rect(0, yy * SS, CW, 5 * SS, WOOD_DARK)
    for xx in (140, 420, 700, 940):
        cv.rect(xx * SS, 800 * SS, 5 * SS, 50 * SS, WOOD_DARK)
        cv.rect((xx + 180) * SS, 912 * SS, 5 * SS, 50 * SS, WOOD_DARK)
    cv.rect(0, 716 * SS, CW, 7 * SS, C('#c98f57'))

    # spare coffee beans on the counter (left, clear of the wing)
    cv.blend_ellipse(*P(132, 742), 82 * SS, 14 * SS, C('#5f3c20'), 0.30)
    for bx, by, ang in ((96, 724, 25), (138, 735, -30), (178, 722, 60)):
        cv.polygon(rot_ellipse_pts(bx, by, 17, 12, ang), OWL_DARK)
        cv.thick_line(bez((bx - 12, by - 6), (bx, by + 4), (bx + 12, by - 4), 12),
                      3.5 * SS, C('#4c2c16'))

    # =====================================================================
    # OWL (center-left, behind counter)
    # =====================================================================
    ox, oy = 385, 470  # body centre-ish

    # body + head (one round mass, big head)
    cv.ellipse(*P(ox, 560), 198 * SS, 215 * SS, OUTLINE)
    cv.ellipse(*P(ox, 556), 190 * SS, 208 * SS, OWL)
    cv.ellipse(*P(ox, 345), 182 * SS, 172 * SS, OUTLINE)
    cv.ellipse(*P(ox, 341), 174 * SS, 165 * SS, OWL)

    # ruffled feather tufts: overlapping ROUNDED petals, one flopped
    # sideways on each side (no spikes, no hook)
    petal(cv, 242, 268, 24, 50, -38)    # left ear tuft, soft
    petal(cv, 528, 268, 24, 50, 38)     # right ear tuft, soft
    petal(cv, 260, 232, 46, 22, -30, flip=True)  # left flop, drooping
    petal(cv, 300, 202, 34, 52, -26)
    petal(cv, 344, 180, 36, 58, -9)
    petal(cv, 394, 174, 34, 54, 9)
    petal(cv, 440, 190, 34, 50, 30)
    petal(cv, 480, 222, 54, 24, 34)     # right flop, given up entirely

    # apron neck straps, drawn BEFORE the face disc so their tops tuck
    # behind the jaw and they emerge at the sides of the neck
    cv.thick_line(bez((ox - 72, 492), (ox - 60, 458), (ox - 30, 426), 16),
                  14 * SS, APRON_DARK)
    cv.thick_line(bez((ox + 72, 492), (ox + 60, 458), (ox + 30, 426), 16),
                  14 * SS, APRON_DARK)

    # face disc (heart-ish cream mask)
    cv.ellipse(*P(ox - 72, 352), 88 * SS, 96 * SS, FACE)
    cv.ellipse(*P(ox + 72, 352), 88 * SS, 96 * SS, FACE)
    cv.polygon(pts(ox - 120, 400, ox + 120, 400, ox, 512), FACE)

    # belly (kept inside the apron silhouette so nothing peeks out)
    cv.ellipse(*P(ox, 612), 112 * SS, 132 * SS, BELLY)

    # ---- left wing: smaller, tucked, tip resting on the counter -----------
    cv.polygon(rot_ellipse_pts(232, 652, 38, 88, 16), OUTLINE)
    cv.polygon(rot_ellipse_pts(233, 648, 33, 83, 16), OWL_DARK)
    for i in range(3):
        cv.thick_line(bez((218 + i * 15, 596), (210 + i * 15, 662),
                          (226 + i * 14, 716), 16), 5 * SS, OWL)
    cv.ellipse(*P(248, 728), 34 * SS, 12 * SS, OWL_DARK)  # tip on counter

    # ---- apron -------------------------------------------------------------
    # (neck straps already drawn, tucked behind the face disc)
    # rounded trapezoid: curved sides, curved hem
    apron = []
    apron += bez((ox - 83, 478), (ox, 464), (ox + 83, 478), 16)
    apron += bez((ox + 83, 478), (ox + 111, 556), (ox + 123, 632), 16)[1:]
    apron += bez((ox + 123, 632), (ox + 125, 692), (ox + 113, 740), 14)[1:]
    apron += bez((ox + 113, 740), (ox, 756), (ox - 113, 740), 16)[1:]
    apron += bez((ox - 113, 740), (ox - 125, 692), (ox - 123, 632), 14)[1:]
    apron += bez((ox - 123, 632), (ox - 111, 556), (ox - 83, 478), 16)[1:]
    cv.polygon([(x, y + 7 * SS) for x, y in apron], APRON_DARK)
    cv.polygon(apron, APRON)
    # strap buttons where the straps meet the bib
    for bx in (ox - 72, ox + 72):
        cv.ellipse(*P(bx, 490), 7 * SS, 7 * SS, BELLY)
    # waist ties: band + bow at the right side
    cv.thick_line(bez((ox - 121, 610), (ox, 626), (ox + 121, 610), 24),
                  16 * SS, APRON_DARK)
    cv.polygon(rot_ellipse_pts(ox + 138, 604, 27, 14, -32), APRON_DARK)
    cv.polygon(rot_ellipse_pts(ox + 140, 634, 27, 14, 32), APRON_DARK)
    cv.polygon(pts(ox + 126, 622, ox + 156, 678, ox + 124, 682), APRON_DARK)
    cv.ellipse(*P(ox + 124, 618), 10 * SS, 10 * SS, APRON)
    # spoon tucked in the pocket, bowl peeking out at an angle
    # (drawn before the pocket so the pocket swallows the handle)
    cv.thick_line(pts(ox + 42, 672, ox + 66, 610), 9 * SS, STEEL_DARK)
    cv.polygon(rot_ellipse_pts(ox + 73, 594, 14, 19, 20), STEEL_DARK)
    cv.polygon(rot_ellipse_pts(ox + 72, 592, 11, 16, 20), STEEL)
    cv.polygon(rot_ellipse_pts(ox + 69, 588, 5, 9, 20), STEEL_LT)
    # pocket + coffee-bean emblem (no text)
    cv.polygon(rounded_rect_pts(ox - 52, 648, 104, 76, 14), APRON_LT)
    cv.polygon(rounded_rect_pts(ox - 52, 648, 104, 20, 10), APRON_DARK)
    cv.polygon(rot_ellipse_pts(ox, 694, 16, 22, 18), COFFEE)
    cv.thick_line(bez((ox - 8, 676), (ox + 7, 694), (ox - 6, 712), 14),
                  4 * SS, BELLY)

    # ---- feet on the counter, in front of / below the apron hem -----------
    cv.blend_ellipse(*P(ox, 770), 128 * SS, 14 * SS, C('#5f3c20'), 0.30)
    for fx in (ox - 72, ox + 72):
        cv.ellipse(*P(fx, 760), 39 * SS, 18 * SS, OUTLINE)
        cv.ellipse(*P(fx, 757), 36 * SS, 16 * SS, BEAK)
        for t in (-22, 0, 22):  # toe bumps along the front edge
            cv.ellipse(*P(fx + t, 766), 13 * SS, 10 * SS, BEAK)
        for t in (-11, 11):     # toe grooves
            cv.thick_line(pts(fx + t, 756, fx + t, 772), 4 * SS, BEAK_DARK)

    # ---- face ----------------------------------------------------------------
    # LEFT eye: half-shut under a droopy curved lid (drowsy, not grumpy)
    ex, ey = ox - 74, 348
    cv.ellipse(*P(ex, ey), 47 * SS, 52 * SS, EYE_WHITE)
    cv.ellipse(*P(ex + 8, ey + 20), 25 * SS, 27 * SS, IRIS)
    cv.ellipse(*P(ex + 16, ey + 12), 8 * SS, 8 * SS, EYE_WHITE)
    lid = bez((ex - 52, ey - 16), (ex, ey - 74), (ex + 52, ey - 16), 24)
    lid += bez((ex + 52, ey - 16), (ex, ey + 42), (ex - 52, ey - 16), 24)[1:]
    cv.polygon(lid, OWL_LIGHT)
    # soft crease arc on the lid + the sagging lid edge
    cv.thick_line(bez((ex - 38, ey - 34), (ex, ey - 52), (ex + 38, ey - 34), 16),
                  5 * SS, C('#c9a877'))
    cv.thick_line(bez((ex - 52, ey - 16), (ex, ey + 42), (ex + 52, ey - 16), 24),
                  7 * SS, OUTLINE)
    # sleepy under-eye crease
    cv.thick_line(bez((ex - 32, ey + 60), (ex, ey + 74), (ex + 32, ey + 58), 16),
                  5 * SS, C('#c9a877'))
    # droopy brow: soft arc, outer ends sagging (no flat angry line)
    cv.thick_line(bez((ex - 44, ey - 58), (ex, ey - 84), (ex + 44, ey - 62), 16),
                  8 * SS, OWL_DARK)

    # RIGHT eye: wide open, locked onto the mug (pupil down-right)
    ex2, ey2 = ox + 76, 344
    cv.ellipse(*P(ex2, ey2), 50 * SS, 56 * SS, EYE_WHITE)
    cv.ellipse(*P(ex2 + 17, ey2 + 20), 27 * SS, 29 * SS, IRIS)
    cv.ellipse(*P(ex2 + 26, ey2 + 10), 9 * SS, 9 * SS, EYE_WHITE)
    cv.ellipse(*P(ex2 + 8, ey2 + 34), 5 * SS, 5 * SS, EYE_WHITE)
    # raised brow over the awake eye
    cv.thick_line(bez((ex2 - 44, ey2 - 70), (ex2 + 4, ey2 - 94),
                      (ex2 + 48, ey2 - 66), 16), 9 * SS, OWL_DARK)

    # beak (no concentration frown -- just sleepy)
    cv.polygon(pts(ox - 27, 418, ox + 27, 418, ox, 462), OUTLINE)
    cv.polygon(pts(ox - 21, 420, ox + 21, 420, ox, 454), BEAK)
    cv.thick_line(pts(ox - 21, 421, ox + 21, 421), 5 * SS, BEAK_DARK)

    # rosy cheeks
    cv.blend_ellipse(*P(ox - 128, 424), 34 * SS, 22 * SS, CHEEK, 0.55)
    cv.blend_ellipse(*P(ox + 130, 420), 34 * SS, 22 * SS, CHEEK, 0.55)

    # =====================================================================
    # RIGHT WING + MILK PITCHER (tilted, mid-pour)
    # =====================================================================
    # wing reaching out to the pitcher handle
    wing = bez((512, 568), (540, 524), (562, 488), 24)
    cv.thick_line(wing, 62 * SS, OUTLINE)
    cv.thick_line(wing, 52 * SS, OWL_DARK)
    for i in range(3):
        cv.thick_line(bez((528 + i * 14, 556 - i * 14), (548 + i * 10, 522 - i * 12),
                          (562, 494 - i * 6), 14), 5 * SS, OWL)

    # handle loop on the pitcher's left side, swung well clear of the body
    # so the loop's hole shows the background; the wing grips over it
    handle = bez((614, 408), (508, 434), (600, 508), 28)
    cv.thick_line(handle, 21 * SS, STEEL_DARK)
    cv.thick_line(handle, 12 * SS, STEEL)

    # pitcher body, tilted toward the mug
    pitcher = pts(610, 398, 712, 352, 752, 452, 718, 542, 638, 532, 600, 458)
    cv.polygon([(x + 6 * SS, y + 6 * SS) for x, y in pitcher], STEEL_DARK)
    cv.polygon(pitcher, STEEL)
    cv.polygon(pts(610, 398, 656, 378, 646, 534, 638, 532, 600, 458), STEEL_LT)
    # opening with milk surface
    cv.polygon(rot_ellipse_pts(666, 370, 58, 20, -24), STEEL_DARK)
    cv.polygon(rot_ellipse_pts(668, 372, 50, 15, -24), MILK)
    # distinct spout lip where the stream exits
    cv.polygon(pts(694, 356, 764, 404, 734, 434, 700, 400), STEEL)
    cv.polygon(pts(694, 356, 764, 404, 744, 420, 706, 384), STEEL_LT)
    cv.thick_line(pts(764, 404, 734, 434), 6 * SS, STEEL_DARK)

    # wing finger bumps wrapping the outer curve of the handle
    for fx, fy, ang in ((550, 438, -18), (538, 466, -4), (550, 494, 14)):
        cv.polygon(rot_ellipse_pts(fx, fy + 3, 18, 24, ang), OUTLINE)
        cv.polygon(rot_ellipse_pts(fx, fy, 15, 21, ang), OWL_DARK)
        cv.thick_line(bez((fx - 5, fy - 12), (fx - 8, fy), (fx - 4, fy + 13), 10),
                      4 * SS, OWL)
    cv.polygon(rot_ellipse_pts(580, 450, 14, 20, 30), OWL_DARK)  # thumb

    # =====================================================================
    # MUG (foreground right, oversized) + CROOKED HEART
    # =====================================================================
    mx, my = 750, 650  # rim centre; coffee ellipse rx178 ry64
    # shadow on counter
    cv.blend_ellipse(*P(mx + 6, 906), 205 * SS, 28 * SS, C('#5f3c20'), 0.40)
    # handle behind body, right side, kept inside the canvas
    handle_m = bez((mx + 186, my + 46), (mx + 252, my + 104), (mx + 168, my + 184), 28)
    cv.thick_line(handle_m, 42 * SS, MUG_DARK)
    cv.thick_line(handle_m, 30 * SS, MUG)
    # body: tapered, rounded bottom
    body = []
    body += pts(mx - 196, my, mx + 196, my, mx + 174, my + 196)
    for i in range(17):
        a = math.pi * i / 16
        body.append(P(mx + 174 * math.cos(a), my + 196 + 50 * math.sin(a)))
    body += pts(mx - 174, my + 196)
    cv.polygon([(x, y + 8 * SS) for x, y in body], MUG_DARK)
    cv.polygon(body, MUG)
    # soft highlight stripe
    cv.polygon(pts(mx - 158, my + 30, mx - 110, my + 30,
                   mx - 122, my + 200, mx - 148, my + 200), MUG_LT)
    # little painted dot row (no text)
    for i in range(5):
        cv.ellipse(*P(mx - 96 + i * 48, my + 152), 9 * SS, 9 * SS, CREAM_BG)

    # rim + coffee surface (seen from above enough to hold the heart)
    cv.ellipse(*P(mx, my), 202 * SS, 80 * SS, MUG_DARK)
    cv.ellipse(*P(mx, my - 3), 194 * SS, 74 * SS, BELLY)
    cv.ellipse(*P(mx, my - 2), 178 * SS, 64 * SS, COFFEE)
    cv.blend_ellipse(*P(mx - 30, my - 6), 140 * SS, 48 * SS, COFFEE_LT, 0.35)

    # THE CROOKED HEART: fully inside the coffee, tilted 17 deg, squashed
    # flat, one lobe ballooned, notch deep, tip bent like a comma.
    # Milk-white fill with a soft cream edge (offset halo + stroked rim).
    hx, hy = mx - 10, my - 4
    halo = heart_pts(hx, hy + 4, scale=1.16, tilt_deg=17, squash=0.55)
    cv.polygon(halo, CREMA)
    heart = heart_pts(hx, hy, scale=1.10, tilt_deg=17, squash=0.55)
    cv.thick_line(heart + [heart[0]], 7 * SS, CREMA)
    cv.polygon(heart, MILK)
    # stray milk blobs that missed, still on the coffee
    cv.ellipse(*P(mx - 130, my + 26), 15 * SS, 7 * SS, MILK)
    cv.ellipse(*P(mx + 126, my - 24), 11 * SS, 6 * SS, MILK)

    # ---- milk stream: from the spout lip down to the heart's notch --------
    # (notch lands at ~(743, 629) after the heart transform)
    stream = bez((756, 412), (774, 522), (743, 628), 40)
    n = len(stream)
    for i in range(n - 1):  # taper: thick at the lip, thin at landing
        wdt = (14 - 8 * i / n) * SS
        cv.thick_line([stream[i], stream[i + 1]], wdt, MILK)
    # small splash where it lands, beside the notch (not covering the heart)
    cv.ellipse(*P(743, 631), 21 * SS, 7 * SS, MILK)
    for dx, dy, r in ((-26, -12, 5), (24, -16, 5), (2, -26, 4)):
        cv.ellipse(*P(743 + dx, 628 + dy), r * SS, r * SS, MILK)
    # stray droplets mid-air (the wobble), kept off the pitcher body
    for dx, dy, r in ((796, 488, 6), (810, 568, 5), (790, 430, 4), (688, 564, 5)):
        cv.ellipse(*P(dx, dy), r * SS, int(r * 1.35) * SS, MILK)

    # ---- steam: right/back of the mug only, thin and pale -----------------
    # (never crosses the pitcher, the stream, or the heart)
    for sx, y0, y1, amp, phase in ((868, 606, 466, 22, 0.6),
                                   (920, 622, 512, 15, 2.4)):
        curl = []
        for i in range(33):
            t = i / 32
            curl.append(P(sx + amp * math.sin(t * 5.0 + phase),
                          y0 + (y1 - y0) * t))
        # two FULL passes (outer, then core): alternating per segment lets
        # each outer stamp swallow the previous core stamp -> beaded steam
        for width0, col in ((12, C('#ecd9b8')), (6, MILK)):
            for i in range(len(curl) - 1):
                t = i / len(curl)
                cv.thick_line([curl[i], curl[i + 1]],
                              (width0 - width0 / 3 * t) * SS, col)
    return cv


def downsample(cv):
    """2x2 box average -> final 1024x1024 RGB bytes."""
    out = bytearray(W * H * 3)
    src, sw = cv.buf, cv.w
    for y in range(H):
        r0 = (2 * y) * sw * 3
        r1 = (2 * y + 1) * sw * 3
        o = y * W * 3
        for x in range(W):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            j = o + 3 * x
            out[j] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            out[j + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) >> 2
            out[j + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) >> 2
    return bytes(out)


def write_png(path, rgb):
    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)

    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    png = (b'\x89PNG\r\n\x1a\n'
           + chunk(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 2, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(bytes(raw), 9))
           + chunk(b'IEND', b''))
    with open(path, 'wb') as f:
        f.write(png)
    os.chmod(path, 0o644)


def main():
    cv = draw(Canvas(CW, CH))
    rgb = downsample(cv)
    out_dir = '/output'
    try:
        os.makedirs(out_dir, exist_ok=True)
        write_png(os.path.join(out_dir, 'entry.png'), rgb)
    except OSError:
        out_dir = os.path.join(os.getcwd(), 'output')
        os.makedirs(out_dir, exist_ok=True)
        write_png(os.path.join(out_dir, 'entry.png'), rgb)


if __name__ == '__main__':
    main()
