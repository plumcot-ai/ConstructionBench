"""Instance geometry with shapely: shapes, gold-scale frames, measures, outline sampling."""

from __future__ import annotations

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from .schema import Instance, View

PT_PER_IN = 72.0


def kind(shape: str) -> str:
    return {"polygon": "area", "polyline": "line", "point": "count"}[shape]


def _polygonal(g: BaseGeometry) -> BaseGeometry:
    if g.is_empty:
        return Polygon()
    if isinstance(g, (Polygon, MultiPolygon)):
        return g
    parts = [p for p in getattr(g, "geoms", []) if isinstance(p, (Polygon, MultiPolygon))]
    return unary_union(parts) if parts else Polygon()


def to_shape(inst: Instance) -> BaseGeometry:
    """Polygon (with holes; repaired with make_valid), LineString, or Point, in the instance's coordinates."""
    if inst.shape == "polygon":
        g = Polygon(inst.pts, holes=inst.holes or None)
        if not g.is_valid:
            g = _polygonal(shapely.make_valid(g))
        return g
    if inst.shape == "polyline":
        return LineString(inst.pts)
    return Point(inst.pts[0])


def anchor(g: BaseGeometry) -> tuple[float, float]:
    """The point that decides which view a geometry lies in: its centroid (a point inside it for areas)."""
    if g.is_empty:
        return (0.0, 0.0)
    p = g.representative_point() if isinstance(g, (Polygon, MultiPolygon)) else g.centroid
    return (p.x, p.y)


def ft_per_pt(view: View | None) -> tuple[float, float] | None:
    """Feet per PDF point across and up at the view's scale; None when the view has no usable scale."""
    if view is None or view.s_x is None or view.s_y is None:
        return None
    return (view.s_x / PT_PER_IN, view.s_y / PT_PER_IN)


def to_frame(g: BaseGeometry, k: tuple[float, float] | None) -> BaseGeometry:
    if k is None:
        return g
    return affinity.scale(g, xfact=k[0], yfact=k[1], origin=(0, 0))


def measure(g: BaseGeometry) -> float:
    """Area for areas, length for lines, 1 for a point."""
    if isinstance(g, (Polygon, MultiPolygon)):
        return g.area
    if isinstance(g, Point):
        return 0.0 if g.is_empty else 1.0
    return g.length


def outline(g: BaseGeometry) -> BaseGeometry:
    return g.boundary if not g.is_empty else LineString()


def sample(line: BaseGeometry, step: float, cap: int = 200_000) -> np.ndarray:
    """Points every `step` along each part of a (multi)line, both ends included; at most `cap` points per part."""
    parts = getattr(line, "geoms", [line]) if not line.is_empty else []
    out = []
    for part in parts:
        s = max(step, part.length / cap)
        d = np.append(np.arange(0.0, part.length, s), part.length)
        out.append(shapely.line_interpolate_point(part, d))
    return np.concatenate(out) if out else np.array([], dtype=object)


def boundary_distances(a: BaseGeometry, b: BaseGeometry, step: float) -> np.ndarray:
    """Distances from points sampled every `step` along a's outline to b's outline, and back."""
    oa, ob = outline(a), outline(b)
    if oa.is_empty or ob.is_empty:
        return np.array([])
    pa, pb = sample(oa, step), sample(ob, step)
    return np.concatenate([shapely.distance(pa, ob), shapely.distance(pb, oa)])
