"""Write a design as a print file in the same format the Panda app sends to the printer.

Copied from a real print captured on 2026-12-29. The printer downloads the file and runs it itself.
"""
import math
import time

import draw
import geo

FLOW = 0.2046        # sugar units per mm, as in the app's file
TRAVEL = 3000        # mm per minute when not drawing
SPEED = 1200         # a bit under half the app's speed, with twice the sugar per mm: one thick line
THICK = 2 * FLOW     # sugar per mm, in place of the app's two passes side by side
AGAIN = 0.25         # share of that where the line runs back over itself
# The two print styles offered on the admin page
STYLES = ("panda", "sweet")
INCH = 25.4          # "sweet": the first inch of the line gets a second layer, since starts come out thin
PACE = 0.875         # of the speeds below
APP_SPEED = 3000     # "panda": the Panda app's speed, sugar per mm (FLOW) and two passes side by side
SIDE = 1.0           # mm each pass sits from the middle of the line, so the passes are about 2 mm apart
CENTRE_X = 101.0     # plate position of the middle of a design: on the skewer, judged from a photo of a real heart
MIDDLE_Y = 160.0     # plate position of the middle of a design: the plate's Y runs away from the skewer clamp
TOP_Y = 105.0        # nearest a design may come to the clamp; big ones grow down the skewer instead

HEAD = """;Generated with iceman3d_SteamEngine DEV-15.04.2
M100 L2.00 F-110000 T<__TIME__> M<MATERIAL>
;Model size:X{width:.2f} Y{depth:.2f} Z2.00
;Sliced at: {when}
;settings: layer_height: 2.0
;settings: fill_density: 0
;settings: travel_speed: 50
;settings: bottom_layer_speed: 50
;settings: support_angle: 45
;settings: suppor_surface: 5
;settings: support_fill_rate: 10
;settings: support_xy_distance: 2
;settings: support_z_distance: 0.15
;settings: solid_layer_count: 0
;settings: wall_count: 1
;settings: retraction_enable: 1
;settings: retraction_speed: 50
;settings: retraction_amount: 0.0
;settings: print_speed: 30
;settings: filament_diameter: 3.7
;settings: nozzle_size: 1.1
;settings: support: None
;settings: platform_adhesion: None
M252 A255 B127
G90
G28 X0 Y0 F3000
G1 X104 Y150 F3000
G92 E0
G1 E15 F400
G92 E0
;http://www.dayin.la/
;Layer count: 1
;LAYER:0
M106 S51
"""

TAIL = """M107
M252 A127 B255 C255
G92 E0
G1 E-18 F400
G90
G28 X0 Y0 F3000
M223 D1
G1 Y95 F350
M400
M252 B50 C50
"""


def paths(strokes):
    """Design strokes (mm, centred, +y away from the skewer) -> the lines to print, on the plate."""
    if len(strokes) > 1:
        strokes = [draw.one_line(strokes)]
    low = min(y for s in strokes for _, y in s)
    high = max(y for s in strokes for _, y in s)
    bottom = max(TOP_Y, MIDDLE_Y - (high - low) / 2) + (high - low)
    # Top end towards the skewer clamp, so it is upright when held by the skewer. Left stays left:
    # turning x round as well printed everything as a mirror image.
    lines = [[(CENTRE_X + x, bottom - (y - low)) for x, y in geo.simplify(s, 0.2)] for s in strokes]
    return lines


def side_start(line):
    """Begin a closed line at its point furthest to the side: sugar heaps up when a line starts on the skewer."""
    if math.dist(line[0], line[-1]) > 1.0:
        return line
    ring = line[:-1]
    i = max(range(len(ring)), key=lambda n: abs(ring[n][0] - CENTRE_X))
    return ring[i:] + ring[:i + 1]


def segments(line, step=1.5):
    """The line in short pieces, each with whether it runs back over sugar already laid."""
    pieces, laid, run = [], [], 0.0
    for a, b in zip(line, line[1:]):
        count = max(1, math.ceil(math.dist(a, b) / step))
        for k in range(count):
            p = (a[0] + (b[0] - a[0]) * k / count, a[1] + (b[1] - a[1]) * k / count)
            q = (a[0] + (b[0] - a[0]) * (k + 1) / count, a[1] + (b[1] - a[1]) * (k + 1) / count)
            mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            run += math.dist(p, q)
            # only sugar laid a few mm ago or earlier counts, not the piece just behind
            again = any(run - at > 4 and math.dist(mid, m) < 0.8 for m, at in laid)
            laid.append((mid, run))
            pieces.append((p, q, again))
    return pieces


def lead_in(line, length=INCH):
    """Start one inch along, draw back to the beginning, then come forward over it: two layers there."""
    start, left = [line[0]], length
    for a, b in zip(line, line[1:]):
        step = math.dist(a, b)
        if step >= left:
            start.append((a[0] + (b[0] - a[0]) * left / step, a[1] + (b[1] - a[1]) * left / step))
            break
        start.append(b)
        left -= step
    back = start[::-1]
    rest = line[len(start) - 1:]  # carries on from the inch mark
    return back + start[1:] + rest


def beside(line, side):
    """The same line moved sideways by `side` mm: one point for each point, so it runs smoothly."""
    pts = [line[0]] + [b for a, b in zip(line, line[1:]) if math.dist(a, b) > 0.05]
    normals = []
    for a, b in zip(pts, pts[1:]):
        length = math.dist(a, b)
        normals.append((-(b[1] - a[1]) / length, (b[0] - a[0]) / length))
    out = []
    for i, (x, y) in enumerate(pts):
        before, after = normals[max(i - 1, 0)], normals[min(i, len(normals) - 1)]
        mx, my = before[0] + after[0], before[1] + after[1]
        length = math.hypot(mx, my)
        if length < 0.3:  # the line doubles back on itself here
            out += [(x + before[0] * side, y + before[1] * side), (x + after[0] * side, y + after[1] * side)]
            continue
        out.append((x + mx / length * side, y + my / length * side))  # no spikes: stays as close as the line
    return out


def panda_line(line):
    """Out along one side and back along the other, as the Panda app's own pictures are drawn."""
    return geo.simplify(beside(line, SIDE) + beside(line[::-1], SIDE), 0.15)


def build(strokes, style="sweet"):
    together = len(strokes) > 1  # names and finger drawings: the joined route already covers each line twice
    lines = [side_start(l) for l in paths(strokes)]
    doubled = [0.0] * len(lines)  # mm at the start of each line that get full sugar on both layers
    if style == "panda":
        if not together:  # a joined route is double already
            lines = [panda_line(l) for l in lines]
    else:
        doubled[0] = 2 * INCH
        lines[0] = lead_in(lines[0])
    xs = [x for l in lines for x, _ in l]
    ys = [y for l in lines for _, y in l]
    if min(xs) < 40 or max(xs) > 165 or min(ys) < 95 or max(ys) > 245:
        raise ValueError("Too big for the plate: pick a smaller size")
    out, e = [], 0.0
    speed = APP_SPEED if style == "panda" else TRAVEL if together else SPEED
    # Full speed was noisy (half speed was quiet), so everything runs a little under full.
    speed, travel = round(speed * PACE), round(TRAVEL * PACE)
    for points, both in zip(lines, doubled):
        out.append("G0 F%d X%.3f Y%.3f Z2.000" % (travel, *points[0]))
        run = 0.0
        for i, (p, q, again) in enumerate(segments(points)):
            length = math.dist(p, q)
            run += length
            if style == "panda" or together:
                flow = FLOW
            else:
                flow = THICK * (AGAIN if again and run > both + 1 else 1)
            e += length * flow
            out.append("G1 %sX%.3f Y%.3f E%.5f" % ("F%d " % speed if i == 0 else "", *q, e))
    head = HEAD.format(width=max(xs) - min(xs), depth=max(ys) - min(ys), when=time.strftime("%a %d-%m-%Y %H:%M:%S"))
    return (head + "\n".join(out) + "\n" + TAIL).encode()
