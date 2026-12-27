#!/usr/bin/env python3
"""Builds the Dothex fonts (fonts/*.ttf, *.woff2) and index.html.

Each hex digit 0-9a-f becomes one column of four dots: its binary value,
most significant bit on top. Every other glyph is Inter's.

    uv pip install fonttools brotli skia-pathops && python build.py
"""
import base64, hashlib, io, itertools, math, os, sys
import pathops
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.otlLib.builder import buildStatTable
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.otBase import BaseTable
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.ttLib.tables.TupleVariation import TupleVariation

HERE = os.path.dirname(os.path.abspath(__file__))
INTER = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/fonts/Inter-UI-Regular.ttf")

STEM = 236               # width of Inter Regular's "l": the "line width"
SCALE = 1.5 * 1.3              # dot grid relative to the line width
PITCH = round(SCALE * STEM)   # dot spacing, both axes; also the advance width
MID = PITCH * 9 // 4     # dots are centred here: about half the cap height, but a neat
                         # fraction of the pitch, so edges can land on whole pixels
ROWS = [MID + int(PITCH * k) for k in (1.5, .5, -.5, -1.5)]   # bits 8 4 2 1
X = PITCH // 2
T = math.tan(math.pi / 8)

CUTS = [  # name, shape, dot size relative to PITCH
    ("Dothex Round 75", "circle", 0.75),
    ("Dothex Round", "circle", 1.0),
    ("Dothex Square", "square", 1.0),
    ("Dothex Square 120", "square", 1.2),
    ("Dothex Square 150", "square", 1.5),
]

# The variable font "Dothex": weight, instance name, and dot shape and size.
# Dots grow until they touch at 400, harden into squares at that size by 700,
# then the squares grow until they overlap. All five cuts sit on this line.
WEIGHTS = [
    (100, "Thin", "circle", 0.75),
    (400, "Regular", "circle", 1.0),
    (700, "Bold", "square", 1.0),
    (900, "Black", "square", 1.2),
    (1000, "Extra Black", "square", 1.5),   # 1000 is the most OpenType and CSS allow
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


# Dothex Joined: rounded squares with a gap between them. Dots that touch, by a side
# or by a corner, are melted together. A digit's glyph holds its own column; when a
# digit follows another, `calt` swaps in a version that also reaches back over the
# gap and joins the two. Nothing is merged into a ligature glyph, so every digit
# keeps its own caret position, and the joins run on through a hash of any length.
#
# Dothex Joined Variable has the three parameters as axes: (tag, name, min, default, max).
# The static font is the default.
AXES = [("wght", "Weight", 100, 400, 1000),
        ("ROND", "Roundness", 0, 80, 100),    # outer corners, up to a full circle
        ("MELT", "Melt", 0, 60, 100)]         # inside corners and necks
# Weight: its name, and the gap between dots relative to PITCH. Below zero they overlap;
# 700 and 1000 have the same stroke as Dothex Square and Square 150.
JOINED_WEIGHTS = {100: ("Thin", .35), 400: ("Regular", .11), 700: ("Bold", 0), 1000: ("Extra Black", -.5)}
DEFAULT = tuple(a[3] for a in AXES)
LAP = 12                 # how far a join reaches under the dots it joins


def pieces(wght, rond, melt):
    """Everything the glyphs are made of: {name: contours}, a contour being a list of
    (x, y, on-curve). Dots and bars are around a dot's centre, the rest around the point
    in the gap where four dots meet. Any setting gives the same points in the same order."""
    def narrowest(gap):     # radius of the inside corners that leaves corner-to-corner
        return max(0, .03 + math.sqrt(2) * gap) / (2 * math.sqrt(2) - 2)    # necks 3% wide
    stops = sorted(JOINED_WEIGHTS)
    a = max(w for w in stops[:-1] if w <= wght)
    b = stops[stops.index(a) + 1]
    # Straight lines between the weights, since that is what a variable font can do.
    mix = lambda f: PITCH * (f(JOINED_WEIGHTS[a][1]) * (b - wght) + f(JOINED_WEIGHTS[b][1]) * (wght - a)) / (b - a)
    g, lo = mix(lambda gap: gap / 2), mix(narrowest)
    h = PITCH / 2 - g                               # half a dot
    r = h * rond / 100                              # radius of the dots' corners
    # Radius of the inside corners: up to where the two at the end of a one-dot slot
    # make a semicircle.
    f = lo + (PITCH / 2 + g - lo) * melt / 100
    c, end = f - g, g + r + LAP
    reach = (PITCH / 2 + end) / 2   # at least end, but never negative, even when dots overlap
    on = lambda *pts: [(x, y, True) for x, y in pts]
    rect = lambda x0, y0, x1, y1: on((x0, y0), (x0, y1), (x1, y1), (x1, y0))
    curve = lambda pts: [(x, y, k % 2 == 0) for k, (x, y) in enumerate(pts)]
    d = math.sqrt(.5)

    def arc(sx, sy):        # the inside corner of the empty quadrant (sx, sy)
        return curve([(sx * x, sy * y) for x, y in
                      [(-g, c), (-g, c - f * T), (c - f * d, c - f * d), (c - f * T, -g), (c, -g)]])

    dot, a = [], r * (1 - T)
    corner = [(h - r, h), (h - a, h), (h - r + r * d,) * 2, (h, h - a), (h, h - r)]
    for _ in range(4):
        dot += curve(corner)
        corner = [(y, -x) for x, y in corner]       # a quarter turn clockwise
    out = {"dot": [dot],
           "down": [rect(-h, -PITCH, h, 0)],        # to the dot below
           "back": [rect(-reach, -h, reach, h)],    # to the dot before, from the middle of the gap
           "four": [rect(-PITCH / 4, -PITCH / 4, PITCH / 4, PITCH / 4)]}
    l = g + LAP
    for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):     # three dots; (sx, sy) is empty
        out[f"three{sx}{sy}"] = [arc(sx, sy) + on((sx * c, -sy * l), (-sx * l, -sy * l), (-sx * l, sy * c))]
    for sx in (1, -1):      # two dots, corner to corner; (sx, 1) and (-sx, -1) are empty
        square = [(g, g), (g, end), (end, end), (end, g)]   # fills in a dot's round corner
        out[f"two{sx}"] = [
            arc(sx, 1) + on((sx * c, -l), (sx * l, -c)) + arc(-sx, -1) + on((-sx * c, l), (-sx * l, c)),
            on(*[(sx * x, -y) for x, y in square]), on(*[(-sx * x, y) for x, y in square])]
    # Mirroring reverses direction. Make every contour clockwise, or overlaps would cancel out.
    # Decided by name, not by area, so that it's the same for every setting.
    for name, cs in out.items():
        if name in ("three1-1", "three-11", "two-1"):
            cs[0].reverse()
        if name == "two1":
            cs[1:] = [q[::-1] for q in cs[1:]]
    return out


def layout(value, before=0):
    """The pieces of a digit's glyph: (name, x, y)."""
    bit = lambda v, i: 0 <= i < 4 and bool(v & (8 >> i))
    at = []
    for i, y in enumerate(ROWS):
        if bit(value, i):
            at.append(("dot", X, y))
            if bit(value, i + 1):
                at.append(("down", X, y))
            if bit(before, i):
                at.append(("back", 0, y))
    for i in range(3):          # each point where four dots meet
        cy = ROWS[i] - PITCH // 2
        dots = {(sx, sy): bit(v, i + (sy < 0)) for sx, v in ((-1, before), (1, value)) for sy in (1, -1)}
        n = sum(dots.values())
        if n == 4:
            at.append(("four", 0, cy))
        elif n == 3:
            (sx, sy), = [k for k, on in dots.items() if not on]
            at.append((f"three{sx}{sy}", 0, cy))
        elif n == 2 and dots[-1, 1] == dots[1, -1]:
            at.append((f"two{1 if dots[-1, 1] else -1}", 0, cy))
    return at


def trace(pen, contour, dx=0, dy=0):
    k = next(i for i, p in enumerate(contour) if p[2])
    pts = [(x + dx, y + dy, on) for x, y, on in contour[k:] + contour[:k + 1]]
    pen.moveTo(pts[0][:2])
    off = []
    for x, y, on in pts[1:]:
        if not on:
            off.append((x, y))
        elif off:
            pen.qCurveTo(*off, (x, y))
            off = []
        else:
            pen.lineTo((x, y))
    pen.closePath()


def draw_joined(value, before=0):
    """One clean outline."""
    shapes, parts = pieces(*DEFAULT), []
    for name, x, y in layout(value, before):
        for contour in shapes[name]:
            path = pathops.Path()
            trace(path.getPen(), contour, x, y)
            parts.append(path)
    out = pathops.Path()
    pathops.union(parts, out.getPen())
    out.simplify(fix_winding=True, clockwise=True)
    pen = TTGlyphPen(None)
    out.draw(pen)
    return pen.glyph()


def simple_glyph(contours):
    g = Glyph()
    g.numberOfContours = len(contours)
    g.coordinates = GlyphCoordinates([(round(x), round(y)) for c in contours for x, y, _ in c])
    g.flags = bytearray(on for c in contours for *_, on in c)
    g.flags[0] |= 0x40      # OVERLAP_SIMPLE
    g.endPtsOfContours = [sum(map(len, contours[:i + 1])) - 1 for i in range(len(contours))]
    g.program = Program()
    g.program.fromBytecode(b"")
    return g


def add_calt(f, fea):
    """Append feature code to Inter's own calt, which every language system uses."""
    inter = f["GSUB"]
    addOpenTypeFeaturesFromString(f, fea, tables=["GSUB"])
    new, f["GSUB"] = f["GSUB"].table, inter
    lookups, features = inter.table.LookupList, inter.table.FeatureList.FeatureRecord
    shift = len(lookups.Lookup)
    def renumber(t):
        if isinstance(t, (list, tuple)):
            for x in t:
                renumber(x)
        elif isinstance(t, BaseTable):
            t.ensureDecompiled()
            if hasattr(t, "LookupListIndex") and hasattr(t, "SequenceIndex"):
                t.LookupListIndex += shift
            for x in list(vars(t).values()):
                renumber(x)
    renumber(new.LookupList.Lookup)
    lookups.Lookup += new.LookupList.Lookup
    lookups.LookupCount = len(lookups.Lookup)
    (theirs,), (ours,) = [[r.Feature for r in fs if r.FeatureTag == "calt"]
                          for fs in (features, new.FeatureList.FeatureRecord)]
    theirs.LookupListIndex += [i + shift for i in ours.LookupListIndex]
    theirs.LookupCount = len(theirs.LookupListIndex)


def build_joined(name="Dothex Joined", draw=draw_joined):
    f = build(name, "circle", 1.0)
    glyf = f["glyf"]
    def put(g, glyph):
        glyf[g] = glyph
        glyph.recalcBounds(glyf)
        f["hmtx"][g] = (PITCH, getattr(glyph, "xMin", 0))
    digits = "0123456789abcdef"
    for v, d in enumerate(digits):
        put(f"hex.{d}", draw(v))
        for u in range(1, 16) if v else ():
            put(f"hex.{d}.after.{digits[u]}", draw(v, u))
    fea = ""
    for a in digits[1:]:
        subs = "".join(f"sub hex.{d} by hex.{d}.after.{a};\n" for d in digits[1:])
        fea += f"lookup after_{a} {{\n{subs}}} after_{a};\n"
    fea += "feature calt {\nlookup join {\n"
    for a in digits[1:]:        # the digit before may already have been swapped
        seen = " ".join([f"hex.{a}"] + [f"hex.{a}.after.{u}" for u in digits[1:]])
        fea += f"sub [{seen}] [{' '.join('hex.' + d for d in digits[1:])}]' lookup after_{a};\n"
    add_calt(f, fea + "} join;\n} calt;\n")
    return f


def build_joined_variable():
    """Digits are composites of the pieces, so only the pieces need to vary."""
    def draw(value, before=0):
        pen = TTGlyphPen(base_glyphs)
        for piece, x, y in layout(value, before):
            pen.addComponent("hex.piece." + piece, (1, 0, 0, 1, x, y))
        glyph = pen.glyph()
        if value:
            glyph.components[0].flags |= 0x0400     # OVERLAP_COMPOUND
        return glyph
    # The digits' bounds need the pieces, so put those in the font first.
    base = pieces(*DEFAULT)
    base_glyphs = {"hex.piece." + k for k in base}
    f = build_joined("Dothex Joined Variable", draw_joined)
    glyf = f["glyf"]
    for piece, contours in base.items():
        g = "hex.piece." + piece
        glyf[g] = simple_glyph(contours)
        glyf[g].recalcBounds(glyf)
        f["hmtx"][g] = (PITCH, glyf[g].xMin)
    digits = "0123456789abcdef"
    for v, u in itertools.product(range(16), repeat=2):
        g = f"hex.{digits[v]}" + (f".after.{digits[u]}" if u else "")
        if v:
            glyf[g] = draw(v, u)
            glyf[g].recalcBounds(glyf)
            f["hmtx"][g] = (PITCH, glyf[g].xMin)

    fb = FontBuilder(font=f)
    fb.setupFvar([(tag, lo, mid, hi, name) for tag, name, lo, mid, hi in AXES],
                 [dict(location=dict(wght=w, ROND=DEFAULT[1], MELT=DEFAULT[2]), stylename=n)
                  for w, (n, _) in JOINED_WEIGHTS.items()])
    # Each point is linear in each axis on either side of the default, though the axes
    # multiply each other, and weight also bends at 700. So those stops, alone and
    # combined, are enough to be exact. Each stop: its value, and the range it acts over.
    flat = lambda setting: {k: [p[:2] for c in cs for p in c] for k, cs in pieces(*setting).items()}
    stops = [[(mid, None), (lo, (-1, -1, 0)), (hi, (0, 1, 1))] for *_, lo, mid, hi in AXES]
    stops[0][2:] = [(700, (0, .5, 1)), (1000, (.5, 1, 1))]
    delta = {(0, 0, 0): flat(DEFAULT)}
    var = {"hex.piece." + k: [] for k in base}
    for combo in sorted(itertools.product(*[range(len(s)) for s in stops]), key=lambda t: sum(map(bool, t))):
        if not any(combo):
            continue
        at = flat([s[k][0] for s, k in zip(stops, combo)])
        for part in itertools.product(*[{0, k} for k in combo]):
            if part != combo:       # take off what the simpler combinations already add
                at = {k: [(x - dx, y - dy) for (x, y), (dx, dy) in zip(pts, delta[part][k])]
                      for k, pts in at.items()}
        delta[combo] = at
        region = {a[0]: s[k][1] for a, s, k in zip(AXES, stops, combo) if k}
        for k, pts in at.items():
            pts = [(round(x), round(y)) for x, y in pts]
            if any(map(any, pts)):
                var["hex.piece." + k].append(TupleVariation(region, pts + [(0, 0)] * 4))
    fb.setupGvar(var)
    buildStatTable(f, [dict(tag=tag, name=name, values=[
        dict(value=x, name=JOINED_WEIGHTS[x][0] if tag == "wght" else f"{name} {x}", flags=2 if x == mid else 0)
        for x in (JOINED_WEIGHTS if tag == "wght" else (lo, mid, hi))]) for tag, name, lo, mid, hi in AXES])
    return f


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
    fb.setupFvar([("wght", 100, 400, 1000, "Weight")],
                 [dict(location=dict(wght=w), stylename=n) for w, n, *_ in WEIGHTS])
    # Normalised: 100 -> -1, 400 -> 0, 700 -> 1/2, 900 -> 5/6, 1000 -> 1. Inter's glyphs don't vary.
    regions = {100: (-1, -1, 0), 700: (0, 1/2, 5/6), 900: (1/2, 5/6, 1), 1000: (5/6, 1, 1)}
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


def woff2_uri(f, text=None, features=("kern",)):
    buf = io.BytesIO()
    f.save(buf)
    buf.seek(0)
    f = TTFont(buf)
    if text:
        s = Subsetter(Options(layout_features=list(features), name_IDs=["*"]))
        s.populate(text=text)
        s.subset(f)
    f.flavor = "woff2"
    out = io.BytesIO()
    f.save(out)
    return "data:font/woff2;base64," + base64.b64encode(out.getvalue()).decode()


def main():
    faces = []
    fonts = [("Dothex", build_variable())] + [(c[0], build(*c)) for c in CUTS]
    fonts += [("Dothex Joined", build_joined()), ("Dothex Joined Variable", build_joined_variable())]
    for name, f in fonts:
        base = os.path.join(HERE, "fonts", name.replace(" ", ""))
        f.save(base + ".ttf")
        w = TTFont(base + ".ttf")
        w.flavor = "woff2"
        w.save(base + ".woff2")
        weights = ";font-weight:100 1000" if name in ("Dothex", "Dothex Joined Variable") else ""
        faces.append((name + weights, woff2_uri(TTFont(base + ".ttf"), "0123456789abcdef ",
                                               ("kern", "calt") if "Joined" in name else ("kern",))))
    latin = "".join(map(chr, range(32, 127))) + "×√²·–—’‘“”…→−≈"
    for wt, file in ((400, "Regular"), (700, "Bold")):
        src = os.path.join(os.path.dirname(INTER), f"Inter-UI-{file}.ttf")
        faces.append((f"Inter UI;font-weight:{wt}", woff2_uri(TTFont(src), latin)))
    css = "\n".join(f"@font-face{{font-family:{n.split(';')[0]!r};src:url({u}) format('woff2')"
                    + (";" + n.split(";")[1] if ";" in n else "") + "}" for n, u in faces)
    hashes = ["dothex"]         # each is the hash of the one before, as in the page's script
    for _ in range(5):
        hashes.append(hashlib.sha256(hashes[-1].encode()).hexdigest())
    del hashes[0]
    page = open(os.path.join(HERE, "page.html")).read()
    page = page.replace("/*FONTS*/", css).replace("{{HASH}}", hashes[0]).replace("{{ROWS}}", " ".join(hashes))
    open(os.path.join(HERE, "index.html"), "w").write(page)
    print("pitch", PITCH)


main()
