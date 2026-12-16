"""The mistakes people make on the command line end in one plain message (exit 2), never a traceback or a silent 0."""

import json

import pytest
from pypdf import PdfWriter

from construction_bench.bench import root
from construction_bench.cli import main

FL1 = root() / "benchmarks/flooring/projects/FL-01"


def intake(tmp_path, file, project="FL-01", bench="flooring", system="me", run="1"):
    return main(["--bench", bench, "intake", "submission", str(file), "--project", project, "--system", system,
                 "--run", run, "--submissions", str(tmp_path / "subs")])  # fmt: skip


@pytest.fixture
def reply(tmp_path):
    f = tmp_path / "reply.json"
    f.write_text(json.dumps({"format": "concrete-bench/0.1", "project": "FL-01", "quantities": {"i01": 5}}))
    return f


def refused(capsys, tmp_path, rc, *words):
    out = capsys.readouterr().out
    assert rc == 2 and out.startswith("error: "), out
    for w in words:
        assert w in out
    assert not list((tmp_path / "subs").rglob("*.json"))  # nothing is saved


def test_project_of_another_trade_names_the_trade(tmp_path, reply, capsys):
    rc = intake(tmp_path, reply, bench="drywall")
    refused(capsys, tmp_path, rc, "FL-01 is a flooring project. Use: --bench flooring")


def test_unknown_project_lists_the_projects(tmp_path, reply, capsys):
    refused(capsys, tmp_path, intake(tmp_path, reply, project="FL-99"), "no project FL-99 in flooring", "FL-01, FL-02")


def test_project_id_in_any_case(tmp_path, reply):
    assert intake(tmp_path, reply, project="fl-01") == 0
    assert [p.name for p in (tmp_path / "subs/me").glob("*.json")] == ["FL-01.run1.json"]


def test_missing_folder_and_wrong_kind_of_file(tmp_path, capsys):
    refused(capsys, tmp_path, intake(tmp_path, tmp_path / "nope.json"), "There is no file at")
    refused(capsys, tmp_path, intake(tmp_path, tmp_path), "is a folder")
    (tmp_path / "a.docx").write_text("x")
    refused(capsys, tmp_path, intake(tmp_path, tmp_path / "a.docx"), "a.docx can't be read")


@pytest.mark.parametrize("name", ["bad.pdf", "bad.xlsx"])
def test_damaged_file(tmp_path, capsys, name):
    (tmp_path / name).write_text("junk")
    refused(capsys, tmp_path, intake(tmp_path, tmp_path / name), f"{name} could not be opened")


def test_a_file_with_no_takeoff_is_not_saved_as_a_zero(tmp_path, capsys):
    refused(capsys, tmp_path, intake(tmp_path, FL1 / "scope.json"), "no takeoff in scope.json", "the AI made for you")
    (tmp_path / "chat.json").write_text("Here is your takeoff")
    refused(capsys, tmp_path, intake(tmp_path, tmp_path / "chat.json"), "no takeoff in chat.json")
    w = PdfWriter()
    w.add_blank_page(612, 792)
    w.write(tmp_path / "plans.pdf")
    refused(capsys, tmp_path, intake(tmp_path, tmp_path / "plans.pdf"), "It has no markups")


def test_json_of_another_project(tmp_path, reply, capsys):
    rc = intake(tmp_path, reply, project="FL-02")
    refused(capsys, tmp_path, rc, "says it is for FL-01, not FL-02. Use: --project FL-01")
    loose = {"project": "FL-01", "items": [{"item_no": "1", "description": "CPT1", "quantity": 500}]}
    reply.write_text(json.dumps(loose))
    refused(capsys, tmp_path, intake(tmp_path, reply, project="FL-02"), "Use: --project FL-01")
    assert intake(tmp_path, reply) == 0


def test_locked_pdf(tmp_path, capsys):
    w = PdfWriter()
    w.add_blank_page(612, 792)
    w.encrypt("secret", algorithm="RC4-128")
    w.write(tmp_path / "locked.pdf")
    refused(capsys, tmp_path, intake(tmp_path, tmp_path / "locked.pdf"), "locked.pdf is locked. Save a copy")


def test_a_json_with_the_projects_title_is_taken(tmp_path):
    f = tmp_path / "titled.json"
    f.write_text(json.dumps({"format": "concrete-bench/0.1", "project": "Washington High", "quantities": {"i01": 5}}))
    assert intake(tmp_path, f) == 0


def test_a_system_that_found_nothing_is_still_taken(tmp_path):
    f = tmp_path / "none.json"
    f.write_text(json.dumps({"format": "concrete-bench/0.1", "project": "FL-01", "quantities": {"i01": None}}))
    assert intake(tmp_path, f) == 0


def test_system_name_and_run(tmp_path, reply, capsys):
    refused(capsys, tmp_path, intake(tmp_path, reply, system="../me"), "--system name")
    refused(capsys, tmp_path, intake(tmp_path, reply, run="0"), "--run starts at 1")


def test_score_unknown_name(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("construction_bench.register.ensure", lambda: True)
    assert main(["--bench", "flooring", "score", "--submissions", "nobody-here", "--pack", "full"]) == 2
    assert "error: There is no takeoff saved as 'nobody-here' in flooring." in capsys.readouterr().out
    assert main(["--bench", "flooring", "score", "--submissions", str(tmp_path), "--pack", "full"]) == 2
    assert "FL-01.run1.json" in capsys.readouterr().out


def test_typed_wrong(capsys):
    for args, said in (
        (["--bench", "floring", "score"], "'floring' is not a trade. Did you mean flooring?"),
        (["score", "--submissions", "x"], "--pack is missing."),
    ):
        with pytest.raises(SystemExit) as e:
            main(args)
        assert e.value.code == 2 and said in capsys.readouterr().err
