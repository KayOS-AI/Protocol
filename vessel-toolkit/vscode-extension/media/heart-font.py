"""Makes heart.woff: one heart at five sizes, each on the same width, for the status bar's beating heart.

    python3 media/heart-font.py     (needs fontTools: pip install fonttools)

Glyph i is at U+E000+i, from smallest to largest; package.json names them vessel-heart-0 … vessel-heart-4.
"""
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import parse_path

HEART = ("M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09"
         "C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z")  # a 24×24 box
SIZES = [0.6, 0.7, 0.8, 0.9, 1.0]   # of the codicon heart-filled, which the largest matches in size and place
EM = 1000

def glyph(size):
    pen = TTGlyphPen(None)
    k = EM * 0.94 / 20 * size  # the path is 20 wide; codicon's heart is 0.94 of its em wide, with its middle at 0.44 up
    # SVG's y runs down and a font's up; scaled about the heart's middle (12, 12.2).
    to_font = (k, 0, 0, -k, EM / 2 - 12 * k, EM * 0.44 + 12.2 * k)
    parse_path(HEART, TransformPen(Cu2QuPen(pen, max_err=1), to_font))
    return pen.glyph()

names = [".notdef"] + [f"heart{i}" for i in range(len(SIZES))]
fb = FontBuilder(EM, isTTF=True)
fb.setupGlyphOrder(names)
fb.setupCharacterMap({0xE000 + i: f"heart{i}" for i in range(len(SIZES))})
glyphs = {".notdef": TTGlyphPen(None).glyph(), **{f"heart{i}": glyph(s) for i, s in enumerate(SIZES)}}
fb.setupGlyf(glyphs)
for g in glyphs.values():
    g.recalcBounds(fb.font["glyf"])
fb.setupHorizontalMetrics({n: (EM, getattr(glyphs[n], "xMin", 0)) for n in names})  # every heart the same width
fb.setupHorizontalHeader(ascent=EM, descent=0)
fb.setupNameTable({"familyName": "vessel-heart", "styleName": "Regular"})
fb.setupOS2(sTypoAscender=EM, sTypoDescender=0, usWinAscent=EM, usWinDescent=0)
fb.setupPost()
fb.font.flavor = "woff"
fb.save(Path(__file__).with_name("heart.woff"))
