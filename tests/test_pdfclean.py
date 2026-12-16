"""construction_bench.pdfclean: the hidden-markup check finds a markup left as an unreferenced object (what a cloned
file keeps), and strip_annotations writes a file that passes it with the drawing unchanged. Plus: every plan PDF
present locally passes the check."""

import json
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject

from construction_bench.pdfclean import hidden_markups, strip_annotations

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _author(monkeypatch):
    """The markup author the check looks for (CBENCH_MARKUP_AUTHORS in real use)."""
    monkeypatch.setattr("construction_bench.pdfclean.AUTHORS", ("Estimator1",))


def _annot(writer: PdfWriter, author: str, subj: str, contents: str):
    a = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Polygon"),
            NameObject("/Rect"): ArrayObject([FloatObject(10), FloatObject(10), FloatObject(100), FloatObject(100)]),
            NameObject("/T"): TextStringObject(author),
            NameObject("/Subj"): TextStringObject(subj),
            NameObject("/Contents"): TextStringObject(contents),
            NameObject("/Vertices"): ArrayObject([NumberObject(v) for v in (10, 10, 100, 10, 100, 100)]),
        }
    )
    return writer._add_object(a)


def _marked(path: Path) -> Path:
    """A one-page PDF with a takeoff markup on the page, written the leaky way: annotation removed from the page of
    a cloned file, its object still written."""
    w = PdfWriter()
    w.add_blank_page(612, 792)
    ref = _annot(w, "Estimator1", "SV1 - Sheet Vinyl", "19,427 sf")
    w.pages[0][NameObject("/Annots")] = ArrayObject([ref])
    w.write(path)
    return path


def test_check_finds_a_live_markup(tmp_path):
    r = hidden_markups(_marked(tmp_path / "marked.pdf"))
    assert not r["ok"] and r["annotations"] and r["markup_objects"] and r["author_hits"]


def test_check_finds_an_orphan_markup_and_strip_removes_it(tmp_path):
    marked = _marked(tmp_path / "marked.pdf")
    w = PdfWriter(clone_from=str(marked))  # the leaky method: off the page, still in the file
    del w.pages[0]["/Annots"]
    leaky = tmp_path / "leaky.pdf"
    w.write(leaky)
    assert PdfReader(str(leaky)).pages[0].get("/Annots") is None
    r = hidden_markups(leaky)
    assert not r["ok"] and r["markup_objects"] and any("Estimator1" in h for h in r["author_hits"])
    clean = strip_annotations(marked, tmp_path / "clean.pdf")
    assert hidden_markups(clean)["ok"]
    assert b"Estimator1" not in clean.read_bytes()
    d = pdfium.PdfDocument(str(clean))
    assert len(d) == 1 and tuple(round(x) for x in d[0].get_size()) == (612, 792)


def test_document_info_author_is_caught_and_not_copied(tmp_path):
    w = PdfWriter()
    w.add_blank_page(200, 200)
    w.add_metadata({"/Author": "Estimator1"})
    p = tmp_path / "info.pdf"
    w.write(p)
    assert not hidden_markups(p)["ok"]
    assert hidden_markups(strip_annotations(p, tmp_path / "out.pdf"))["ok"]


def _local_plan_pdfs() -> list[Path]:
    out, seen = [], set()
    for m in sorted(ROOT.glob("benchmarks/*/data/MANIFEST.json")):
        bench = m.parent.parent
        for e in json.loads(m.read_text())["files"]:
            f = bench / "data" / e["project"] / e["file"]
            if f.exists() and e["sha256"] not in seen and not e.get("known_annotations"):
                seen.add(e["sha256"])
                out.append(f)
    return out


@pytest.mark.parametrize(
    "pdf", _local_plan_pdfs(), ids=lambda p: f"{p.parent.parent.parent.name}/{p.parent.name}/{p.name}"
)
def test_local_plan_pdfs_carry_no_hidden_markups(pdf):
    """Runs only where the plan PDFs have been fetched (data/ is not in git)."""
    r = hidden_markups(pdf)
    assert r["ok"], {k: (v if k == "annotations" else v[:5]) for k, v in r.items() if k != "ok"}
