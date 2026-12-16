"""Markups of a marked-up PDF (any PDF markup tool), read with pypdf.

Handled: Polygon (an area), PolyLine and Line (a length), Square and Circle (an area; a small one, at most
COUNT_MAX_PT across, is a count), Ink (freehand strokes, as lengths), and count markups (a markup tool's count tool:
intent /IT naming "Count", one point per vertex when it has /Vertices). Comments, links, form fields, popups and
stamps are skipped.

Per markup: page (1-based), the subject (from /Label, /Subj or the text of /Contents; a markup tool's default subjects
like "Area Measurement" do not name an item), the author (/T), the measured quantity written in /Contents ("245.3
sf", "1,204.5 LF", "12 ea", "3' 6\"") or, failing that, computed from the markup's /Measure dictionary, and the
geometry in **unrotated PDF points**: origin at the top-left of the page's crop box, y down, before /Rotate (the
keys' convention; a crop box that does not start at 0,0 is accounted for).

Also per markup, for the key build's checks: PDF markup /Cutouts as polygon holes (same transform), what /Contents
states and what the geometry x /Measure calibration gives (`contents_qty`, `geom_qty`; areas deduct the cutouts,
volumes need /Depth), and the calibration itself (`cal`: s_x from /X, s_y from /Y). A count markup counts 1 per
annotation, grouped (PolygonCount, /NumCounts) or not. Numbers take any comma grouping ("1,15,687 sf").
"""

from __future__ import annotations

import contextlib
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from .units import _NUM, VOLUME_UNITS, measurement

PT_PER_IN = 72.0
COUNT_MAX_PT = 30.0  # a Square/Circle markup at most this wide and tall is a count symbol
SKIP = {"/Text", "/FreeText", "/Popup", "/Link", "/Widget", "/Highlight", "/Underline", "/StrikeOut", "/Squiggly",
        "/Caret", "/FileAttachment", "/Sound", "/Movie", "/Screen", "/PrinterMark", "/TrapNet", "/Watermark",
        "/Redact", "/Stamp"}  # fmt: skip
GENERIC = {
    "",
    "polygon",
    "polyline",
    "line",
    "rectangle",
    "square",
    "ellipse",
    "circle",
    "ink",
    "pen",
    "cloud",
    "arrow",
    "area",
    "area measurement",
    "length",
    "length measurement",
    "perimeter",
    "perimeter measurement",
    "polylength",
    "count",
    "count measurement",
    "measurement",
    "dimension",
    "highlight",
    "volume measurement",
}


@dataclass
class Markup:
    page: int  # 1-based
    subtype: str  # Polygon, PolyLine, Line, Square, Circle, Ink, Count
    shape: str  # polygon | polyline | point
    parts: list[list[tuple[float, float]]]  # one point list per instance (Ink strokes, count points)
    box: tuple[float, float, float, float] | None  # bounding box, unrotated PDF points
    subject: str  # the text naming the item ("" when none)
    texts: dict[str, str] = field(default_factory=dict)  # /Subj, /Contents, /Label, /T as read
    author: str = ""
    qty: float | None = None
    unit: str | None = None
    qty_source: str = ""  # "contents" | "measure" | "count" | ""
    rotation: int = 0
    holes: list[list[tuple[float, float]]] = field(default_factory=list)  # PDF markup /Cutouts of a polygon
    contents_qty: float | None = None  # what /Contents states (None: it states no quantity)
    contents_unit: str | None = None
    geom_qty: float | None = None  # geometry x /Measure calibration (None: no /Measure)
    geom_unit: str | None = None
    cal: Calibration | None = None  # the /Measure calibration it was drawn with
    intent: str = ""  # /IT (PolygonCount, PolyLineDimension, ...)
    num_counts: int | None = None  # /NumCounts of a grouped count markup (the group's total, on every member)

    @property
    def count(self) -> int:
        return len(self.parts) if self.shape == "point" else 0


def _f(v) -> float:
    return float(v)


def _int(v) -> int | None:
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


def _txt(a, key: str) -> str:
    v = a.get(key)
    if v is None:
        return ""
    with contextlib.suppress(AttributeError):
        v = v.get_object()
    s = str(v)
    if key == "/RC":
        s = re.sub(r"<[^>]+>", " ", s)
    return " ".join(s.replace("\r", " ").split())


def _pairs(arr) -> list[tuple[float, float]]:
    xs = [_f(v) for v in arr]
    return list(zip(xs[0::2], xs[1::2], strict=False))


def _rect(a) -> tuple[float, float, float, float]:
    r = [_f(v) for v in a["/Rect"]]
    x0, y0, x1, y1 = min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])
    rd = a.get("/RD")
    if rd is not None:
        d = [_f(v) for v in rd]
        if x1 - x0 > d[0] + d[2] and y1 - y0 > d[1] + d[3]:
            x0, y0, x1, y1 = x0 + d[0], y0 + d[1], x1 - d[2], y1 - d[3]
    return x0, y0, x1, y1


def _ellipse(x0, y0, x1, y1, n: int = 24) -> list[tuple[float, float]]:
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    return [(cx + rx * math.cos(2 * math.pi * k / n), cy + ry * math.sin(2 * math.pi * k / n)) for k in range(n)]


def _shoelace(pts) -> float:
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1], strict=True))) / 2


def _length(pts) -> float:
    return sum(math.dist(p, q) for p, q in zip(pts, pts[1:], strict=False))


# Length units a /Measure number format (or a /DepthUnit) may name, in feet.
_FT_PER = {"'": 1.0, "ft": 1.0, "feet": 1.0, "foot": 1.0, '"': 1 / 12, "in": 1 / 12, "inch": 1 / 12, "yd": 3.0,
           "m": 1 / 0.3048, "cm": 1 / 30.48, "mm": 1 / 304.8, "km": 1000 / 0.3048, "mi": 5280.0}  # fmt: skip


def _ft_per(u: object) -> float | None:
    return _FT_PER.get(str(u).strip().lower().rstrip(".")) if u is not None else None


def _nf(arr):
    """The first number format of a /Measure array (/X, /Y, /A, /DepthUnit), or None."""
    with contextlib.suppress(AttributeError):
        arr = arr.get_object()
    if arr is None:
        return None
    if isinstance(arr, list) and arr:
        arr = arr[0]
    with contextlib.suppress(AttributeError):
        arr = arr.get_object()
    return arr if hasattr(arr, "get") else None


@dataclass
class Calibration:
    """A markup's /Measure calibration (ISO 32000 12.9; the markup tool writes /X and, for a two-axis calibration, /Y).
    /X[0]/C converts a distance along the unrotated x axis in points into /X[0]/U; /Y[0]/C the same along y (a
    profile calibrated X 1"=4', Y 1"=20'). /A is only the unit the area is displayed in: the area is the shoelace
    area times C_x C_y (in the X unit squared); /A[0]/C converts that into /A[0]/U when the two differ (sq ft ->
    sq m 0.0929) and is 1 when they are the same."""

    fx: float  # feet per point along unrotated x
    fy: float  # feet per point along unrotated y
    area_unit: str = "sq ft"
    depth_ft: float | None = None  # /Depth in feet (a volume markup, a wall's height)

    @property
    def s_x(self) -> float:
        return self.fx * PT_PER_IN

    @property
    def s_y(self) -> float:
        return self.fy * PT_PER_IN


def calibration(a) -> Calibration | None:
    m = a.get("/Measure")
    if m is None:
        return None
    try:
        m = m.get_object()
        x = _nf(m["/X"])
        fu = _ft_per(x.get("/U", "ft")) or 1.0
        fx = _f(x["/C"]) * fu
        y = _nf(m.get("/Y"))
        fy = _f(y["/C"]) * (_ft_per(y.get("/U", x.get("/U", "ft"))) or 1.0) if y is not None else fx
        ar = _nf(m.get("/A"))
        depth = None
        if a.get("/Depth") is not None:
            du = _nf(a.get("/DepthUnit"))
            dunit = du.get("/U", "ft") if du is not None else str(a.get("/DepthUnit") or "ft").lstrip("/")
            depth = _f(a["/Depth"]) * (_ft_per(dunit) or 1.0)
        if fx <= 0 or fy <= 0:
            return None
        return Calibration(fx, fy, str(ar.get("/U", "sq ft")) if ar is not None else "sq ft", depth)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None


def _scaled_length(pts, cal: Calibration) -> float:
    return sum(math.hypot((q[0] - p[0]) * cal.fx, (q[1] - p[1]) * cal.fy) for p, q in zip(pts, pts[1:], strict=False))


def net_area_pt(parts, holes) -> float:
    """Shoelace area of the parts less their cutouts, in square points."""
    return sum(_shoelace(p) for p in parts) - sum(_shoelace(h) for h in holes)


def _measure_qty(a, shape: str, parts, holes=(), volume_unit: str | None = None) -> tuple[float | None, str | None]:
    """The quantity the markup's geometry and /Measure calibration give: an area in SF (cutouts deducted), a length
    in LF, or, for a volume markup (`volume_unit` CY or CF) with a /Depth, the area times the depth."""
    cal = calibration(a)
    if cal is None:
        return None, None
    if shape == "polygon":
        sf = net_area_pt(parts, holes) * cal.fx * cal.fy
        if volume_unit in ("CY", "CF"):
            if not cal.depth_ft:
                return None, None
            cf = sf * cal.depth_ft
            return (cf / 27.0, "CY") if volume_unit == "CY" else (cf, "CF")
        return sf, "SF"
    if shape == "polyline":
        return sum(_scaled_length(p, cal) for p in parts), "LF"
    return None, None


def _subject(texts: dict[str, str]) -> str:
    """The first of /Label, /Subj, /Contents (its measurement stripped) that is not a default subject."""
    for k in ("/Label", "/BSILabel", "/Subj"):
        s = texts.get(k, "")
        if s and s.lower().strip() not in GENERIC:
            return s
    c = texts.get("/Contents") or texts.get("/RC", "")
    q, _ = measurement(c)
    if c:
        c2 = re.sub(rf"(?:{_NUM})\s*(cu\.?\s*yds?|cu\.?\s*ft|sq\.?\s*ft|sq\.?\s*yd|sf|sy|lf|ft|ea|cy|cf)\b\.?", "",
                    c, flags=re.I) if q is not None else c  # fmt: skip
        c2 = re.sub(r"\d+\s*'\s*-?\s*(\d+(\.\d+)?\s*\")?", "", c2).strip(" :-–,;")
        c2 = re.sub(r"^(area|length|perimeter|count)\s*[:=]?\s*$", "", c2, flags=re.I).strip()
        if c2 and c2.lower() not in GENERIC and re.search(r"[A-Za-z]", c2):
            return c2
    return ""


def read_markups(path: str | Path) -> list[Markup]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    out: list[Markup] = []
    for pno, page in enumerate(reader.pages, 1):
        crop = page.cropbox
        left, top = _f(crop.left), _f(crop.top)
        rot = int(page.get("/Rotate", 0) or 0) % 360

        def P(p, left=left, top=top):
            return (p[0] - left, top - p[1])

        annots = page.get("/Annots")
        if annots is None:
            continue
        for ref in annots.get_object():
            a = ref.get_object()
            st = str(a.get("/Subtype", ""))
            it = str(a.get("/IT", ""))
            if st in SKIP and "count" not in it.lower():
                continue
            texts = {k: _txt(a, k) for k in ("/Subj", "/Contents", "/Label", "/BSILabel", "/T", "/RC") if k in a}
            parts: list[list[tuple[float, float]]] = []
            shape, sub = "", st.lstrip("/")
            try:
                if "count" in it.lower():
                    sub, shape = "Count", "point"
                    if "/Vertices" in a:
                        parts = [[p] for p in _pairs(a["/Vertices"])]
                    else:
                        x0, y0, x1, y1 = _rect(a)
                        parts = [[((x0 + x1) / 2, (y0 + y1) / 2)]]
                elif st == "/Polygon":
                    shape, parts = "polygon", [_pairs(a["/Vertices"])]
                elif st == "/PolyLine":
                    shape, parts = "polyline", [_pairs(a["/Vertices"])]
                elif st == "/Line":
                    shape, parts = "polyline", [_pairs(a["/L"])]
                elif st == "/Ink":
                    shape, parts = "polyline", [_pairs(s) for s in a["/InkList"]]
                elif st in ("/Square", "/Circle"):
                    x0, y0, x1, y1 = _rect(a)
                    if max(x1 - x0, y1 - y0) <= COUNT_MAX_PT:
                        sub, shape, parts = "Count", "point", [[((x0 + x1) / 2, (y0 + y1) / 2)]]
                    elif st == "/Square":
                        shape, parts = "polygon", [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]
                    else:
                        shape, parts = "polygon", [_ellipse(x0, y0, x1, y1)]
                else:
                    continue
            except (KeyError, TypeError, ValueError):
                continue
            n_min = {"polygon": 3, "polyline": 2, "point": 1}[shape]
            parts = [p for p in parts if len(p) >= n_min]
            if not parts:
                continue
            holes: list[list[tuple[float, float]]] = []
            if shape == "polygon" and a.get("/Cutouts") is not None:
                with contextlib.suppress(KeyError, TypeError, ValueError, AttributeError):
                    holes = [h for h in (_pairs(c) for c in a["/Cutouts"].get_object()) if len(h) >= 3]
            cq, cu = measurement(texts.get("/Contents") or texts.get("/RC", ""))
            vol = cu if cu in VOLUME_UNITS else ("CF" if "volume" in it.lower() else None)
            gq, gu = _measure_qty(a, shape, parts, holes, vol) if shape != "point" else (None, None)
            q, u = cq, cu
            src = "contents" if q is not None else ""
            if shape == "point":
                # A count markup is one counted item: its /Contents is its count ("1"), and its /Vertices are
                # the outline of the symbol drawn, not points (a real marked-up PDF, 2026-11-19).
                # Its /Contents number is not the count (it varies); the markup list's count is the number of markups.
                # A grouped count (PolygonCount with /NumCounts) shows the group's total on every member: still 1.
                q, u, src = 1.0, "EA", "count"
                if "count" in it.lower() and "/Vertices" in a:
                    x0, y0, x1, y1 = _rect(a)
                    parts = [[((x0 + x1) / 2, (y0 + y1) / 2)]]
            elif q is None:
                q, u = gq, gu
                src = "measure" if q is not None else ""
            pts_all = [P(p) for part in parts for p in part]
            xs, ys = [p[0] for p in pts_all], [p[1] for p in pts_all]
            if shape == "point" and "/Rect" in a and len(parts) == 1:
                x0, y0, x1, y1 = _rect(a)
                (bx0, by0), (bx1, by1) = P((x0, y1)), P((x1, y0))
                box = (bx0, by0, bx1, by1)
            else:
                box = (min(xs), min(ys), max(xs), max(ys))
            out.append(
                Markup(
                    page=pno,
                    subtype=sub,
                    shape=shape,
                    parts=[[P(p) for p in part] for part in parts],
                    box=box,
                    subject=_subject(texts),
                    texts=texts,
                    author=texts.get("/T", ""),
                    qty=q,
                    unit=u,
                    qty_source=src,
                    rotation=rot,
                    holes=[[P(p) for p in h] for h in holes],
                    contents_qty=cq if shape != "point" else None,
                    contents_unit=cu if shape != "point" else None,
                    geom_qty=gq,
                    geom_unit=gu,
                    cal=calibration(a),
                    intent=it.lstrip("/"),
                    num_counts=_int(a.get("/NumCounts")),
                )
            )
    return out


def count_box(pt: tuple[float, float], half: float = 6.0) -> tuple[float, float, float, float]:
    """An occurrence box around a count point that has no box of its own."""
    return (pt[0] - half, pt[1] - half, pt[0] + half, pt[1] + half)


@dataclass
class SubjectGroup:
    """Every markup with the same subject: one line on the intake page, one row in the mapping CSV."""

    subject: str
    markups: list[Markup]

    @property
    def text(self) -> str:
        return self.subject or "(no subject)"

    def totals(self) -> dict[str, float]:
        """Measured total per unit (SF, LF, EA, ...)."""
        t: dict[str, float] = {}
        for m in self.markups:
            if m.qty is not None and m.unit:
                t[m.unit] = t.get(m.unit, 0.0) + m.qty
        return t

    @property
    def unmeasured(self) -> int:
        return sum(1 for m in self.markups if m.qty is None)


def group_by_subject(markups: list[Markup]) -> list[SubjectGroup]:
    groups: dict[str, SubjectGroup] = {}
    for m in markups:
        k = " ".join(m.subject.lower().split())
        groups.setdefault(k, SubjectGroup(m.subject, [])).markups.append(m)
    return list(groups.values())
