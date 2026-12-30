"""Draw a design by steering the head with ordinary move commands, without the printer's own print mode.

The result is a list of (gcode lines, seconds they take) that the helper sends one after another.
"""
import math

from shapely.geometry import LineString

MAX_X, MAX_Y = 120, 20   # held very short until the plate's real travel is measured: it hit the front end
TRAVEL = 3000            # mm per minute between lines
RETRACT = 1.0            # pull the sugar back this much between lines, to stop drips
CHUNK = 12               # moves per message


def in_order(strokes):
    """Draw the nearest line next, starting from whichever of its ends is closer."""
    left, at, out = list(strokes), (0.0, 0.0), []
    while left:
        i, backwards = min(((i, b) for i in range(len(left)) for b in (False, True)),
                           key=lambda c: math.dist(at, left[c[0]][-1 if c[1] else 0]))
        stroke = left.pop(i)
        out.append(stroke[::-1] if backwards else stroke)
        at = out[-1][-1]
    return out


def plan(strokes, sugar, flow, speed, centre_x, centre_y):
    """flow is sugar units per mm, speed is mm per minute.

    Home is the left edge, near the front of the plate. Larger Y is further back on the plate, so the
    design's top goes towards larger Y, away from the hand holding the skewer.
    """
    paths = []
    for stroke in strokes:
        line = LineString(stroke).simplify(0.3)
        points = [(round(centre_x + x, 2), round(centre_y + y, 2)) for x, y in line.coords]
        if any(not (0 <= x <= MAX_X and 0 <= y <= MAX_Y) for x, y in points):
            raise ValueError("That goes off the plate. Pick a smaller size or move it towards the middle.")
        paths.append(points)

    moves = []  # (gcode, seconds)
    at, fed = (0.0, 0.0), 0.0

    def go(point, command, rate, extrude=""):
        nonlocal at
        moves.append((f"{command} F{rate} X{point[0]} Y{point[1]}{extrude}", math.dist(at, point) / rate * 60))
        at = point

    def feed(amount):
        nonlocal fed
        fed += amount
        moves.append((f"G1 F250 E{fed:.3f}", abs(amount) / 250 * 60))

    for number, points in enumerate(in_order(paths)):
        go(points[0], "G0", TRAVEL)
        if sugar:
            feed(RETRACT)  # primes the first line, and gives back what was pulled after the last one
        for point in points[1:]:
            if sugar:
                fed += math.dist(at, point) * flow
                go(point, "G1", speed, f" E{fed:.3f}")
            else:
                go(point, "G1", speed)
        if sugar:
            feed(-RETRACT)

    chunks = [(["G28 X0 Y0", "G92 E0"], 7.0)]
    for i in range(0, len(moves), CHUNK):
        part = moves[i:i + CHUNK]
        # A little longer than the distance alone, to allow for speeding up and slowing down.
        chunks.append(([g for g, _ in part], sum(s for _, s in part) * 1.1 + 0.02 * len(part)))
    chunks.append((["G28 X0 Y0"], 1.0))
    return chunks
