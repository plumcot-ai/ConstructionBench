"""Intake: estimator sheets, marked-up PDFs and loose JSON -> keys and submissions; the scope sheet; report labels."""

import json

import openpyxl
import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, RectangleObject, TextStringObject

from construction_bench.cli import main
from construction_bench.intake.match import Matcher, load_mapping, split_item_no
from construction_bench.intake.pdfmarks import read_markups
from construction_bench.intake.sheet import read_sheet
from construction_bench.intake.units import measurement
from construction_bench.schema import load_key

P = "CN-77"
SCOPE = [
    {"id": "i01", "item_no": "41", "description": "MINOR CONCRETE (SIDEWALK)", "unit": "SQFT", "measure_unit": "SF"},
    {"id": "i02", "item_no": "42", "description": "MINOR CONCRETE (CURB AND GUTTER)", "unit": "LF",
     "measure_unit": "LF"},
    {"id": "i03", "item_no": "18", "description": "REMOVE CONCRETE", "unit": "SQYD", "measure_unit": "SF"},
    {"id": "i04", "item_no": "50", "description": "DETECTABLE WARNING SURFACE", "unit": "EA", "measure_unit": "EA"},
    {"id": "i05", "item_no": "60", "description": "PCC PAVEMENT (8 INCH)", "unit": "SQYD", "measure_unit": "SF"},
    {"id": "i06", "item_no": "61", "description": "PCC PAVEMENT (10 INCH)", "unit": "SQYD", "measure_unit": "SF"},
    {"id": "i07", "item_no": "70", "description": "BAR REINFORCING STEEL", "unit": "LB", "measure_unit": None,
     "not_measured": True, "not_measured_reason": "reinforcing steel by weight: not a drawn quantity"},
    {"id": "i08", "item_no": "10", "description": "MOBILIZATION", "unit": "LS", "measure_unit": None},
]  # fmt: skip


@pytest.fixture
def bench(tmp_path, monkeypatch):
    d = tmp_path / "projects" / P
    d.mkdir(parents=True)
    (d / "scope.json").write_text(json.dumps({"project": P, "version": "0.1", "items": SCOPE}))
    pm = {"plans.pdf": [{"page": 1, "orig_page": 3}, {"page": 2, "orig_page": 5}],
          "plans_brief.pdf": [{"page": 1, "orig_page": 3}]}  # fmt: skip
    (d / "page_map.json").write_text(json.dumps(pm))
    (tmp_path / "keys").mkdir()
    monkeypatch.chdir(tmp_path)
    return tmp_path


def estimator_xlsx(path):
    """Odd headers under a title row, a price column, a blank row and a subtotal row, on a second sheet."""
    wb = openpyxl.Workbook()
    wb.active.title = "Cover"
    wb.active["A1"] = "Bid summary"
    ws = wb.create_sheet("Takeoff 3-11")
    ws.append(["ACME Concrete: takeoff for CN-77", None, None, None, None])
    ws.append([None])
    ws.append(["Bid Item #", "Item Description", "UOM", "Takeoff Qty", "Unit Price ($)"])
    rows = [
        ("41", "Minor concrete sidewalk", "SF", 1200, 8.5),
        (None, "Remove concrete", "SY", 100, 3),  # description equality; SY -> SF x 9
        (None, "Minor concrete (curb & gutter) (LF)", "LF", 300, 30),  # & and the unit in parentheses
        (None, "Detectable warning surfaces", "EA", 6, 200),  # fuzzy
        (None, "PCC pavement 9 inch", "SY", 50, 90),  # close to both PCC items: needs a person
        (None, None, None, None, None),
        (None, "Subtotal", None, 1656, None),
        (None, "Saw cut", "LF", 116, 4),  # nothing like it: needs a person
    ]
    for r in rows:
        ws.append(list(r))
    wb.save(path)
    return path


def _annot(subtype, **kv):
    d = DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject(subtype)})
    for k, v in kv.items():
        if isinstance(v, str):
            d[NameObject("/" + k)] = TextStringObject(v)
        else:
            d[NameObject("/" + k)] = ArrayObject([FloatObject(x) for x in v])
    return d


def marked_pdf(path, sidewalk="1,190 sf", remove="95 sy"):
    """Page 1: 612 x 792; page 2: a MediaBox starting at (100, 50). markup-tool-style subjects and contents."""
    w = PdfWriter()
    w.add_blank_page(612, 792)
    p2 = w.add_blank_page(612, 792)
    p2.mediabox = RectangleObject([100, 50, 712, 842])
    sq = [100, 700, 200, 700, 200, 600, 100, 600]
    w.add_annotation(0, _annot("/Polygon", Rect=[100, 600, 200, 700], Vertices=sq,
                               Subj="41 Minor concrete (sidewalk)", Contents=sidewalk))  # fmt: skip
    w.add_annotation(0, _annot("/PolyLine", Rect=[50, 50, 400, 60], Vertices=[50, 50, 400, 50, 400, 60],
                               Subj="Length Measurement", Contents="MINOR CONCRETE (CURB AND GUTTER) 301.5 LF"))  # noqa: E501  # fmt: skip
    w.add_annotation(0, _annot("/Polygon", Rect=[300, 300, 400, 400], Vertices=[300, 300, 400, 300, 400, 400],
                               Subj="Item 18 - Remove concrete", Contents=remove))  # fmt: skip
    w.add_annotation(0, _annot("/Polygon", Rect=[10, 10, 20, 20], Vertices=[10, 10, 20, 10, 20, 20],
                               Subj="Area Measurement", Contents="Landscape 50 sf"))  # fmt: skip
    for x in (300, 340):
        w.add_annotation(1, _annot("/Circle", Rect=[x, 400, x + 10, 410], Subj="50 Detectable warning surface"))
    w.add_annotation(1, _annot("/Text", Rect=[0, 0, 10, 10], Contents="a sticky note"))  # skipped
    with open(path, "wb") as f:
        w.write(f)
    return path


# --------------------------------------------------------------------------- pieces


def test_item_numbers_and_measurements():
    assert split_item_no("18 REMOVE CONCRETE") == ("18", "REMOVE CONCRETE")
    assert split_item_no("Item 18 - Remove concrete")[0] == "18"
    assert split_item_no("18. Remove")[0] == "18" and split_item_no("18A curb")[0] == "18A"
    assert split_item_no("18.5 sf")[0] is None and split_item_no("Remove concrete")[0] is None
    assert measurement("245.3 sf") == (245.3, "SF")
    assert measurement("Area: 1,204.5 LF") == (1204.5, "LF")
    assert measurement("12 ea") == (12.0, "EA")
    assert measurement("3' 6\"") == (3.5, "LF")


def test_sheet_header_and_rows(tmp_path):
    sr = read_sheet(estimator_xlsx(tmp_path / "t.xlsx"))
    assert sr.sheet == "Takeoff 3-11" and sr.header_row == 3
    assert [r.qty for r in sr.rows] == [1200, 100, 300, 6, 50, 116]  # subtotal, blank and the price column skipped
    csv = tmp_path / "t.csv"
    csv.write_text("Item,Desc,Units,Quantity\n18.,Remove concrete,SY,10\nTOTAL,,,10\n")
    rows = read_sheet(csv).rows
    assert len(rows) == 1 and rows[0].item_no == "18." and rows[0].unit == "SY"
    m = Matcher(SCOPE).match(rows[0].text, rows[0].unit, rows[0].item_no, rows[0].description)
    assert (m.item, m.method) == ("i03", "item_no")


def test_matching_rules(tmp_path):
    m = Matcher(SCOPE)
    assert m.match("Remove concrete", "SY").method == "description"
    f = m.match("Detectable warning surfaces", "EA")
    assert (f.item, f.method) == ("i04", "fuzzy") and f.confidence >= 0.85
    amb = m.match("PCC pavement 9 inch", "SY")
    assert amb.item is None and "close" in amb.note and {c[0] for c in amb.candidates[:2]} == {"i05", "i06"}
    assert m.match("Detectable warning surfaces", "LF").item is None  # unit does not fit
    assert m.match("4 INCH SIDEWALK", "SF").item is None  # 4 is no item number; no description fits
    mp = tmp_path / "map.csv"
    mp.write_text("source_text,item_id\nSaw cut,extra\nPCC PAVEMENT 9 INCH,60\n")
    m2 = Matcher(SCOPE, load_mapping(mp, SCOPE))
    assert m2.match("saw  cut").item == "extra" and m2.match("PCC pavement 9 inch").item == "i05"
    mp.write_text("# a comment, with a comma\n#4 rebar @ 12 in,i01\n#5 bar,ignore\n")  # a bar size is not a comment
    assert load_mapping(mp, SCOPE) == {"#4 rebar @ 12 in": "i01", "#5 bar": "ignore"}
    mp.write_text("Saw cut,i99\n")
    with pytest.raises(ValueError):
        load_mapping(mp, SCOPE)


def test_pdf_markups(tmp_path):
    ms = read_markups(marked_pdf(tmp_path / "m.pdf"))
    assert len(ms) == 6  # the sticky note is skipped
    side = next(m for m in ms if m.subject.startswith("41"))
    assert side.shape == "polygon" and (side.qty, side.unit) == (1190.0, "SF")
    assert side.parts[0][0] == (100.0, 92.0)  # unrotated points, y down from the crop box top
    curb = next(m for m in ms if m.shape == "polyline")
    assert curb.subject == "MINOR CONCRETE (CURB AND GUTTER)" and curb.qty == 301.5
    counts = [m for m in ms if m.shape == "point"]
    assert len(counts) == 2 and counts[0].parts[0][0] == (205.0, 437.0)  # MediaBox origin (100, 50)
    assert next(m for m in ms if "Landscape" in m.subject).subject == "Landscape"


# --------------------------------------------------------------------------- cbench intake key


def test_intake_key_pdf_and_excel(bench, capsys):
    xl = estimator_xlsx(bench / "takeoff.xlsx")
    pdf = marked_pdf(bench / "marked.pdf")
    assert main(["intake", "key", "--project", P, "--xlsx", str(xl), "--pdf", str(pdf)]) == 0
    out = capsys.readouterr().out
    assert "need a person" in out and "PDF vs Excel: i03" in out
    k = load_key(bench / "keys" / f"{P}.key.json")
    raw = k.raw
    assert k.status == "annotated"
    assert k.quantities["i01"] == 1200 and k.quantities["i03"] == 900  # Excel wins; SY -> SF
    assert k.quantities["i02"] == 300 and k.quantities["i04"] == 6
    assert raw["bid_quantities"]["i03"] == 100  # the SY row is in the bid unit
    assert "i05" not in k.quantities and "i06" not in k.quantities  # the ambiguous row is held
    # 855 SF vs 900 SF and 2 vs 6 counts; sidewalk 1190 vs 1200 and curb 301.5 vs 300 agree within 2 %
    assert sorted(raw["intake"]["pdf_excel_disagreements"]) == ["i03", "i04"]
    assert {n.item for n in k.instances} == {"i01", "i02", "i03", "i04"}  # Landscape is held
    assert len(k.occurrences) == 2 and all(o.page == 2 for o in k.occurrences)
    assert k.by_page["i03"] == {1: pytest.approx(855.0)}
    page = (bench / "keys" / f"{P}.intake.html").read_text()
    assert page.index("Needs a person") < page.index("Every line, as read")
    assert "Saw cut,extra" in page and "Landscape" in page and "18 Remove concrete" in page
    assert "SIL Open Font License" in page


def test_intake_key_mapping_and_pack_pages(bench):
    xl = estimator_xlsx(bench / "takeoff.xlsx")
    pdf = marked_pdf(bench / "marked.pdf")
    (bench / "keys" / f"{P}.mapping.csv").write_text('Saw cut,ignore\nPCC pavement 9 inch,i05\n"Landscape",extra\n')
    args = ["intake", "key", "--project", P, "--xlsx", str(xl), "--pdf", str(pdf), "--pdf-pages", "pack"]
    assert main(args) == 0
    k = load_key(bench / "keys" / f"{P}.key.json")
    assert k.quantities["i05"] == 450  # 50 SY -> SF, by the person's answer
    assert k.raw["intake"]["needs_person"] == 0
    assert {n.page for n in k.instances} == {3, 5}  # pack pages 1, 2 -> original pages 3, 5
    assert main(args) == 0  # an intake-written key is rewritten on a rerun


def test_intake_key_refuses_annotated(bench):
    (bench / "keys" / f"{P}.key.json").write_text(json.dumps({"project": P, "status": "annotated", "items": []}))
    xl = estimator_xlsx(bench / "takeoff.xlsx")
    assert main(["intake", "key", "--project", P, "--xlsx", str(xl)]) == 2
    assert main(["intake", "key", "--project", P, "--xlsx", str(xl), "--force"]) == 0


def test_scope_sheet_round_trip(bench):
    out = bench / "CN-77_scope.xlsx"
    assert main(["scope-sheet", "--project", P, "--out", str(out)]) == 0
    wb = openpyxl.load_workbook(out)
    ws = wb.worksheets[0]
    assert "Example" in wb.sheetnames
    head = next(r for r in range(1, 12) if ws.cell(r, 1).value == "Item no")
    assert ws.cell(head, 5).value == "Quantity" and ws.cell(head + 1, 1).font.name == "Arial"
    fill = {"41": 1500.0, "18": 222.0, "50": 4}
    for r in range(head + 1, ws.max_row + 1):
        no = ws.cell(r, 1).value
        if no == "70":
            assert ws.cell(r, 4).value == "not measured" and "reinforcing" in ws.cell(r, 7).value
        if no in fill:
            ws.cell(r, 5).value = fill[no]
    wb.save(out)
    assert main(["intake", "key", "--project", P, "--xlsx", str(out)]) == 0
    k = load_key(bench / "keys" / f"{P}.key.json")
    assert k.quantities == {"i01": 1500.0, "i03": 222.0, "i04": 4.0}  # in the measure unit already
    assert k.raw["intake"]["needs_person"] == 0 and k.status == "draft"  # no geometry


# --------------------------------------------------------------------------- cbench intake submission


def test_intake_submission_sheet_holds_unmatched(bench, capsys):
    xl = estimator_xlsx(bench / "takeoff.xlsx")
    assert main(["intake", "submission", str(xl), "--project", P, "--system", "acme", "--run", "1"]) == 0
    assert "WARNING: 2 line(s) need a person (held: not scored)" in capsys.readouterr().out
    sub = json.loads((bench / "submissions/acme/CN-77.run1.json").read_text())
    assert sub["quantities"]["i03"] == 900 and sub["meta"]["units"]["i03"]["delivered"] == "SF"
    assert sub["extras"] == [] and len(sub["meta"]["intake"]["held"]) == 2
    assert (bench / "submissions/acme/CN-77.run1.intake.html").exists()
    args = ["intake", "submission", str(xl), "--project", P, "--system", "acme", "--run", "2", "--unmatched", "extra"]
    assert main(args) == 0
    sub2 = json.loads((bench / "submissions/acme/CN-77.run2.json").read_text())
    assert {x["description"] for x in sub2["extras"]} == {"PCC pavement 9 inch", "Saw cut"}


def test_intake_submission_json(bench):
    strict = {"format": "concrete-bench/0.1", "quantities": {"i01": 10}, "weird": 1}
    (bench / "s.json").write_text(json.dumps(strict))
    assert main(["intake", "submission", "s.json", "--project", P, "--system", "x", "--run", "1"]) == 0
    assert json.loads((bench / "submissions/x/CN-77.run1.json").read_text()) == strict
    loose = [
        {"item": "41 Minor concrete (sidewalk)", "unit": "SF", "quantity": 12},
        {"description": "Remove concrete", "unit": "SY", "quantity": "2"},
    ]
    (bench / "l.json").write_text(json.dumps(loose))
    assert main(["intake", "submission", "l.json", "--project", P, "--system", "x", "--run", "2"]) == 0
    sub = json.loads((bench / "submissions/x/CN-77.run2.json").read_text())
    assert sub["quantities"] == {"i01": 12.0, "i03": 18.0}
    named = {"quantities": {"Remove concrete": 5, "MINOR CONCRETE (SIDEWALK)": 7}}
    (bench / "n.json").write_text(json.dumps(named))
    assert main(["intake", "submission", "n.json", "--project", P, "--system", "x", "--run", "3"]) == 0
    assert json.loads((bench / "submissions/x/CN-77.run3.json").read_text())["quantities"] == {"i03": 5, "i01": 7}


def test_intake_submission_pdf(bench):
    pdf = marked_pdf(bench / "marked.pdf")
    assert main(["intake", "submission", str(pdf), "--project", P, "--system", "y", "--run", "1"]) == 0
    sub = json.loads((bench / "submissions/y/CN-77.run1.json").read_text())
    assert sub["coords"] == "pdf_pt" and sub["quantities"]["i04"] == 2 and sub["quantities"]["i03"] == 855
    assert len(sub["occurrences"]) == 2 and sub["extras"] == []


def test_markups_with_no_subject_can_be_answered(bench):
    w = PdfWriter()
    w.add_blank_page(612, 792)
    w.add_annotation(0, _annot("/Polygon", Rect=[100, 600, 200, 700], Contents="50 sf",
                               Vertices=[100, 700, 200, 700, 200, 600, 100, 600]))  # fmt: skip
    w.write(bench / "n.pdf")
    args = ["intake", "submission", "n.pdf", "--project", P, "--system", "z", "--run", "1"]
    assert main(args) == 0
    sub = json.loads((bench / "submissions/z/CN-77.run1.json").read_text())
    assert sub["quantities"] == {} and sub["meta"]["intake"]["held"][0]["description"] == "(no subject)"
    (bench / "submissions/z/CN-77.mapping.csv").write_text("(no subject),i01\n")
    assert main(args) == 0
    sub = json.loads((bench / "submissions/z/CN-77.run1.json").read_text())
    assert sub["quantities"] == {"i01": 50} and sub["meta"]["intake"]["held"] == []


# --------------------------------------------------------------------------- report labels


def test_report_carries_descriptions(bench):
    (bench / "keys" / f"{P}.key.json").write_text(json.dumps({
        "project": P, "status": "draft", "items": SCOPE, "quantities": {"i01": 100, "i03": 90},
    }))  # fmt: skip
    (bench / "submissions/s").mkdir(parents=True)
    (bench / "submissions/s/CN-77.run1.json").write_text(json.dumps({"quantities": {"i01": 95, "i03": 90}}))
    args = ["score", "--submissions", "submissions/s", "--pack", "full", "--out", "results/s", "--no-bootstrap"]
    assert main(args) == 0
    rep = json.loads((bench / "results/s/report.json").read_text())
    assert rep["projects"][P]["items"]["i01"] == {"item_no": "41", "description": "MINOR CONCRETE (SIDEWALK)"}
    assert "41 Minor concrete (sidewalk)" in (bench / "results/s/report.html").read_text()
    del rep["projects"][P]["items"]  # a report.json from before descriptions were carried
    (bench / "results/s/report.json").write_text(json.dumps(rep))
    assert main(["html", "results/s", "--projects-dir", "nowhere"]) == 0
    old = (bench / "results/s/report.html").read_text()
    assert ">i01</td>" in old and "Minor concrete (sidewalk)" not in old  # falls back to the id
    assert main(["html", "results/s"]) == 0  # filled from projects/*/scope.json
    assert "18 Remove concrete" in (bench / "results/s/report.html").read_text()


def test_number_grouping_western_indian_and_not_a_list():
    from construction_bench.intake.units import measurement

    assert measurement("1,15,687 sf")[0] == 115687 and measurement("174,918 sf")[0] == 174918
    assert measurement("2,3 LF")[0] != 23


def test_intake_loose_json_coordinates_default_to_page_fractions(bench):
    # protects=loose JSON with marks and no "coords" is read in the prompt's default frame, page fractions, or from the
    # values' range, and the intake page says which (scorer 0.6.0, review #6); fails_when=fraction marks are stamped
    # pdf_pt and land in the page's top-left corner.
    from construction_bench.intake import intake_submission

    marks = [{"item": "41", "page": 1, "shape": "polyline", "pts": [[0.1, 0.2], [0.4, 0.2]]}]
    loose = {"quantities": {"Remove concrete": 5}, "instances": marks}
    (bench / "f.json").write_text(json.dumps(loose))
    sub, page = intake_submission(P, bench / "projects", bench / "f.json", "x", 1)
    assert sub["coords"] == "fraction" and "page fractions" in page["read_as"]
    loose["instances"] = [dict(marks[0], pts=[[100, 200], [400, 200]])]
    (bench / "p.json").write_text(json.dumps(loose))
    sub, page = intake_submission(P, bench / "projects", bench / "p.json", "x", 1)
    assert sub["coords"] == "pdf_pt" and "PDF points" in page["read_as"]
    loose["coords"] = "fraction"
    loose["instances"] = marks
    (bench / "g.json").write_text(json.dumps(loose))
    sub, page = intake_submission(P, bench / "projects", bench / "g.json", "x", 1)
    assert sub["coords"] == "fraction" and "as given" in page["read_as"]
