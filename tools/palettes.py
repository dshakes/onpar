"""Three palettes, each written once, in OKLCH. tools/brand.py applies the chosen one.

OKLCH because its first number is how light a colour looks. The four colours that carry a
meaning share one lightness and nearly one chroma in each theme, so no meaning shouts over
another. Hex is worked out here and nowhere else. Why these three, and which one is
applied: docs/brand/palettes.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

Lch = tuple[float, float, float]


def _linear(c: Lch) -> tuple[float, float, float]:
    lum, chroma, hue = c
    a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
    x = (lum + 0.3963377774 * a + 0.2158037573 * b) ** 3
    y = (lum - 0.1055613458 * a - 0.0638541728 * b) ** 3
    z = (lum - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (
        4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z,
        -1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z,
        -0.0041960863 * x - 0.7034186147 * y + 1.7076147010 * z,
    )


def to_hex(c: Lch) -> str:
    """sRGB, giving up chroma, not lightness or hue, when a colour is outside it."""
    lum, chroma, hue = c
    while any(not -1e-4 <= v <= 1 + 1e-4 for v in _linear((lum, chroma, hue))):
        chroma -= 0.002
    out = "#"
    for v in _linear((lum, chroma, hue)):
        v = min(1.0, max(0.0, v))
        v = 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
        out += f"{round(255 * v):02X}"
    return out


@dataclass(frozen=True)
class Palette:
    name: str
    title: str
    idea: str
    #: Hue of the greys, and how much of it they carry.
    hue: float
    tint: float
    #: Hues of the four meanings: open or proven, paid, estimate, refused.
    open: float
    paid: float
    estimate: float
    refused: float
    #: Chroma of those four on a dark ground and on a light one.
    strength: tuple[float, float]
    #: The light page's own hue: paper is not the dark ground turned round.
    paper: float

    def oklch(self, theme: str) -> dict[str, Lch]:
        dark = theme == "dark"
        h, t = (self.hue, self.tint) if dark else (self.paper, self.tint * 0.55)
        c = self.strength[0 if dark else 1]

        def grey(lum: float, k: float = 1.0) -> Lch:
            return (lum, t * k, h)

        if dark:
            base = {
                "bg": grey(0.168),
                "surface": grey(0.204, 1.1),
                "raised": grey(0.242, 1.2),
                "sunken": grey(0.150),
                "line": grey(0.300, 1.3),
                "line-strong": grey(0.405, 1.4),
                "edge": grey(0.560, 1.4),
                "ink": grey(0.940, 0.5),
                "ink2": grey(0.735, 1.0),
                "weight": grey(0.560, 1.2),
                "weight-lit": grey(0.900, 0.6),
            }
            lum, wash = 0.790, 0.255
        else:
            base = {
                "bg": grey(0.968),
                "surface": grey(0.992, 0.4),
                "raised": grey(0.940, 1.3),
                "sunken": grey(0.952, 1.2),
                "line": grey(0.890, 1.6),
                "line-strong": grey(0.795, 2.0),
                "edge": grey(0.600, 2.2),
                "ink": grey(0.215, 2.2),
                "ink2": grey(0.450, 2.4),
                "weight": grey(0.630, 2.0),
                "weight-lit": grey(0.320, 2.2),
            }
            lum, wash = 0.470, 0.930
        w = 0.32 if dark else 0.30
        on = grey(0.168) if dark else grey(0.992, 0.4)
        return base | {
            "accent": (lum, c, self.open),
            "accent-hover": (lum + (0.045 if dark else -0.05), c, self.open),
            "on-accent": on,
            "accent-text": (lum, c, self.open),
            "accent-wash": (wash, c * w, self.open),
            "mark-open": (lum if dark else 0.540, c * 1.08, self.open),
            "context": (0.590 if dark else 0.620, c * 0.72, self.open),
            "violet": (lum - 0.02 if dark else lum, c * 1.05, self.paid),
            "amber": (lum, c, self.estimate),
            "amber-wash": (wash, c * w, self.estimate),
            "red": (lum - 0.04 if dark else lum, c * 1.25, self.refused),
            "red-wash": (wash, c * w, self.refused),
            "on-red": on,
        }

    def hex(self, theme: str) -> dict[str, str]:
        return {k: to_hex(v) for k, v in self.oklch(theme).items()}

    def terminal(self) -> dict[str, str]:
        """Mid-tones that read on a black and on a white terminal, 3 to 1 on each."""
        c = max(self.strength) * 1.1
        return {
            "incumbent": to_hex((0.625, c, self.paid)),
            "candidate": to_hex((0.620, c, self.open)),
            "proof": to_hex((0.620, c, self.open)),
            "estimate": to_hex((0.625, c, self.estimate)),
            "alarm": to_hex((0.620, c * 1.35, self.refused)),
            "muted": to_hex((0.600, 0.014, self.hue)),
            "ink2": to_hex((0.600, 0.014, self.hue)),
        }


PALETTES = {
    p.name: p
    for p in (
        Palette(
            "patina",
            "Patina",
            "A circuit board: a dark solder-mask ground, copper that has weathered to "
            "verdigris, and bare copper where nothing is proven yet.",
            hue=192,
            tint=0.013,
            open=172,
            paid=296,
            estimate=62,
            refused=28,
            strength=(0.088, 0.088),
            paper=165,
        ),
        Palette(
            "kiln",
            "Kiln",
            "Fired clay and glaze: warm umber greys, a celadon green, plum and ochre.",
            hue=62,
            tint=0.011,
            open=134,
            paid=330,
            estimate=78,
            refused=33,
            strength=(0.078, 0.082),
            paper=80,
        ),
        Palette(
            "ledger",
            "Ledger",
            "Ink on bond paper: blue-black greys, a banknote green, a stamp's violet.",
            hue=262,
            tint=0.021,
            open=152,
            paid=285,
            estimate=88,
            refused=16,
            strength=(0.096, 0.100),
            paper=250,
        ),
    )
}


def demo() -> None:
    assert to_hex((1, 0, 0)) == "#FFFFFF" and to_hex((0, 0, 0)) == "#000000"
    assert to_hex((0.627955, 0.257683, 29.2339)) == "#FF0000"
    for p in PALETTES.values():
        for theme in ("dark", "light"):
            got = p.oklch(theme)
            four = [got[k][0] for k in ("accent-text", "violet", "amber", "red")]
            assert max(four) - min(four) <= 0.041, (p.name, theme)


if __name__ == "__main__":
    demo()
    for p in PALETTES.values():
        print(p.name, p.hex("dark"), p.hex("light"), p.terminal(), sep="\n  ")
