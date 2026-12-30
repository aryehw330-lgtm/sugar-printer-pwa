"""The little bit of geometry the printer program needs, in plain Python so it also runs inside the Android app."""
import math


def _to_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = 0 if not length else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def _reduce(points, tolerance):
    """Douglas-Peucker: drop points that stay within the tolerance of the straight line past them."""
    keep = {0, len(points) - 1}
    todo = [(0, len(points) - 1)]
    while todo:
        first, last = todo.pop()
        far, where = 0, None
        for i in range(first + 1, last):
            d = _to_segment(points[i], points[first], points[last])
            if d > far:
                far, where = d, i
        if far > tolerance:
            keep.add(where)
            todo += [(first, where), (where, last)]
    return [points[i] for i in sorted(keep)]


def simplify(points, tolerance):
    points = [(float(x), float(y)) for x, y in points]
    points = [p for i, p in enumerate(points) if not i or p != points[i - 1]]
    if len(points) < 3:
        return points
    return _reduce(points, tolerance)


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _near(a, b, c, d, reach):
    if _cross(a, b, c) * _cross(a, b, d) < 0 and _cross(c, d, a) * _cross(c, d, b) < 0:
        return True
    return min(_to_segment(a, c, d), _to_segment(b, c, d), _to_segment(c, a, b), _to_segment(d, a, b)) < reach


def pieces(lines, reach):
    """Group lines whose sugar touches (closer than reach). One group means it lifts as one piece."""
    boxes = [(min(x for x, _ in l), min(y for _, y in l), max(x for x, _ in l), max(y for _, y in l)) for l in lines]
    group = list(range(len(lines)))

    def root(i):
        while group[i] != i:
            i = group[i]
        return i

    for i in range(len(lines)):
        for j in range(i):
            p, q = boxes[i], boxes[j]
            if root(i) == root(j) or p[0] > q[2] + reach or q[0] > p[2] + reach or p[1] > q[3] + reach or q[1] > p[3] + reach:
                continue
            if any(_near(a, b, c, d, reach) for a, b in zip(lines[i], lines[i][1:]) for c, d in zip(lines[j], lines[j][1:])):
                group[root(i)] = root(j)
    found = {}
    for i, line in enumerate(lines):
        found.setdefault(root(i), []).append(line)
    return list(found.values())
