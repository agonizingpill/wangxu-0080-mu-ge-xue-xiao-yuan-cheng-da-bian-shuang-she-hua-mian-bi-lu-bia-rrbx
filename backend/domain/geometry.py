"""Clip projected camera footprints to seat zone rectangles."""
from math import fabs


def corners(rect):
    return [(rect["x0"], rect["y0"]), (rect["x1"], rect["y0"]),
            (rect["x1"], rect["y1"]), (rect["x0"], rect["y1"])]


def footprint(rect, transform):
    return [
        tuple(row[0] * x + row[1] * y + row[2] for row in transform)
        for x, y in corners(rect)
    ]


def clip(polygon, coordinate, limit, keep_greater):
    if not polygon:
        return []
    answer = []
    shift = 1 if keep_greater else -1
    edge_start = polygon[-1]
    for edge_end in polygon:
        prior = (edge_start[coordinate] - limit) * shift >= 0
        current = (edge_end[coordinate] - limit) * shift >= 0
        if prior != current:
            ratio = (limit - edge_start[coordinate]) / (edge_end[coordinate] - edge_start[coordinate])
            answer.append(tuple(s + (e - s) * ratio for s, e in zip(edge_start, edge_end, strict=True)))
        if current:
            answer.append(edge_end)
        edge_start = edge_end
    return answer


def intersection_area(polygon, rect):
    for axis, low, high in ((0, "x0", "x1"), (1, "y0", "y1")):
        polygon = clip(polygon, axis, rect[low], True)
        polygon = clip(polygon, axis, rect[high], False)
    if len(polygon) < 3:
        return 0.0
    edges = zip(polygon, polygon[1:] + polygon[:1])
    return fabs(sum(a[0]*b[1] - a[1]*b[0] for a, b in edges)) / 2


def inflated(rect, padding):
    return {"x0": rect["x0"] - padding, "y0": rect["y0"] - padding,
            "x1": rect["x1"] + padding, "y1": rect["y1"] + padding}
