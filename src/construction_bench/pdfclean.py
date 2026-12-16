"""Clean plan PDFs and check them for hidden markups.

An estimator's marked-up PDF holds his takeoff as annotations (PDF markups: subject, geometry, quantity in
`/Contents`, his user name in `/T`). Removing them from the pages is not enough: a file written from a clone of his PDF
keeps the removed annotations as unreferenced objects, readable in the raw bytes. `strip_annotations` copies the pages
into a new file after taking every annotation off, so only what the pages reach is written. `hidden_markups` is the
check every input PDF must pass: no annotation (links included), no markup annotation object anywhere in the file
(referenced or not), and no known markup author's name in the raw bytes, in any decoded stream or in the document
information.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

# Markup author names to look for in a file's bytes, beyond the markup objects themselves (which are caught by type
# whatever their author). Empty by default; maintainers list their estimators' markup user names, comma-separated,
# in CBENCH_MARKUP_AUTHORS.
AUTHORS = tuple(a.strip() for a in os.environ.get("CBENCH_MARKUP_AUTHORS", "").split(",") if a.strip())
MARKUP_SUBTYPES = {"/Polygon", "/PolyLine", "/Line", "/Square", "/Circle", "/Ink", "/FreeText", "/Text", "/Stamp",
                   "/Highlight", "/Underline", "/StrikeOut", "/Squiggly", "/Caret", "/Popup", "/FileAttachment",
                   "/Sound", "/Polygon3D"}  # fmt: skip


def strip_annotations(src: Path, out: Path) -> Path:
    """`src` without any annotation (links and form fields too; a link's /Dest would drag the page it points to,
    with its markups, into the copy). Every page is stripped first, then the pages are copied into a new writer, so
    only what they reach is written; the document information is not copied, page labels and optional content
    (layers) are. A markup flattened into the page stays drawn; only the markup tool's back-reference from the flattened
    drawing to the annotation (/Annots, /BBType on the content stream) is dropped."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, NameObject

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(str(src))
    for page in reader.pages:
        if "/Annots" in page:
            del page["/Annots"]
        contents = page.get("/Contents")
        parts = [] if contents is None else contents.get_object()
        for part in parts if isinstance(parts, (ArrayObject, list)) else [parts]:
            part = part.get_object()
            for k in ("/Annots", "/BBType"):
                if k in part:
                    del part[k]
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    root = reader.trailer["/Root"]
    for k in ("/PageLabels", "/OCProperties"):
        if k in root:
            writer._root_object[NameObject(k)] = root[k].clone(writer)
    writer.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
    with open(out, "wb") as f:
        writer.write(f)
    return out


def hidden_markups(pdf: Path, authors: tuple[str, ...] | None = None) -> dict:
    """What a raw read of the file finds of an estimator's markups. Returns {"ok", "annotations": per page subtype
    counts, "markup_objects": [...], "author_hits": [...]}; ok when all three are empty."""
    from pypdf import PdfReader
    from pypdf.generic import DictionaryObject, IndirectObject, StreamObject

    authors = AUTHORS if authors is None else authors
    pdf = Path(pdf)
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # free entries in the xref table are expected
    r = PdfReader(str(pdf))
    annots: dict[str, int] = {}
    for i, page in enumerate(r.pages, start=1):
        a = page.get("/Annots")
        for x in a.get_object() if a is not None else []:
            st = str(x.get_object().get("/Subtype", "?"))
            annots[st] = annots.get(st, 0) + 1
            annots.setdefault(f"page {i}", 0)
            annots[f"page {i}"] += 1
    objs, hits = [], []
    names = [n.encode() for n in authors]
    info = r.metadata or {}
    for k, v in info.items():
        if any(n.lower() in str(v).lower() for n in authors):
            hits.append(f"document info {k}")
    raw = pdf.read_bytes()
    hits += [f"raw bytes: {n.decode()}" for n in names if n in raw]
    # every object the cross-reference lists (in the file body or in object streams), referenced or not; free entries
    # are skipped (asking pypdf for them makes it search the whole file)
    listed = {(num, gen) for gen, d in r.xref.items() for num in d} | {(num, 0) for num in r.xref_objStm}
    for num, gen in sorted(listed):
        try:
            o = r.get_object(IndirectObject(num, gen, r))
        except Exception:  # noqa: BLE001 - free or broken entries
            continue
        if not isinstance(o, DictionaryObject):
            continue
        st = str(o.get("/Subtype", ""))
        if (o.get("/Type") == "/Annot" and st != "/Link" and st != "/Widget") or st in MARKUP_SUBTYPES and "/Rect" in o:
            objs.append(f"obj {num}: {st} {str(o.get('/Subj', ''))[:40]}")
        if any(n in str(o.get("/T", "")) for n in authors):
            hits.append(f"obj {num}: /T names {o.get('/T')}")
        if isinstance(o, StreamObject) and st != "/Image":  # image samples hold no text; decoding them is slow
            try:
                data = o.get_data()
            except Exception:  # noqa: BLE001 - an undecodable stream is checked raw above
                continue
            hits += [f"obj {num}: decoded stream names {n.decode()}" for n in names if n in data]
    return {"ok": not (annots or objs or hits), "annotations": annots, "markup_objects": objs, "author_hits": hits}
