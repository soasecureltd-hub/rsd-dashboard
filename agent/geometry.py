"""Small 2-D helpers. All points are normalised (0-1) frame coordinates."""
from typing import Sequence

Point = tuple[float, float]


def anchor(box, frame_size: tuple[int, int]) -> Point:
    """Bottom-centre of a box (where a person's feet are), normalised."""
    x1, _, x2, y2 = box
    w, h = frame_size
    return ((x1 + x2) / 2 / w, y2 / h)


def point_in_polygon(pt: Point, points: Sequence[Point]) -> bool:
    """Ray casting; works for concave polygons."""
    x, y = pt
    inside = False
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_cross:
                inside = not inside
    return inside


def side_of_line(pt: Point, a: Point, b: Point) -> float:
    """Cross product of A->B and A->pt: >0 one side, <0 the other, 0 on the line."""
    return (b[0] - a[0]) * (pt[1] - a[1]) - (b[1] - a[1]) * (pt[0] - a[0])


def segments_cross(p1: Point, p2: Point, a: Point, b: Point) -> bool:
    """True if segment p1-p2 meets segment a-b (touching counts)."""
    d1, d2 = side_of_line(p1, a, b), side_of_line(p2, a, b)
    d3, d4 = side_of_line(a, p1, p2), side_of_line(b, p1, p2)
    return d1 * d2 <= 0 and d3 * d4 <= 0
