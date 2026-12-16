"""Which scope item a row or a markup is (docs/KEYS.md, "How to hand in a key").

In order, the first rule that decides wins:

0. **mapping**: a person's answer in the project's mapping CSV (`source_text,item_id`; item_id a scope id, an item
   number, `extra` or `ignore`), matched on the source text with case and spacing ignored. Applied first, so reruns
   repeat a person's answers;
1. **item number**: the text starts with a scope item's number, written as "18", "Item 18", "18 -", "18.", "#18",
   "18A". If the rest of the text names something else and the unit does not fit the item, it goes to a person;
2. **description**: the description equals one scope item's, after case, punctuation and a unit in parentheses
   ("(SF)") are dropped;
3. **fuzzy**: difflib ratio >= 0.85 against a unit-compatible item, and at least 0.1 above the second best.

Anything else "needs a person": it is listed on the intake page with the line to add to the mapping CSV, and is
never silently scored as an extra.
"""

from __future__ import annotations

import csv
import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path

from .units import compatible, unit

FUZZY_MIN = 0.85
FUZZY_MARGIN = 0.10
SPECIAL = ("extra", "ignore")

_ITEM_NO = re.compile(
    r"^\s*(?:bid\s+item|item\s*no\.?|item|no\.?|#)?\s*#?\s*([0-9]+[A-Z]?)(?=$|\.(?!\d)|[\s\-–—:),;/])[\s.\-–—:),;/]*",
    re.I,
)
_UNIT_PAREN = re.compile(
    r"\(\s*(?:sf|sq\.?\s*ft|sqft|sy|sq\.?\s*yd|sqyd|lf|ft|ea|each|cy|ton|tons|ls|lump\s*sum|ac)\s*\)", re.I
)


def norm_text(s: str) -> str:
    """Case and spacing folded: the key mapping-CSV lookups use."""
    return " ".join(str(s or "").lower().split())


def norm_desc(s: str) -> str:
    """A description for comparing: lower case, "&" -> "and", a unit in parentheses dropped, punctuation -> space."""
    s = _UNIT_PAREN.sub(" ", str(s or "").lower()).replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def split_item_no(text: str) -> tuple[str | None, str]:
    """("18", "REMOVE CONCRETE") from "18 REMOVE CONCRETE" / "Item 18 - Remove concrete"; (None, text) otherwise."""
    m = _ITEM_NO.match(str(text or ""))
    if not m:
        return None, str(text or "").strip()
    return m.group(1).upper(), str(text)[m.end() :].strip()


@dataclass
class Match:
    item: str | None  # a scope id, "extra", "ignore", or None (needs a person)
    method: str  # mapping | item_no | description | fuzzy | none
    confidence: float
    note: str = ""
    candidates: list[tuple[str, float]] = field(default_factory=list)  # (scope id, ratio), best first

    @property
    def needs_person(self) -> bool:
        return self.item is None


class MappingError(ValueError):
    pass


def load_mapping(path: str | Path | None, scope_items: list[dict]) -> dict[str, str]:
    """The mapping CSV (`source_text,item_id`, header optional, `#` comments): normalized source text -> scope id,
    "extra" or "ignore". An item number is accepted for the id. An unknown id is an error (a typo must not drop a
    row)."""
    if path is None or not Path(path).exists():
        return {}
    ids = {str(i["id"]) for i in scope_items}
    by_no: dict[str, list[str]] = {}
    for i in scope_items:
        by_no.setdefault(str(i.get("item_no", "")).upper(), []).append(str(i["id"]))
    out: dict[str, str] = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for n, row in enumerate(csv.reader(f), 1):
            if not row or not "".join(row).strip():
                continue
            if row[0].lstrip().startswith("#") and not (
                len(row) == 2
                and (row[1].strip().lower() in SPECIAL or row[1].strip() in ids or row[1].strip().upper() in by_no)
            ):
                continue  # a comment; "#4 rebar,i07" is an answer
            if len(row) < 2:
                raise MappingError(f"{path}:{n}: expected source_text,item_id, got {row!r}")
            src, target = row[0], row[1].strip()
            if n == 1 and norm_text(src) == "source_text":
                continue
            t = target.lower()
            if t in SPECIAL:
                out[norm_text(src)] = t
            elif target in ids:
                out[norm_text(src)] = target
            elif len(by_no.get(target.upper(), [])) == 1:
                out[norm_text(src)] = by_no[target.upper()][0]
            else:
                raise MappingError(
                    f"{path}:{n}: {target!r} is not a scope id, a unique item number, 'extra' or 'ignore'"
                )
    return out


def mapping_line(text: str, target: str) -> str:
    """The CSV line a person adds to the mapping file."""
    from io import StringIO

    buf = StringIO()
    csv.writer(buf, lineterminator="").writerow([text, target])
    return buf.getvalue()


class Matcher:
    def __init__(self, scope_items: list[dict], mapping: dict[str, str] | None = None):
        self.items = {str(i["id"]): i for i in scope_items}
        self.mapping = mapping or {}
        self.by_no: dict[str, list[str]] = {}
        for i in scope_items:
            self.by_no.setdefault(str(i.get("item_no", "")).strip().upper(), []).append(str(i["id"]))
        self.desc = {iid: norm_desc(i.get("description", "")) for iid, i in self.items.items()}

    def _fits(self, iid: str, u: str | None) -> bool:
        it = self.items[iid]
        return compatible(u, it.get("measure_unit"), it.get("unit"))

    def ratio(self, a: str, iid: str) -> float:
        return difflib.SequenceMatcher(None, a, self.desc[iid]).ratio() if a and self.desc[iid] else 0.0

    def candidates(self, desc: str, n: int = 3) -> list[tuple[str, float]]:
        a = norm_desc(desc)
        rs = sorted(((iid, self.ratio(a, iid)) for iid in self.items), key=lambda x: -x[1])
        return [(i, round(r, 3)) for i, r in rs[:n] if r > 0]

    def match(
        self, text: str, src_unit: object = None, item_no: object = None, description: str | None = None
    ) -> Match:
        """`text` is the row's or markup's whole text (what the mapping CSV keys on); `item_no` and `description`
        come from their own columns when the sheet has them."""
        u = unit(src_unit)
        hit = self.mapping.get(norm_text(text))
        if hit:
            return Match(hit, "mapping", 1.0, "a person's answer (mapping CSV)")
        no, rest = (str(item_no).strip().upper(), description or "") if item_no not in (None, "") else (None, "")
        if no is None:
            no, rest = split_item_no(text)
            rest = description or rest
            if no and re.match(r"^\s*\d+(?:[./]\d+)?\s*(?:in\b|inch|\"|”|''|-in\b)", text, re.I):
                no, rest = None, ""  # "12 in 45 deg bend", '8" water line': a pipe size, not an item number
        else:
            no = split_item_no(no)[0] or no
        desc = rest if no else (description or text)
        cands = self.candidates(desc)

        if no and no in self.by_no:
            ids = self.by_no[no]
            fit = [i for i in ids if self._fits(i, u)] if len(ids) > 1 else ids
            if len(fit) == 1:
                iid = fit[0]
                a = norm_desc(rest)
                r = self.ratio(a, iid) if a else 1.0
                if a and r < 0.5 and norm_desc(self.items[iid].get("description") or ""):
                    return Match(
                        None,
                        "none",
                        0.0,
                        f"starts with item number {no}, but the text does not fit "
                        f"{self.items[iid].get('description', iid)} (held for a person)",
                        cands,
                    )
                conf = 1.0 if r >= 0.5 else 0.9
                note = "" if r >= 0.5 else "the item number matches; the description differs"
                return Match(iid, "item_no", conf, note)
            if len(fit) > 1:
                return Match(None, "none", 0.0, f"item number {no} is on several scope items", cands)

        if no and no not in self.by_no and item_no in (None, ""):
            desc = description or text  # "4 INCH SIDEWALK": the leading number was not an item number
            cands = self.candidates(desc)
        a = norm_desc(desc)
        if a:
            eq = [i for i, d in self.desc.items() if d == a]
            fit = [i for i in eq if self._fits(i, u)]
            if len(fit) == 1:
                return Match(fit[0], "description", 0.97)
            if len(fit) > 1:
                return Match(None, "none", 0.0, "the description is on several scope items", cands)
            if eq:
                return Match(None, "none", 0.0, f"the description matches, the unit ({u}) does not", cands)

            rs = sorted(((self.ratio(a, i), i) for i in self.items if self._fits(i, u)), reverse=True)
            if rs and rs[0][0] >= FUZZY_MIN:
                second = rs[1][0] if len(rs) > 1 else 0.0
                if rs[0][0] - second >= FUZZY_MARGIN:
                    return Match(rs[0][1], "fuzzy", round(rs[0][0], 3), f"next best {second:.2f}")
                return Match(
                    None, "none", 0.0, f"two items are close ({rs[0][0]:.2f} and {second:.2f}): which one?", cands
                )
        why = f"no scope item has number {no}" if no and no not in self.by_no else "no scope item fits"
        return Match(None, "none", 0.0, why, cands)
