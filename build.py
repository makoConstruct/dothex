#!/usr/bin/env python3
"""Builds the Dothex fonts (fonts/*.ttf, *.woff2) and index.html.

Each hex digit 0-9a-f becomes one column of four dots: its binary value,
most significant bit on top. Every other glyph is Inter's.

    uv pip install fonttools brotli && python build.py
"""
import base64, hashlib, io, math, os, sys
from fontTools.fontBuilder import FontBuilder
from fontTools.otlLib.builder import buildStatTable
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation

HERE = os.path.dirname(os.path.abspath(__file__))
INTER = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/fonts/Inter-UI-Regular.ttf")

STEM = 236               # width of Inter Regular's "l": the "line width"
SCALE = 1.5 * 1.3              # dot grid relative to the line width
PITCH = round(SCALE * STEM)   # dot spacing, both axes; also the advance width
MID = 2048 // 2          # dots are centred on half the cap height
ROWS = [MID + int(PITCH * k) for k in (1.5, .5, -.5, -1.5)]   # bits 8 4 2 1
X = PITCH // 2
T = math.tan(math.pi / 8)

CUTS = [  # name, shape, dot size relative to PITCH
    ("Dothex Round 75", "circle", 0.75),
    ("Dothex Round", "circle", 1.0),
    ("Dothex Square", "square", 1.0),
    ("Dothex Square 120", "square", 1.2),
]

# The variable font "Dothex": weight, instance name, and dot shape and size.
# Dots grow up to 700, then square off at constant size.
WEIGHTS = [
    (100, "Thin", "circle", 0.75),
    (400, "Regular", "circle", 1.0),
    (700, "Bold", "circle", 1.2),
    (900, "Black", "square", 1.2),
]


def ring(shape, r, cy):
    """Eight off-curve points, clockwise. At the corners of a regular octagon they
    give a circle; pushed out in pairs to the corners of a square, a square."""
    a = r if shape == "square" else round(r * T)
    return [(X + x, cy + y) for x, y in
            [(a, r), (r, a), (r, -a), (a, -r), (-a, -r), (-r, -a), (-r, a), (-a, r)]]


def polygon(pen, pts):
    pen.moveTo(pts[0])
    for p in pts[1:]:
        pen.lineTo(p)
    pen.closePath()


def draw(value, shape, size):
    pen = TTGlyphPen(None)
    r = round(size * PITCH / 2)
    on = [y for i, y in enumerate(ROWS) if value & (8 >> i)]
    for y in on:
        if shape == "circle":
            pen.qCurveTo(*ring(shape, r, y), None)
            pen.closePath()
        else:
            polygon(pen, [(X - r, y + r), (X + r, y + r), (X + r, y - r), (X - r, y - r)])
    return pen.glyph()


def build(name, shape, size, overlap=False):
    f = TTFont(INTER)
    # New glyphs rather than edited ones: accented letters keep Inter's bases, and
    # Inter's substitutions and kerning (0x0 -> multiply, fi, ...) can't reach them.
    glyf, new = f["glyf"], {}
    for v in range(16):
        g = f"hex.{v:x}"
        glyf[g] = draw(v, shape, size)
        glyf[g].recalcBounds(glyf)
        if v and (size > 1 or overlap):
            glyf[g].flags[0] |= 0x40   # OVERLAP_SIMPLE: neighbouring dots overlap
        f["hmtx"][g] = (PITCH, getattr(glyf[g], "xMin", 0))
        new[ord(f"{v:x}")] = g
    for t in f["cmap"].tables:
        if t.isUnicode():
            t.cmap.update(new)
    ps = name.replace(" ", "") + "-Regular"
    n = f["name"]
    n.names = [r for r in n.names if r.nameID in (0, 5, 13, 14)]
    for i, s in {1: name, 2: "Regular", 3: f"1.0;{ps}", 4: name, 5: "Version 1.0", 6: ps,
                 10: "Hex digits as binary dot columns. Based on Inter UI by Rasmus Andersson."}.items():
        n.removeNames(nameID=i)
        n.setName(s, i, 3, 1, 0x409)
        n.setName(s, i, 1, 0, 0)
    return f


def build_variable():
    f = build("Dothex", "circle", 1.0, overlap=True)
    fb = FontBuilder(font=f)
    fb.setupFvar([("wght", 100, 400, 900, "Weight")],
                 [dict(location=dict(wght=w), stylename=n) for w, n, *_ in WEIGHTS])
    # Normalised: 100 -> -1, 400 -> 0, 700 -> 0.6, 900 -> 1. Inter's glyphs don't vary.
    regions = {100: (-1, -1, 0), 700: (0, .6, 1), 900: (.6, 1, 1)}
    def points(v, shape, size):
        r = round(size * PITCH / 2)
        return [p for i, y in enumerate(ROWS) if v & (8 >> i) for p in ring(shape, r, y)]
    var = {}
    for v in range(1, 16):
        base = points(v, "circle", 1.0)
        assert base == list(f["glyf"][f"hex.{v:x}"].getCoordinates(f["glyf"])[0])
        var[f"hex.{v:x}"] = [
            TupleVariation({"wght": regions[w]},
                           [(x - bx, y - by) for (x, y), (bx, by) in zip(points(v, shape, size), base)]
                           + [(0, 0)] * 4)
            for w, _, shape, size in WEIGHTS if w != 400]
    fb.setupGvar(var)
    buildStatTable(f, [dict(tag="wght", name="Weight", values=[
        dict(value=w, name=n, flags=2 if w == 400 else 0) for w, n, *_ in WEIGHTS])])
    return f


def woff2_uri(f, text=None):
    buf = io.BytesIO()
    f.save(buf)
    buf.seek(0)
    f = TTFont(buf)
    if text:
        s = Subsetter(Options(layout_features=["kern"], name_IDs=["*"]))
        s.populate(text=text)
        s.subset(f)
    f.flavor = "woff2"
    out = io.BytesIO()
    f.save(out)
    return "data:font/woff2;base64," + base64.b64encode(out.getvalue()).decode()


def main():
    faces = []
    fonts = [("Dothex", build_variable())] + [(c[0], build(*c)) for c in CUTS]
    for name, f in fonts:
        base = os.path.join(HERE, "fonts", name.replace(" ", ""))
        f.save(base + ".ttf")
        w = TTFont(base + ".ttf")
        w.flavor = "woff2"
        w.save(base + ".woff2")
        weights = ";font-weight:100 900" if name == "Dothex" else ""
        faces.append((name + weights, woff2_uri(TTFont(base + ".ttf"), "0123456789abcdef ")))
    latin = "".join(map(chr, range(32, 127))) + "×√²·–—’‘“”…→−≈"
    for wt, file in ((400, "Regular"), (700, "Bold")):
        src = os.path.join(os.path.dirname(INTER), f"Inter-UI-{file}.ttf")
        faces.append((f"Inter UI;font-weight:{wt}", woff2_uri(TTFont(src), latin)))
    css = "\n".join(f"@font-face{{font-family:{n.split(';')[0]!r};src:url({u}) format('woff2')"
                    + (";" + n.split(";")[1] if ";" in n else "") + "}" for n, u in faces)
    page = open(os.path.join(HERE, "page.html")).read()
    page = page.replace("/*FONTS*/", css).replace("{{HASH}}", hashlib.sha256(b"dothex").hexdigest())
    open(os.path.join(HERE, "index.html"), "w").write(page)
    print("pitch", PITCH)


main()
