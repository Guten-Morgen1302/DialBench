"""Colour math for the colour-similarity knob: sRGB <-> Lab and CIEDE2000, plus a palette generator whose
adjacent colours sit a requested CIEDE2000 distance apart."""

from __future__ import annotations

import math

_WHITE = (0.95047, 1.0, 1.08883)  # D65


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _unlin(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def rgb_to_lab(rgb) -> tuple[float, float, float]:
    r, g, b = (_lin(v / 255) for v in rgb)
    x = 0.4124564 * r + 0.3575761 * g + 0.1804375 * b
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = 0.0193339 * r + 0.1191920 * g + 0.9503041 * b

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116

    fx, fy, fz = f(x / _WHITE[0]), f(y / _WHITE[1]), f(z / _WHITE[2])
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def lab_to_rgb(lab) -> tuple[int, int, int]:
    L, a, b = lab
    fy = (L + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200

    def finv(t: float) -> float:
        return t**3 if t**3 > 216 / 24389 else (116 * t - 16) / (24389 / 27)

    x, y, z = finv(fx) * _WHITE[0], finv(fy) * _WHITE[1], finv(fz) * _WHITE[2]
    r = 3.2404542 * x - 1.5371385 * y - 0.4985314 * z
    g = -0.9692660 * x + 1.8760108 * y + 0.0415560 * z
    bl = 0.0556434 * x - 0.2040259 * y + 1.0572252 * z
    return tuple(int(round(max(0.0, min(1.0, _unlin(max(0.0, v)))) * 255)) for v in (r, g, bl))


def delta_e2000(lab1, lab2) -> float:
    L1, a1, b1 = lab1
    L2, a2, b2 = lab2
    c1, c2 = math.hypot(a1, b1), math.hypot(a2, b2)
    cbar7 = ((c1 + c2) / 2) ** 7
    g = 0.5 * (1 - math.sqrt(cbar7 / (cbar7 + 25**7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360 if c1p else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360 if c2p else 0.0
    dL, dC = L2 - L1, c2p - c1p
    if c1p * c2p == 0:
        dh = 0.0
    else:
        dh = h2p - h1p
        dh = dh - 360 if dh > 180 else dh + 360 if dh < -180 else dh
    dH = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(dh) / 2)
    Lbar, Cbar = (L1 + L2) / 2, (c1p + c2p) / 2
    if c1p * c2p == 0:
        hbar = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        hbar = (h1p + h2p) / 2
    else:
        hbar = (h1p + h2p + 360) / 2 if h1p + h2p < 360 else (h1p + h2p - 360) / 2
    t = (1 - 0.17 * math.cos(math.radians(hbar - 30)) + 0.24 * math.cos(math.radians(2 * hbar))
         + 0.32 * math.cos(math.radians(3 * hbar + 6)) - 0.20 * math.cos(math.radians(4 * hbar - 63)))
    sl = 1 + 0.015 * (Lbar - 50) ** 2 / math.sqrt(20 + (Lbar - 50) ** 2)
    sc, sh = 1 + 0.045 * Cbar, 1 + 0.015 * Cbar * t
    dtheta = 30 * math.exp(-(((hbar - 275) / 25) ** 2))
    rc = 2 * math.sqrt(Cbar**7 / (Cbar**7 + 25**7))
    rt = -math.sin(math.radians(2 * dtheta)) * rc
    return math.sqrt((dL / sl) ** 2 + (dC / sc) ** 2 + (dH / sh) ** 2 + rt * (dC / sc) * (dH / sh))


L0, C0, H0 = 62.0, 40.0, 20.0


def _lch(h: float):
    return (L0, C0 * math.cos(math.radians(h)), C0 * math.sin(math.radians(h)))


def _realized(prev_rgb, h: float) -> tuple[float, tuple[int, int, int]]:
    rgb = lab_to_rgb(_lch(h))
    return delta_e2000(rgb_to_lab(prev_rgb), rgb_to_lab(rgb)), rgb


def similar_palette(n: int, delta: float) -> list[tuple[int, int, int]]:
    """n colours whose ADJACENT pairs sit `delta` CIEDE2000 apart after sRGB clipping and rounding.

    Greedy chain: each colour is found by bisecting the hue step on the realized distance to the previous one.
    """
    h = H0
    prev = lab_to_rgb(_lch(h))
    out = [prev]
    for _ in range(n - 1):
        lo, hi = 0.05, 90.0
        for _ in range(50):
            mid = (lo + hi) / 2
            if _realized(prev, h + mid)[0] < delta:
                lo = mid
            else:
                hi = mid
        h += (lo + hi) / 2
        prev = _realized(prev, h)[1]
        out.append(prev)
    return out


def adjacent_delta_es(palette) -> list[float]:
    labs = [rgb_to_lab(c) for c in palette]
    return [delta_e2000(a, b) for a, b in zip(labs, labs[1:])]
