"""Every published number of the latest reports is reproduced from the committed keys and submissions
(scripts/reproduce.py; page sizes from data/MANIFEST.json, so no plan PDF is needed)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not (ROOT / "benchmarks/concrete/keys").exists(), reason="keys not present")
def test_latest_reports_reproduce(capsys):
    spec = importlib.util.spec_from_file_location("reproduce", ROOT / "scripts" / "reproduce.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rc = mod.main()
    out = capsys.readouterr().out
    assert rc == 0, out
    import json

    latest = json.loads((ROOT / "benchmarks/LATEST.json").read_text())["trades"]
    assert out.count("MATCH") == sum(len(t["systems"]) for t in latest) and "DIFFER" not in out
