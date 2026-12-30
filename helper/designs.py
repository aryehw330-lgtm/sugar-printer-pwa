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
MAX_WIDTH, MAX_HEIGHT = 120.0, 120.0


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
def smooth(points, n=10):
    """A flowing curve through the given points (Catmull-Rom)."""
    p = [points[0], *points, points[-1]]
    out = [points[0]]
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        for i in range(1, n + 1):
            t = i / n
            out.append(tuple(0.5 * (2 * b[k] + (c[k] - a[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t
                                    + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * t ** 3) for k in (0, 1)))
    return out


def _flip(points):
    """The same curve on the other side of the stick."""
    return [(-x, y) for x, y in points]


def _butterfly():
    right = smooth([(0, 4), (8, 17), (20, 25), (30, 19), (26, 8), (14, 3), (0, 0),
                    (15, -3), (23, -13), (18, -23), (8, -20), (2, -10), (0, -5)])
    feeler = smooth([(0, 14), (4, 21), (10, 25), (13, 22), (9, 19), (4, 19), (0, 14)])
    return [right + _flip(right)[::-1][1:] + smooth([(0, -5), (0, 4), (0, 14)])[1:]
            + feeler[1:] + _flip(feeler)[1:]]


def _fish():
    eye = smooth([(-28, 0), (-21, 7), (-15, 3), (-20, -1), (-28, 0)])
    body = smooth([(-28, 0), (-19, -11), (0, -16), (15, -8), (22, -3), (32, -15), (29, 0), (32, 15),
                   (22, 3), (15, 8), (0, 16), (-19, 11), (-28, 0)])
    return [eye + body[1:]]


def _flower():
    def petals(a):
        r = 19 + 11 * abs(math.sin(3 * a)) ** 0.6
        return r * math.sin(a), r * math.cos(a)
    outline = curve(180, petals, 0, 2 * math.pi)
    middle = circle(0, 0, 9, count=36)
    start = outline[0]
    turn = min(range(len(middle)), key=lambda i: math.dist(middle[i], (0, 9)))
    ring = middle[turn:-1] + middle[:turn + 1]
    return [outline + [(0, 9)] + ring[1:]]


def _crown():
    return [[(0, -16), (-24, -16), (-30, 14), (-14, 0), (0, 20), (14, 0), (30, 14), (24, -16), (0, -16)]]


def _star_ring():
    ring = curve(96, lambda a: (30 * math.sin(a), 30 * math.cos(a)), 0, 2 * math.pi)
    points = [((30 if i % 2 == 0 else 13) * math.sin(math.pi * i / 5),
               (30 if i % 2 == 0 else 13) * math.cos(math.pi * i / 5)) for i in range(11)]
    return [ring + points[1:]]


def _double_heart():
    outer = heart(2.0)
    inner = heart(1.1)
    return [outer + inner]


def _cat():
    right = smooth([(0, 18), (9, 18), (20, 29)]) + smooth([(20, 29), (25, 14), (28, -2), (22, -17), (0, -25)])[1:]
    head = right + _flip(right)[::-1][1:]
    eye = smooth([(0, 7), (6, 12), (14, 10), (13, 4), (6, 3), (0, 7)])
    mouth = smooth([(0, -8), (4, -14), (10, -14), (13, -9)])
    return [head + smooth([(0, 18), (0, 7)])[1:] + eye[1:] + _flip(eye)[1:] + [(0, -8)] + mouth[1:]
            + mouth[::-1][1:] + _flip(mouth)[1:] + _flip(mouth)[::-1][1:] + [(0, -25)]]


def _spiral():
    return [curve(300, lambda t: ((3 + 27 * t) * math.sin(6 * math.pi * t), (3 + 27 * t) * math.cos(6 * math.pi * t)))]


def _snowflake():
    """Six rounded arms round a small ring, in one go."""
    def at(angle, r):
        return r * math.sin(math.radians(angle)), r * math.cos(math.radians(angle))
    out = [at(0, 9)]
    for k in range(6):
        a = 60 * k
        arm = smooth([at(a, 9), at(a - 13, 20), at(a - 9, 29), at(a, 31), at(a + 9, 29), at(a + 13, 20), at(a, 9)])
        out += arm[1:] + [at(a + s, 9) for s in range(6, 61, 6)]
    return [out]


def _face():
    """A smiling face drawn like the heart: one flowing line, with the middle running down the stick."""
    head = [(30 * math.sin(math.radians(a)), -34 * math.cos(math.radians(a))) for a in range(0, 361, 4)]
    mouth = smooth([(0, -23), (-10, -20), (-16, -11), (-8, -11), (0, -12), (8, -11), (16, -11), (10, -20), (0, -23)])
    nose = smooth([(0, -12), (0, -6), (3.5, -2), (0, 1), (0, 8), (0, 14)])
    left = smooth([(0, 14), (-7, 20), (-15, 19), (-18, 12), (-14, 6), (-7, 6), (0, 14)])
    right = [(-x, y) for x, y in left]
    top = smooth([(0, 14), (0, 24), (0, 34)])
    return [head + [(0, -28)] + mouth + nose[1:] + left[1:] + right[1:] + top[1:]]


def _arc(cx, cy, rx, ry, start, end, count=40):
    """Part of an oval, angles in degrees: 0 is to the right, 90 is up."""
    return curve(count, lambda a: (cx + rx * math.cos(a), cy + ry * math.sin(a)), math.radians(start), math.radians(end))


def _star():
    points = [((32 if i % 2 == 0 else 15) * math.sin(math.pi * i / 5),
               (32 if i % 2 == 0 else 15) * math.cos(math.pi * i / 5)) for i in range(11)]
    return [points]


def _star_of_david():
    up = [(0, 32), (-27.7, -16), (27.7, -16), (0, 32)]
    down = [(0, -32), (-27.7, 16), (27.7, 16), (0, -32)]
    return [up + down]  # joined down the stick


def _menorah():
    out = [(0, -30), (-16, -30), (16, -30), (0, -30)]
    top = 20
    for r in (28, 19, 10):
        low = top - r
        right = _arc(0, top, r, r, 270, 360, 20)
        flame = lambda x: smooth([(x, top), (x - 3, top + 5), (x, top + 11), (x + 3, top + 5), (x, top)])
        side = right + flame(r)[1:]
        left = _flip(side)
        out += [(0, low)] + side[1:] + side[::-1][1:] + left[1:] + left[::-1][1:]
    return [out + [(0, top), (0, top + 6)] + smooth([(0, 26), (-3, 31), (0, 36), (3, 31), (0, 26)])[1:]]


def _dreidel():
    return [[(0, 22), (-4, 22), (-4, 34), (4, 34), (4, 22), (20, 22), (20, -10), (0, -32), (-20, -10),
             (-20, 22), (0, 22), (0, -32)]]


def _apple():
    right = smooth([(0, 16), (9, 22), (22, 19), (28, 6), (24, -13), (14, -27), (6, -28), (0, -25)])
    leaf = smooth([(0, 25), (6, 33), (15, 34), (10, 27), (0, 25)])
    return [right + _flip(right)[::-1][1:] + [(0, 25)] + leaf[1:] + [(0, 32)]]


def _moon():
    outer = _arc(6, 0, 28, 32, 62, 298, 80)
    a, b = outer[-1], outer[0]
    inner = smooth([a, (-2, -17), (-8, 0), (-2, 17), b])
    return [outer + inner[1:]]


def _sun():
    ring = _arc(0, 0, 17, 17, 90, 450, 72)
    out = []
    for k in range(10):
        a = 90 + 36 * k
        at = lambda d, r: (r * math.cos(math.radians(a + d)), r * math.sin(math.radians(a + d)))
        out += _arc(0, 0, 17, 17, a - 36, a, 8)[1:] + smooth([at(0, 17), at(-9, 26), at(0, 33), at(9, 26), at(0, 17)])[1:]
    return [out]


def _balloon():
    oval = _arc(0, 9, 22, 26, 270, 630, 80)
    knot = [(0, -17), (-5, -23), (5, -23), (0, -17)]
    string = smooth([(0, -23), (4, -28), (-3, -34), (2, -40), (0, -44)])
    return [oval + knot[1:] + [(0, -23)] + string[1:]]


def _ice_cream():
    cone = [(0, -38), (-17, -2)]
    lower = smooth([(-17, -2), (-22, 1), (-21, 7), (-16, 9), (-8, 7), (0, 9), (8, 7), (16, 9), (21, 7), (22, 1), (17, -2)])
    scoop = _arc(0, 20, 17, 16, -44, 224, 60)  # the round scoop on top
    return [cone + lower + [(0, -38), (0, 9), scoop[-1]] + scoop[::-1][1:] + [(0, 9)]]


def _rabbit():
    head = _arc(0, -10, 20, 18, 90, 450, 72)
    ear = smooth([(0, 8), (4, 20), (9, 32), (16, 34), (17, 25), (12, 14), (6, 7)])
    ears = ear + ear[::-1][1:] + _flip(ear)[1:] + _flip(ear)[::-1][1:]
    eye = smooth([(0, -6), (5, -1), (10, -4), (7, -9), (0, -6)])
    mouth = smooth([(0, -18), (4, -22), (9, -20)])
    return [head + ears[1:] + [(0, -6)] + eye[1:] + _flip(eye)[1:] + [(0, -18)] + mouth[1:] + mouth[::-1][1:]
            + _flip(mouth)[1:] + _flip(mouth)[::-1][1:] + [(0, -28)]]


def _tree():
    right = [(0, 34), (13, 17), (6, 17), (19, 0), (10, 0), (24, -20), (5, -20), (5, -32), (0, -32)]
    return [right + _flip(right)[::-1][1:] + [(0, -32)]]


def _rocket():
    right = smooth([(0, 36), (10, 24), (13, 8), (12, -14)]) + [(22, -28), (22, -34), (8, -24), (0, -24)]
    window = _arc(0, 9, 7, 7, 90, 450, 36)
    return [right + _flip(right)[::-1][1:] + [(0, 2)] + [(0, 16)] + window[1:] + [(0, 36)]]


def _diamond():
    return [[(0, -30), (-32, 8), (-18, 26), (18, 26), (32, 8), (0, -30), (-13, 8), (-32, 8), (32, 8), (13, 8),
             (0, -30), (0, 8), (-9, 26), (0, 8), (9, 26)]]


def _turn(points, degrees):
    a = math.radians(degrees)
    return [(x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)) for x, y in points]


def _clover():
    leaf = smooth([(0, 0), (9, 9), (15, 22), (8, 29), (0, 23), (-8, 29), (-15, 22), (-9, 9), (0, 0)])
    stem = [(0, 0), (0, -36)]
    return [leaf + _turn(leaf, 90)[1:] + _turn(leaf, -90)[1:] + stem[1:]]


def _cherries():
    left = _arc(-15, -16, 15, 15, 0, 360)
    right = _arc(15, -16, 15, 15, 180, 540)
    up = _arc(15, -16, 15, 15, 180, 90, 16)
    leaf = smooth([(0, 26), (7, 34), (17, 34), (10, 27), (0, 26)])
    return [left + right[1:] + up[1:] + smooth([(15, -1), (10, 13), (0, 26)])[1:] + leaf[1:]
            + smooth([(0, 26), (-10, 13), (-15, -1)])[1:] + smooth([(-15, -1), (-10, 13), (0, 26)])[1:] + [(0, -16)]]


def _mushroom():
    cap = smooth([(0, -2), (-30, -2), (-27, 16), (-15, 28), (0, 32), (15, 28), (27, 16), (30, -2), (0, -2)])
    stem = smooth([(0, -2), (-10, -2), (-13, -22), (-10, -32), (0, -33), (10, -32), (13, -22), (10, -2), (0, -2)])
    spot = _arc(-13, 13, 6, 6, 0, 360, 24)
    across = [(-7, 13), (7, 13)]
    other = _arc(13, 13, 6, 6, 180, 540, 24)
    return [cap + stem[1:] + [(0, 13)] + across[:1] + spot[1:] + across[1:] + other[1:] + [(0, 13), (0, 32)]]


def _cupcake():
    cup = [(0, -32), (-17, -32), (-23, -6), (0, -6)]
    icing = smooth([(0, -6), (-26, -5), (-27, 6), (-16, 9), (-19, 18), (-9, 24), (0, 23),
                    (9, 24), (19, 18), (16, 9), (27, 6), (26, -5), (0, -6)])
    cherry = _arc(0, 29, 6, 6, 270, 630, 24)
    other = [(0, -6), (23, -6), (17, -32), (0, -32)]
    return [cup + icing[1:] + other[1:] + [(0, 23)] + cherry[1:]]


def _umbrella():
    top = smooth([(0, 34), (18, 29), (30, 16), (34, 0)])
    scallops = smooth([(34, 0), (26, 7), (17, 0)]) + smooth([(17, 0), (8, 7), (0, 0)])[1:]
    half = top + scallops[1:]
    handle = [(0, 0), (0, -28)]
    hook = smooth([(0, -28), (3, -35), (10, -34), (12, -27)])
    return [half + [(0, 34)] + _flip(half)[1:] + [(0, 34), (0, 0)] + handle[1:] + hook[1:]]


def _tulip():
    cup = smooth([(0, 2), (-16, 8), (-19, 22), (-17, 34)]) + [(-8, 24), (0, 36), (8, 24), (17, 34)]
    cup += smooth([(17, 34), (19, 22), (16, 8), (0, 2)])[1:]
    leaf = smooth([(0, -24), (12, -20), (22, -5), (10, -8), (0, -24)])
    return [cup + [(0, -24)] + leaf[1:] + _flip(leaf)[1:] + [(0, -38)]]


def _strawberry():
    right = smooth([(0, 18), (16, 22), (27, 12), (24, -6), (12, -24), (0, -33)])
    crown = [(0, 18), (-6, 26), (-18, 27), (-9, 31), (-7, 39), (0, 31), (7, 39), (9, 31), (18, 27), (6, 26), (0, 18)]
    return [right + _flip(right)[::-1][1:] + crown[1:] + [(0, -33)]]


def _ghost():
    right = smooth([(0, 33), (16, 28), (23, 12), (25, -28)]) + smooth([(25, -28), (17, -20), (9, -28), (0, -20)])[1:]
    eye = smooth([(0, 9), (5, 16), (12, 14), (12, 6), (5, 4), (0, 9)])
    mouth = _arc(0, -5, 6, 6, 90, 450, 24)
    return [right + _flip(right)[::-1][1:] + [(0, 9)] + eye[1:] + _flip(eye)[1:] + [(0, 1)] + mouth[1:] + [(0, -20)]]


def _ice_pop():
    right = smooth([(0, 36), (14, 32), (19, 20), (19, -18)]) + [(16, -24), (0, -24)]
    stripe = smooth([(-19, 2), (-9, 8), (0, 2), (9, -4), (19, 2)])
    return [right + _flip(right)[::-1][1:] + [(0, 2)] + smooth([(0, 2), (-9, 8), (-19, 2)])[1:]
            + stripe[1:] + smooth([(19, 2), (9, -4), (0, 2)])[1:] + [(0, -38)]]


def _candle():
    body = [(0, -36), (-13, -36), (-13, 8), (13, 8), (13, -36), (0, -36)]
    flame = smooth([(0, 15), (-9, 23), (-5, 32), (0, 40), (5, 32), (9, 23), (0, 15)])
    stripes = [(0, -36), (13, -22), (-13, -8), (13, 6), (0, 8)]
    return [body + stripes[1:] + [(0, 15)] + flame[1:]]


BUILT_IN = {"Clover": _clover, "Cherries": _cherries, "Mushroom": _mushroom, "Cupcake": _cupcake,
            "Umbrella": _umbrella, "Tulip": _tulip, "Strawberry": _strawberry, "Ghost": _ghost, "Ice pop": _ice_pop,
            "Candle": _candle,
            "Star of David": _star_of_david, "Menorah": _menorah, "Dreidel": _dreidel, "Star": _star,
            "Balloon": _balloon, "Ice cream": _ice_cream, "Rabbit": _rabbit, "Apple": _apple, "Tree": _tree,
            "Rocket": _rocket, "Moon": _moon, "Sun": _sun, "Diamond": _diamond,
            "Face": _face, "Test line": lambda: [[(-30, 0), (30, 0)]], "Full line": lambda: [[(-75, 0), (75, 0)]], "Heart":lambda: [heart(2.0)], "Double heart": _double_heart, "Star ring": _star_ring,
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
    if size not in (40, 50, 60, 80, 100, 120):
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
