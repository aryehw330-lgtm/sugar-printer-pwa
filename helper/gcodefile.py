"""Write a design as a print file in the same format the Panda app sends to the printer.

Copied from a real print captured on 2026-12-29. The printer downloads the file and runs it itself.
"""
import math
import time

from shapely.geometry import LineString
from shapely.ops import unary_union

import draw

FLOW = 0.2046        # sugar units per mm, as in the app's file
SPEED = 3000         # mm per minute
APART = 2.0          # mm between the two passes of a line: the app draws every line twice, side by side
CENTRE_X = 103.0     # plate position of the middle of a design
JOIN_Y = 200.0       # the design's skewer end; the plate's Y runs from here towards the skewer handle

# The double line the app draws from a design along the skewer, so the candy holds on to it.
STEM = [(104.2, 196.7), (104.2, 198.1), (103.2, 202.9), (101.1, 213.9), (99.5, 222.9), (98.2, 233.7), (97.5, 244.0),
        (97.3, 252.6), (97.1, 270.0), (96.7, 274.4), (96.3, 269.0), (96.4, 254.0), (97.1, 237.4), (98.7, 222.4),
        (101.5, 206.7), (102.7, 200.2)]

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
    # Turned half round, so the design is upright when held by the skewer.
    lines = [[(CENTRE_X - x, JOIN_Y - (y - low)) for x, y in LineString(s).simplify(0.2).coords] for s in strokes]
    # The skewer line starts where the design reaches furthest towards the handle, near the middle.
    line, i = max(((n, i) for n, l in enumerate(lines) for i in range(len(l))),
                  key=lambda c: lines[c[0]][c[1]][1] - 2.5 * abs(lines[c[0]][c[1]][0] - CENTRE_X))
    main = lines.pop(line)
    if math.dist(main[0], main[-1]) <= 1.0:  # closed: begin and end at the join, a little past it
        main = draw.overlapped(main[i:-1] + main[:i + 1])
        main = [main[0], *STEM, *main]
    else:  # open: out along the line to the join, along the skewer and back, then carry on
        main = main[:i + 1] + STEM + main[i:]
    return [main, *lines]


def walls(lines):
    """Every line twice, side by side: the outlines of a narrow ribbon along them, as the app's files do."""
    ribbon = unary_union([LineString(l) for l in lines]).buffer(APART / 2)
    rings = []
    for polygon in getattr(ribbon, "geoms", [ribbon]):
        rings.append(polygon.exterior)
        rings += [hole for hole in polygon.interiors if LineString(hole).length > 6]  # skip pinholes
    return [list(ring.simplify(0.15).coords) for ring in rings]


def build(strokes):
    lines = walls(paths(strokes))
    xs = [x for l in lines for x, _ in l]
    ys = [y for l in lines for _, y in l]
    if min(xs) < 45 or max(xs) > 165 or min(ys) < 90:
        raise ValueError("Too big for the plate: pick a smaller size")
    out, e = [], 0.0
    for points in lines:
        out.append("G0 F%d X%.3f Y%.3f Z2.000" % (SPEED, *points[0]))
        for a, b in zip(points, points[1:]):
            e += math.dist(a, b) * FLOW
            out.append("G1 X%.3f Y%.3f E%.5f" % (*b, e))
    head = HEAD.format(width=max(xs) - min(xs), depth=max(ys) - min(ys), when=time.strftime("%a %d-%m-%Y %H:%M:%S"))
    return (head + "\n".join(out) + "\n" + TAIL).encode()
