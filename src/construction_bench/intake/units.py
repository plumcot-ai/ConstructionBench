"""Units on intake: a delivered quantity into its item's measure unit, with the scorer's exact conversions.

A quantity whose unit converts exactly to the item's measure unit (SY -> SF x 9, FT -> LF) is converted. One that
does not (CY for an SF item, SF for an LF item) is kept as delivered, with `meta.units[id].delivered` naming its
unit: the scorer then reads it as null and lists it under "delivered in a unit with no exact conversion", so the
report says why the item has no answer instead of "no quantity".
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..measure import conversion_factor
from ..schema import normalize_unit

# Words estimators write for units, beyond schema.UNIT_ALIASES (applied after normalize_unit).
_EXTRA = {
    "SQFEET": "SF",
    "SQUAREFEET": "SF",
    "SQUAREFOOT": "SF",
    "FT2": "SF",
    "FT²": "SF",
    "SQ": "SF",
    "SQUAREYARDS": "SY",
    "SQUAREYARD": "SY",
    "YD2": "SY",
    "YD²": "SY",
    "LINEARFEET": "LF",
    "LINEARFOOT": "LF",
    "LINFEET": "LF",
    "FEET": "LF",
    "FOOT": "LF",
    "'": "LF",
    "COUNT": "EA",
    "CT": "EA",
    "NO": "EA",
    "PCS": "EA",
    "PC": "EA",
    "CUBICYARDS": "CY",
    "CUBICYARD": "CY",
    "YD3": "CY",
}


def unit(u: object) -> str | None:
    """A delivered unit in the scorer's spelling (SF, SY, LF, EA, CY, ...), or None when empty."""
    if u is None:
        return None
    s = str(u).strip()
    if not s:
        return None
    n = normalize_unit(s)
    n = normalize_unit(_EXTRA.get(n, n))
    if n not in _KNOWN:  # "SF (square feet)", "LF - feet": the first word
        first = re.match(r"\s*([A-Za-z.²']+)", s)
        if first:
            f = normalize_unit(first.group(1))
            f = normalize_unit(_EXTRA.get(f, f))
            if f in _KNOWN:
                return f
    return n or None


_KNOWN = {"SF", "SY", "LF", "EA", "CY", "TON", "CF", "LB", "LS", "AC", "GAL", "HR", "DAY", "MO"}


@dataclass
class Converted:
    value: float | None  # in the measure unit when `factor` is not None, else as delivered
    delivered: str | None  # the unit `value` is in
    factor: float | None  # measure unit per delivered unit; None: no exact conversion

    def text(self, qty: float | None, src_unit: str | None) -> str:
        if qty is None:
            return ""
        if self.factor is None:
            return f"{qty:g} {src_unit or '?'}: no exact conversion, kept as delivered"
        if self.factor == 1 and normalize_unit(src_unit) == normalize_unit(self.delivered):
            return f"{qty:g} {self.delivered}"
        return f"{qty:g} {src_unit} → {self.value:g} {self.delivered}"


def to_measure(qty: float | None, src_unit: str | None, measure_unit: str | None) -> Converted:
    """`qty` in `src_unit` into `measure_unit`. A missing source unit is read as the measure unit (the scope sheet's
    Quantity column is in the "Measure in" unit)."""
    if qty is None:
        return Converted(None, measure_unit, None)
    if measure_unit is None:
        return Converted(qty, src_unit, None)
    if src_unit is None:
        return Converted(qty, measure_unit, 1.0)
    f = conversion_factor(src_unit, measure_unit)
    if f is None:
        return Converted(qty, src_unit, None)
    return Converted(qty * f, measure_unit, f)


def compatible(src_unit: str | None, measure_unit: str | None, bid_unit: str | None) -> bool:
    """Can a quantity in `src_unit` answer an item (its measure unit, or its bid unit as printed)? No unit: yes."""
    if src_unit is None:
        return True
    if measure_unit and conversion_factor(src_unit, measure_unit) is not None:
        return True
    return bool(bid_unit) and (
        normalize_unit(src_unit) == normalize_unit(bid_unit) or conversion_factor(src_unit, bid_unit) is not None
    )


# --------------------------------------------------------------------------- numbers as people write them

# Any digit run with commas anywhere: US grouping "174,918" and Indian grouping "1,74,918" / "1,15,687" alike (the
# commas are stripped; the markup tool writes the grouping of the estimator's locale).
# digit grouping: western (1,234,567) and Indian (1,15,687) groups; "2,3" or "1,2,3" are not one number
_NUM = r"[-+]?\d{1,3}(?:,\d{2})*(?:,\d{3})+(?:\.\d+)?(?!\d)|[-+]?\d+(?:\.\d+)?|[-+]?\.\d+"
_FT_IN = re.compile(rf"({_NUM})\s*'\s*-?\s*(?:({_NUM})\s*(?:\"|''|in\b))?")
_QTY_UNIT = re.compile(
    rf"({_NUM})\s*(cu\.?\s*yds?|cu\.?\s*ft|cubic\s*yards?|cubic\s*feet|yd³|yd3|ft³|ft3|cy|cf|"
    rf"sq\.?\s*ft|sq\.?\s*yds?|sq\.?\s*yd|ft²|ft2|yd²|sf|sy|lf|l\.f\.|ft|feet|ea|each|count|ac)(?![A-Za-z0-9])",
    re.I,
)
_UNIT_WORD = {
    "sqft": "SF",
    "sf": "SF",
    "ft²": "SF",
    "ft2": "SF",
    "sqyd": "SY",
    "sqyds": "SY",
    "sy": "SY",
    "yd²": "SY",
    "lf": "LF",
    "l.f.": "LF",
    "ft": "LF",
    "feet": "LF",
    "ea": "EA",
    "each": "EA",
    "count": "EA",
    "cy": "CY",
    "cuyd": "CY",
    "cuyds": "CY",
    "cu.yd": "CY",
    "cu.yds": "CY",
    "cubicyard": "CY",
    "cubicyards": "CY",
    "yd³": "CY",
    "yd3": "CY",
    "cf": "CF",
    "cuft": "CF",
    "cu.ft": "CF",
    "cubicfeet": "CF",
    "ft³": "CF",
    "ft3": "CF",
    "ac": "AC",
}
VOLUME_UNITS = {"CY", "CF"}


def number(v: object) -> float | None:
    """A cell or text as a number: 1204.5, "1,204.5", " 12 "; None for blanks, text and money ("$1,200")."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s or "$" in s:
        return None
    m = re.fullmatch(rf"({_NUM})\s*([A-Za-z.²' ]*)", s)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def number_and_unit(v: object) -> tuple[float | None, str | None]:
    """A quantity cell that may carry its unit ("1,204.5 LF", "245 sf"), or a plain number."""
    q = number(v)
    if q is None or isinstance(v, (int, float)):
        return q, None
    m = re.fullmatch(rf"\s*({_NUM})\s*([A-Za-z.²]+)\s*", str(v))
    return q, unit(m.group(2)) if m else None


def _float(s: str) -> float:
    return float(s.replace(",", ""))


def measurement(text: str) -> tuple[float | None, str | None]:
    """The measurement a markup's text carries: "245.3 sf" -> (245.3, SF), "1,204.5 LF", "12 ea", "3' 6\"" ->
    (3.5, LF), "1,15,687 sf" (Indian grouping) -> (115687, SF), "152 cu yd" -> (152, CY): volumes are tagged CY or CF,
    never read as an area. (None, None) when there is none."""
    if not text:
        return None, None
    m = _QTY_UNIT.search(text)
    if m:
        w = re.sub(r"\s+", "", m.group(2).lower())
        return _float(m.group(1)), _UNIT_WORD.get(w, _UNIT_WORD.get(w.replace(".", ""), unit(w)))
    m = _FT_IN.search(text)
    if m:
        ft = _float(m.group(1))
        inch = _float(m.group(2)) if m.group(2) else 0.0
        return ft + inch / 12.0, "LF"
    return None, None
