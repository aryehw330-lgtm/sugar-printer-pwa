"""Turn lines into the printer's print file: a binary STL of 2 mm wide, 2 mm tall sugar lines.

Coordinates are millimetres, x to the right, y UP, centred on 0,0 (the skewer runs along x = 0).
"""
import math
import struct

from shapely import constrained_delaunay_triangles
from shapely.geometry import LineString
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

LINE_WIDTH = HEIGHT = 2.0
MAX_WIDTH, MAX_HEIGHT = 100, 130


def curve(count, point, start=0.0, end=1.0):
    return [point(start + (end - start) * i / count) for i in range(count + 1)]


def circle(cx, cy, r, ry=None, count=48):
    return curve(count, lambda t: (cx + r * math.cos(2 * math.pi * t), cy + (ry or r) * math.sin(2 * math.pi * t)))


def heart(scale):
    def point(t):
        a = 2 * math.pi * t
        return (16 * math.sin(a) ** 3 * scale,
                (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) * scale)
    return curve(90, point)


def star(r, cx=0.0, cy=0.0):
    return [(cx + r * math.sin(k * 0.8 * math.pi), cy + r * math.cos(k * 0.8 * math.pi)) for k in range(6)]


# Built-in designs. Each is a list of strokes that all touch, so the sugar lifts as one piece.
def _butterfly():
    wing = [(0, 8), (14, 30), (32, 34), (38, 22), (30, 8), (0, 2), (26, -4), (32, -18), (22, -30), (8, -24), (0, -8)]
    return [wing, [(-x, y) for x, y in wing], [(0, -22), (0, 14)], [(0, 14), (-8, 28), (-13, 27)],
            [(0, 14), (8, 28), (13, 27)]]


def _fish():
    body = curve(60, lambda t: (-4 + 28 * math.cos(2 * math.pi * t), 16 * math.sin(2 * math.pi * t)))
    tail = [(22, 2), (40, 16), (36, 0), (40, -16), (22, -2)]
    gill = curve(20, lambda t: (-14 + 7 * math.cos(t), 14 * math.sin(t)), -1.45, 1.45)
    return [body, tail, gill, circle(-22, 5, 3), [(-22, 8), (-22, 13)]]


def _flower():
    petals = curve(180, lambda t: ((24 + 8 * abs(math.sin(6 * math.pi * t))) * math.cos(2 * math.pi * t),
                                   (24 + 8 * abs(math.sin(6 * math.pi * t))) * math.sin(2 * math.pi * t)))
    spokes = [[(11 * math.cos(a), 11 * math.sin(a)), (24 * math.cos(a), 24 * math.sin(a))]
              for a in (k * math.pi / 3 for k in range(6))]
    return [petals, circle(0, 0, 11)] + spokes


def _crown():
    return [[(-32, -18), (-36, 18), (-18, 0), (0, 26), (18, 0), (36, 18), (32, -18), (-32, -18)],
            [(-33, -8), (33, -8)], circle(-36, 22, 4), circle(0, 30, 4), circle(36, 22, 4), [(0, -18), (0, 0)]]


def _star_ring():
    return [star(30), circle(0, 0, 30)]


def _double_heart():
    return [heart(2.0), heart(1.05), [(0, -34), (0, -17)], [(0, 10), (0, 5)]]


def _cat():
    head = [(-24, 14), (-28, 34), (-10, 24), (10, 24), (28, 34), (24, 14), (30, -4), (20, -22), (0, -28),
            (-20, -22), (-30, -4), (-24, 14)]
    whiskers = [[(-29, -4), (-8, -9), (-27, -14)], [(29, -4), (8, -9), (27, -14)]]
    return [head, circle(-11, 6, 5), circle(11, 6, 5), [(-11, 11), (-10, 24)], [(11, 11), (10, 24)],
            [(-8, -9), (0, -5), (8, -9)], [(0, -5), (-11, 1)], [(0, -5), (11, 1)], [(0, -28), (0, -5)]] + whiskers


def _spiral():
    return [curve(200, lambda t: ((3 + 29 * t) * math.cos(7 * math.pi * t), (3 + 29 * t) * math.sin(7 * math.pi * t))),
            [(0, -36), (0, -3)]]


def _snowflake():
    strokes = []
    for k in range(6):
        a = k * math.pi / 3 + math.pi / 2
        def at(r, turn=0.0, extra=0.0):
            return (r * math.cos(a) + extra * math.cos(a + turn), r * math.sin(a) + extra * math.sin(a + turn))
        strokes += [[(0, 0), at(34)], [at(20), at(20, 0.8, 11)], [at(20), at(20, -0.8, 11)]]
    return strokes


def _face():
    """A smiling face. Every feature touches another, so it lifts off in one piece."""
    def oval(cx, cy, rx, ry, start=0, end=360, n=72):
        return [(cx + rx * math.cos(math.radians(start + (end - start) * i / n)),
                 cy + ry * math.sin(math.radians(start + (end - start) * i / n))) for i in range(n + 1)]
    head = oval(0, 0, 28, 34, 90, 450)
    brows = [(-27.6, 6), (-21, 12), (-11, 15), (0, 11), (11, 15), (21, 12), (27.6, 6)]
    eyes = [oval(x, 10, 5, 5, 90, 450, 24) for x in (-11, 11)]
    nose = [(0, 11), (0, -6), (4, -8), (0, -10), (0, -14)]
    mouth = [(-14, -14), (14, -14)] + oval(0, -14, 14, 10, 0, -180, 24)[1:]
    fringe = [(-24.5, 16.5), (-10, 21), (2, 25), (10, 31.8), (16, 23), (26, 12.6)]
    ears = [oval(27.7, -2, 6, 8, 95, -95, 16), oval(-27.7, -2, 6, 8, 85, 275, 16)]
    return [head, brows, *eyes, nose, mouth, fringe, *ears]


BUILT_IN = {"Face": _face, "Test line": lambda: [[(-30, 0), (30, 0)]], "Full line": lambda: [[(-75, 0), (75, 0)]], "Heart":lambda: [heart(2.0)], "Double heart": _double_heart, "Star ring": _star_ring,
            "Butterfly": _butterfly, "Fish": _fish, "Flower": _flower, "Crown": _crown, "Cat": _cat,
            "Snowflake": _snowflake, "Spiral": _spiral}

# A one-weight stroke alphabet on a 4 wide, 6 tall grid.
FONT = {
    "A": "00,04,26,44,40 02,42", "B": "00,06,36,45,44,33,03 33,42,41,30,00", "C": "45,36,16,05,01,10,30,41",
    "D": "00,06,26,44,42,20,00", "E": "46,06,00,40 03,33", "F": "46,06,00 03,33",
    "G": "45,36,16,05,01,10,30,41,43,23", "H": "00,06 40,46 03,43", "I": "10,30 20,26 16,36",
    "J": "46,41,30,10,01", "K": "00,06 46,02 13,40", "L": "06,00,40", "M": "00,06,23,46,40", "N": "00,06,40,46",
    "O": "10,01,05,16,36,45,41,30,10", "P": "00,06,36,45,44,33,03", "Q": "10,01,05,16,36,45,41,30,10 22,40",
    "R": "00,06,36,45,44,33,03 23,40", "S": "45,36,16,05,04,13,33,42,41,30,10,01", "T": "06,46 26,20",
    "U": "06,01,10,30,41,46", "V": "06,20,46", "W": "06,10,23,30,46", "X": "00,46 06,40", "Y": "06,23,46 23,20",
    "Z": "06,46,00,40", "0": "10,01,05,16,36,45,41,30,10", "1": "15,26,20 10,30", "2": "05,16,36,45,44,00,40",
    "3": "05,16,36,45,44,33,13 33,42,41,30,10,01", "4": "30,36,02,42", "5": "46,06,03,33,42,41,30,00",
    "6": "45,36,16,05,01,10,30,41,42,33,03", "7": "06,46,20",
    "8": "13,04,05,16,36,45,44,33,13,02,01,10,30,41,42,33", "9": "01,10,30,41,45,36,16,05,04,13,43",
}


def text(words):
    """Letters standing on a bar (which holds them together and crosses the skewer)."""
    words = words.upper().strip()
    if not words or len(words) > 10 or any(c != " " and c not in FONT for c in words):
        raise ValueError("Use 1 to 10 letters or numbers")
    strokes, x = [], 0.0
    for letter in words:
        for part in FONT.get(letter, "").split():
            strokes.append([(x + int(p[0]) * 2.4, int(p[1]) * 3.0) for p in part.split(",")])
            low = min(strokes[-1], key=lambda p: p[1])
            if low[1] > 0:  # reach down to the bar (for letters that stop above it)
                strokes.append([low, (low[0], -3.0)])
        if letter != " ":
            for part in FONT[letter].split():
                for p in part.split(","):
                    if p[1] == "0":
                        strokes.append([(x + int(p[0]) * 2.4, 0), (x + int(p[0]) * 2.4, -3.0)])
        x += 14.0
    strokes.append([(0, -3.0), (x - 4.4, -3.0)])
    return strokes


def placed(spec, size):
    """spec is {"kind": "design"|"text"|"draw", ...}. Returns its strokes at the printed size, in mm."""
    kind = spec.get("kind")
    if kind == "design":
        if spec.get("name") not in BUILT_IN:
            raise ValueError("Unknown design")
        strokes = BUILT_IN[spec["name"]]()
    elif kind == "text":
        strokes = text(str(spec.get("text", "")))
    elif kind == "draw":
        strokes = [[(min(max(float(x), -50), 50), min(max(float(y), -65), 65)) for x, y in s[:600]]
                   for s in spec.get("strokes", [])[:100]]
        strokes = [s for s in strokes if len(s) > 1]
    else:
        raise ValueError("Unknown kind")
    points = [p for s in strokes for p in s]
    if not points or not all(math.isfinite(v) for p in points for v in p):
        raise ValueError("Nothing to print yet")
    if size not in (40, 50, 60, 80, 100):
        raise ValueError("Pick a size")
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    scale = min(size / max(width, height, 1), MAX_WIDTH / max(width, 1), MAX_HEIGHT / max(height, 1))
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    if kind == "draw" or spec.get("name") == "Full line":  # printed exactly as big as given
        scale, cx, cy = 1, 0, 0
    return [[((x - cx) * scale, (y - cy) * scale) for x, y in s] for s in strokes]


def shape(spec, size):
    """The merged sugar outline of a design, as polygons."""
    lines = [LineString(s).simplify(0.1) for s in placed(spec, size)]
    merged = unary_union([line.buffer(LINE_WIDTH / 2, quad_segs=6) for line in lines]).simplify(0.05)
    return [orient(p) for p in getattr(merged, "geoms", [merged])]


def outline(polygons):
    return [[(round(x, 2), round(y, 2)) for x, y in ring.coords]
            for p in polygons for ring in (p.exterior, *p.interiors)]


def stl(polygons):
    facets = []
    for p in polygons:
        for t in constrained_delaunay_triangles(p).geoms:
            a, b, c = orient(t).exterior.coords[:3]  # counter-clockwise seen from above
            facets.append(((0, 0, 1), [(*a, HEIGHT), (*b, HEIGHT), (*c, HEIGHT)]))
            facets.append(((0, 0, -1), [(*a, 0), (*c, 0), (*b, 0)]))
        for ring in (p.exterior, *p.interiors):  # walls; orient() makes them all face outward
            for a, b in zip(ring.coords, ring.coords[1:]):
                dx, dy = b[0] - a[0], b[1] - a[1]
                length = math.hypot(dx, dy) or 1
                normal = (dy / length, -dx / length, 0)
                facets.append((normal, [(*a, 0), (*b, 0), (*b, HEIGHT)]))
                facets.append((normal, [(*a, 0), (*b, HEIGHT), (*a, HEIGHT)]))
    out = bytearray(b"Sugar Printer".ljust(80, b" ") + struct.pack("<I", len(facets)))
    for normal, corners in facets:
        out += struct.pack("<12fH", *normal, *[v for c in corners for v in c], 0)
    return bytes(out)
