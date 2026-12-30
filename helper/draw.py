"""Draw a design by steering the head with ordinary move commands, without the printer's own print mode.

The result is a list of (gcode lines, seconds they take) that the helper sends one after another.
"""
import math

from shapely.geometry import LineString

MAX_X, MAX_Y = 170, 130   # MAX_Y is how far the plate may come forward from home: short until measured
TRAVEL = 3000            # mm per minute between lines
PRIME = 3.0              # extra sugar pushed out before the first line, so it does not start dry
RETRACT = 1.0            # pull the sugar back this much between lines, to stop drips
CHUNK = 12               # moves per message
SETTLE = 2.0             # seconds to wait at the start of a line, so sugar is touching before the head moves
OVERLAP = 15.0           # mm a closed shape runs past its own start, so the join is not left open


def overlapped(points):
    """A closed shape carries on a little way round, over where it began."""
    if len(points) < 3 or math.dist(points[0], points[-1]) > 1.0:
        return points
    out, left = list(points), OVERLAP
    for a, b in zip(points, points[1:]):
        step = math.dist(a, b)
        if step >= left:
            part = left / step
            out.append((round(a[0] + (b[0] - a[0]) * part, 2), round(a[1] + (b[1] - a[1]) * part, 2)))
            break
        out.append(b)
        left -= step
    return out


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


def layered(points, layers):
    """Go over a line again without stopping: round again if it is closed, back along it if not."""
    closed = len(points) > 2 and math.dist(points[0], points[-1]) <= 1.0
    out = list(points)
    for n in range(1, layers):
        out += points[1:] if closed or n % 2 == 0 else points[::-1][1:]
    return overlapped(out) if closed else out


def plan(strokes, sugar, flow, speed, centre_x, centre_y, layers=1):
    """flow is sugar units per mm, speed is mm per minute.

    Home is the left edge of the plate, and the BACK end of its travel: from there the plate only comes
    forward. So centre_y and the points below are distances forward from home, and every move is relative,
    which needs no position numbers from the printer. The design's top is the far end from home, away from the skewer handle.
    """
    paths = []
    for stroke in strokes:
        line = LineString(stroke).simplify(0.3)
        points = [(round(centre_x + x, 2), round(centre_y + y, 2)) for x, y in line.coords]
        if any(not (0 <= x <= MAX_X and 0 <= y <= MAX_Y) for x, y in points):
            raise ValueError("That goes off the plate. Pick a smaller size or move it towards the middle.")
        paths.append(points)

    moves = []  # (gcode, seconds)
    at = (0.0, 0.0)

    def go(point, command, rate, extrude=""):
        nonlocal at
        # Forward from home is the printer's minus Y direction.
        moves.append((f"{command} F{rate} X{point[0] - at[0]:.2f} Y{at[1] - point[1]:.2f}{extrude}",
                      math.dist(at, point) / rate * 60))
        at = point

    def feed(amount):
        moves.append((f"G1 F250 E{amount:.3f}", abs(amount) / 250 * 60))

    for number, points in enumerate(in_order(paths)):
        go(points[0], "G0", TRAVEL)
        if sugar:
            if number == 0:
                feed(PRIME)
                moves.append(("G4 P1500", 1.5))  # give it time to reach the plate
            feed(RETRACT)  # primes the first line, and gives back what was pulled after the last one
            moves.append((f"G4 P{int(SETTLE * 1000)}", SETTLE))
            points = layered(points, layers)
        for point in points[1:]:
            if sugar:
                go(point, "G1", speed, f" E{math.dist(at, point) * flow:.3f}")
            else:
                go(point, "G1", speed)
        if sugar:
            feed(-RETRACT)

    chunks = [(["G28 X0 Y0"], 7.0)]
    for i in range(0, len(moves), CHUNK):
        part = moves[i:i + CHUNK]
        # A little longer than the distance alone, to allow for speeding up and slowing down.
        chunks.append((["G91", "M83", *[g for g, _ in part], "G90", "M82"], sum(s for _, s in part) * 1.1 + 0.02 * len(part)))
    # Finish with the plate out, the same move as "Plate out for skewer", to lift the candy off and load a stick.
    chunks.append((["G28 X0 Y0", "G28 Y0 F2000", "G1 Y95 F2500"], 8.0))
    return chunks
