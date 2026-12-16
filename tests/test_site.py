"""scripts/build_site.py: the leaderboard page builds from benchmarks/LATEST.json with one column per published
system; a system that was not run on a trade shows a dash there."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_site_builds_with_a_column_per_system_and_every_trade():
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    html = mod.build()
    latest = json.loads((ROOT / "benchmarks/LATEST.json").read_text())["trades"]
    labels = list(dict.fromkeys(lab for tr in latest for lab in tr["systems"]))
    assert labels[:2] == ["PlumcotAI", "Claude web"] and html.count('<th class="sys">') == len(labels)
    assert all(f'<th class="sys">{lab}</th>' in html for lab in labels)
    not_run = sum(1 for tr in latest for lab in labels if lab not in tr["systems"])
    assert html.count("not run on this trade") >= not_run  # a dash and this line, never a made-up 0
    for trade in ("Concrete", "Utilities", "Flooring", "Exterior Glazing", "Drywall"):
        assert f">{trade}</a>" in html
    for tr in json.loads((ROOT / "benchmarks/LATEST.json").read_text())["trades"]:  # every headline cell
        for system in tr["systems"].values():
            rep = ROOT / "benchmarks" / tr["bench"] / "reports" / tr["report"] / system / "report.json"
            v = json.loads(rep.read_text())["summary"]["pooled"]["overall"]["value"]
            assert f"{100 * v:.1f}%" in html
    assert "run_id" not in html and "/" + "Users/" not in html
