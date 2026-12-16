"""scripts/fetch_data.py: files are placed only when size and SHA-256 match the manifest (no network)."""

import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fetch_data", ROOT / "scripts" / "fetch_data.py")
fd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fd)


def _manifest(entries):
    return {"format": fd.FORMAT, "release": "v1.0", "url": fd.URL, "files": entries}


def _entry(project, file, asset, data):
    return {
        "project": project,
        "file": file,
        "asset": asset,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def test_place_from_a_local_folder_checks_sha(tmp_path):
    bench, src = tmp_path / "benchmarks" / "x", tmp_path / "assets"
    src.mkdir(parents=True)
    good, bad = b"%PDF-1.7 good", b"%PDF-1.7 bad"
    (src / "x__P-1__plans.pdf").write_bytes(good)
    (src / "x__P-2__plans.pdf").write_bytes(bad)
    m = _manifest(
        [
            _entry("P-1", "plans.pdf", "x__P-1__plans.pdf", good),
            _entry("P-1", "plans_brief.pdf", "x__P-1__plans.pdf", good),
            _entry("P-2", "plans.pdf", "x__P-2__plans.pdf", b"%PDF-1.7 expected"),
        ]
    )
    problems = fd.place(bench, m, verify=False, source=src, leak_check=False)
    assert (bench / "data/P-1/plans.pdf").read_bytes() == good
    assert (bench / "data/P-1/plans_brief.pdf").read_bytes() == good
    assert not (bench / "data/P-2/plans.pdf").exists()
    assert problems == ["x__P-2__plans.pdf: size or SHA-256 differs from the manifest; not placed"]


def test_verify_reports_a_changed_file(tmp_path, monkeypatch):
    monkeypatch.setattr(fd, "ROOT", tmp_path)
    bench = tmp_path / "benchmarks" / "x"
    (bench / "data/P-1").mkdir(parents=True)
    (bench / "data/P-1/plans.pdf").write_bytes(b"changed")
    m = _manifest([_entry("P-1", "plans.pdf", "a", b"original")])
    assert fd.place(bench, m, verify=True, source=None, leak_check=False) == [
        "benchmarks/x/data/P-1/plans.pdf: size or SHA-256 differs"
    ]


def test_committed_manifests_are_well_formed():
    for f in sorted(ROOT.glob("benchmarks/*/data/MANIFEST.json")):
        m = json.loads(f.read_text())
        assert m["format"] == fd.FORMAT and m["files"]
        for e in m["files"]:
            assert len(e["sha256"]) == 64 and e["bytes"] > 0 and e["pages"] == len(e["page_geoms"])
            assert e["asset"].endswith(".pdf") and "/" not in e["asset"]


def test_verify_fails_a_pdf_with_hidden_markups_unless_known(tmp_path, monkeypatch):
    from pypdf import PdfWriter

    monkeypatch.setattr("construction_bench.pdfclean.AUTHORS", ("Estimator1",))

    monkeypatch.setattr(fd, "ROOT", tmp_path)
    bench = tmp_path / "benchmarks" / "x"
    (bench / "data/P-1").mkdir(parents=True)
    w = PdfWriter()
    w.add_blank_page(100, 100)
    w.add_metadata({"/Author": "Estimator1"})
    pdf = bench / "data/P-1/plans.pdf"
    w.write(pdf)
    e = _entry("P-1", "plans.pdf", "a", pdf.read_bytes())
    problems = fd.place(bench, _manifest([e]), verify=True, source=None)
    assert len(problems) == 1 and "hidden markups" in problems[0]
    e["known_annotations"] = "as received; decision open"
    assert fd.place(bench, _manifest([e]), verify=True, source=None) == []
