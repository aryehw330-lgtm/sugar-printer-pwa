"""Write a design as a print file in the same format the Panda app sends to the printer.

Copied from a real print captured on 2026-12-29. The printer downloads the file and runs it itself.
"""
import math
import time

from shapely.geometry import LineString

import draw

FLOW = 0.2046        # sugar units per mm, as in the app's file
TRAVEL = 3000        # mm per minute when not drawing
SPEED = 1200         # mm per minute while drawing: a bit under half the app's speed
THICK = 0.5          # sugar per mm: one thick line in place of the app's two passes side by side
START_AGAIN = 25.0   # mm at the start of the drawing that get a second layer: sugar begins thin there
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
    # Turned half round, so the design is upright when held by the skewer.
    lines = [[(CENTRE_X - x, bottom - (y - low)) for x, y in LineString(s).simplify(0.2).coords] for s in strokes]
    return lines


def side_start(line):
    """Begin a closed line at its point furthest to the side: sugar heaps up when a line starts on the skewer."""
    if math.dist(line[0], line[-1]) > 1.0:
        return line
    ring = line[:-1]
    i = max(range(len(ring)), key=lambda n: abs(ring[n][0] - CENTRE_X))
    return ring[i:] + ring[:i + 1]


def first_part(line, length):
    """The beginning of a line, so many mm long."""
    part = [line[0]]
    for a, b in zip(line, line[1:]):
        d = math.dist(a, b)
        if d >= length:
            part.append((a[0] + (b[0] - a[0]) * length / d, a[1] + (b[1] - a[1]) * length / d))
            break
        part.append(b)
        length -= d
    return part


def start_twice(line):
    """A second layer over the starting area only."""
    start, run = first_part(line, START_AGAIN), 0.0
    for k in range(1, len(line)):
        run += math.dist(line[k - 1], line[k])
        if run > START_AGAIN and math.dist(line[k], line[0]) < 1.0:  # the drawing comes back to where it began
            over = start[1:]
            if k < len(line) - 1:  # there is more to draw: return to carry on from here
                over += start[::-1][1:]
            return line[:k + 1] + over + line[k + 1:]
    return start[::-1] + line[1:]  # never comes back: begin a little way in, go to the start and set off again


def build(strokes):
    together = len(strokes) > 1  # names and finger drawings: the joined route already covers each line twice
    lines = [side_start(l) for l in paths(strokes)]
    lines[0] = start_twice(lines[0])
    xs = [x for l in lines for x, _ in l]
    ys = [y for l in lines for _, y in l]
    if min(xs) < 38 or max(xs) > 165 or min(ys) < 95 or max(ys) > 258:
        raise ValueError("Too big for the plate: pick a smaller size")
    out, e = [], 0.0
    for points in lines:
        out.append("G0 F%d X%.3f Y%.3f Z2.000" % (TRAVEL, *points[0]))
        for i, (a, b) in enumerate(zip(points, points[1:])):
            e += math.dist(a, b) * (FLOW if together else THICK)  # names are covered twice already
            out.append("G1 %sX%.3f Y%.3f E%.5f" % ("F%d " % SPEED if i == 0 else "", *b, e))
    head = HEAD.format(width=max(xs) - min(xs), depth=max(ys) - min(ys), when=time.strftime("%a %d-%m-%Y %H:%M:%S"))
    return (head + "\n".join(out) + "\n" + TAIL).encode()
