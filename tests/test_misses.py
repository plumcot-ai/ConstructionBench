from conftest import ctx, key, sub, view

from construction_bench import misses
from construction_bench.bench import by_name
from construction_bench.schema import Instance, KeyItem, Occurrence
from construction_bench.score import score_resolved

ITEMS = [KeyItem("i1", "1", "GATE VALVE", "EA", family="valve"), KeyItem("i2", "2", "8in PVC", "LF", family="pipe")]


def _rows():
    k = key(
        items=ITEMS,
        quantities={"i1": 2.0, "i2": 100.0},
        views=[view()],
        occurrences=[Occurrence(1, (0, 0, 10, 10), "i1"), Occurrence(1, (500, 0, 510, 10), "i1")],
        instances=[Instance("i2", 1, "polyline", [(0, 100), (100, 100)])],
    )
    s = sub(
        quantities={"i1": 2.0, "i2": 50.0},
        occurrences=[Occurrence(1, (0, 0, 10, 10), "i1"), Occurrence(1, (2000, 2000, 2010, 2010), "i1")],
        instances=[Instance("i2", 1, "polyline", [(0, 100), (50, 100)])],
    )
    c = ctx(k, bench=by_name("UtilitiesBench"))
    return misses.collect(s, c, score_resolved(s, c))


def test_rows_carry_the_scorers_numbers():
    rows = _rows()
    sym = [r for r in rows if r.cat == "Symbols"]
    assert len(sym) == 1 and sym[0].reason.startswith("1 of 2 estimator symbols matched")
    assert "1 of ours matched none" in sym[0].reason
    assert [g.ring for g in sym[0].gold] == [False, True] and [p.ring for p in sym[0].pred] == [False, True]
    mk = [r for r in rows if r.cat == "Markup" and r.item == "i2"]
    assert len(mk) == 1 and "We cover 55% of the estimator's 100 LF here." in mk[0].reason  # 50 LF + the 5 ft tolerance
    q = [r for r in rows if r.cat == "Measured quantities"]
    assert [r.item for r in q] == ["i2"] and "Ours 50 LF vs the estimator's 100 LF (-50%)" in q[0].reason


def test_crop_overlay_lands_on_the_drawing_at_every_rotation(rotated_pdf, tmp_path, monkeypatch):
    """The overlay's pixel for a shape sits on the rendered rect, for /Rotate 0, 90, 180, 270."""
    arrays = []
    real = misses._png
    monkeypatch.setattr(misses, "_png", lambda a: (arrays.append(a), real(a))[1])
    rows = [
        misses.Row("Scale", "", "", p, "", 1.0, gold=[misses.Shape("box", [(10, 5), (30, 15)])], box=(0, 0, 200, 100))
        for p in (1, 2, 3, 4)
    ]
    misses.render(rows, rotated_pdf, {p: p for p in (1, 2, 3, 4)}, tmp_path / "m", "t")
    for r, a in zip(rows, arrays, strict=True):
        x, y = misses._to_px(r.xf, (20, 10))
        assert a.shape[1] == r.size[0] and a.shape[0] == r.size[1]
        assert a[int(y), int(x)] < 60, (r.page, r.xf["rot"])  # black rect under the overlay point
        x2, y2 = misses._to_px(r.xf, (150, 70))
        assert a[int(y2), int(x2)] > 200  # blank page away from it


def test_page_without_model(tmp_path):
    rows = _rows()
    path = misses.write_page(
        tmp_path, "sys", "UtilitiesBench",
        [{"project": "P", "run": 1, "rows": rows, "dropped": {"Markup": 3}, "sheet_of": lambda p: f"p.{p}",
          "scores": {"Symbols": 50.0}}],
        explained=False,
    )  # fmt: skip
    html = path.read_text()
    assert html.count("<tr><td>") == len(rows) and "3 more markup" in html
    assert misses.FALLBACK["Symbols"][0] in html


# --------------------------------------------------------------------------- N systems against the gold


def _three_way():
    k = key(
        items=ITEMS,
        quantities={"i1": 2.0, "i2": 100.0},
        views=[view()],
        occurrences=[Occurrence(1, (0, 0, 10, 10), "i1"), Occurrence(1, (500, 0, 510, 10), "i1")],
        instances=[Instance("i2", 1, "polyline", [(0, 100), (100, 100)])],
    )
    a = sub(  # right count, half the pipe
        quantities={"i1": 2.0, "i2": 50.0},
        occurrences=[Occurrence(1, (0, 0, 10, 10), "i1"), Occurrence(1, (500, 0, 510, 10), "i1")],
        instances=[
            Instance("i1", 1, "point", [(5, 5)]),
            Instance("i1", 1, "point", [(505, 5)]),
            Instance("i2", 1, "polyline", [(0, 100), (50, 100)]),
        ],
    )
    b = sub(  # no count at all, pipe 5 % long
        quantities={"i2": 105.0},
        instances=[Instance("i2", 1, "polyline", [(0, 100), (105, 100)])],
    )
    c = ctx(k, bench=by_name("UtilitiesBench"))
    return [a, b], c, [score_resolved(a, c), score_resolved(b, c)]


def test_lines_compare_every_system_with_the_gold():
    subs, c, ress = _three_way()
    ls = {ln.item: ln for ln in misses.lines(subs, c, ress)}
    v, p = ls["i1"], ls["i2"]
    assert v.gold == 2.0 and v.preds == [2.0, None] and v.missed == [False, True] and v.closest == [0]
    assert v.errs[0] == 0.0 and v.within == [True, False] and v.miss
    assert p.gold == 100.0 and p.preds == [50.0, 105.0] and p.closest == [1] and p.missed == [False, False]
    assert abs(p.errs[0] + 0.5) < 1e-9 and abs(p.errs[1] - 0.05) < 1e-9 and p.within == [False, True]
    assert len(p.layers) == 3 and [len(x) for x in p.layers] == [1, 1, 1]  # gold, then each system
    assert [len(x) for x in v.layers] == [2, 2, 0]  # gold symbol boxes; system a's points


def test_one_system_still_gives_the_lines():
    subs, c, ress = _three_way()
    ls = misses.lines(subs[:1], c, ress[:1])
    assert all(len(ln.preds) == 1 and len(ln.layers) == 2 for ln in ls)


def test_inline_crops_are_data_uris(rotated_pdf):
    shape = misses.Shape("box", [(10, 5), (30, 15)])
    rows = [misses.Row("Line", "", "", 1, "", 0.0, gold=[shape], box=(0, 0, 200, 100))]
    misses.render(rows, rotated_pdf, {1: 1}, None, "t")
    assert rows[0].img.startswith("data:image/png;base64,") and rows[0].size[0] > 0


def test_multi_page_has_a_toggle_layer_per_system(tmp_path):
    subs, c, ress = _three_way()
    ls = misses.lines(subs, c, ress)
    for ln in ls:  # a stand-in crop so the overlay is drawn (no PDF in this test)
        ln.shot = misses.Row("Line", ln.item, ln.name, 1, "", 0.0, img="data:image/png;base64,", size=(900, 450),
                             xf={"x0": 0, "y0": 0, "cw": 600, "ch": 300, "s": 1.5, "rot": 0})  # fmt: skip
    block = {"overall": {"value": 0.5}, "tasks": {"T7": {"status": "scored", "name": "Quantities", "value": 0.4}}}
    path = misses.write_multi_page(
        tmp_path / "m.html", ["PlumcotAI agent", "Sonnet web"], "UtilitiesBench",
        [{"project": "P", "lines": ls, "sheet_of": lambda p: f"p.{p}", "scores": [0.5, 0.4]}],
        {"pool": ["P"], "pooled": [block, None], "note": "Pooled over P."},
    )  # fmt: skip
    html = path.read_text()
    for i in range(3):  # gold + 2 systems: a checkbox, a panel per line, and the CSS that hides the column / layer
        assert f'data-layer="L{i}"' in html and html.count(f'class="pan P{i}"') == len(ls)
        assert f".hide-L{i}:not(.ov) .pan.P{i}" in html and f".hide-L{i}.ov .shot .L{i}" in html
    assert 'data-layer="L3"' not in html and 'data-layer="tags"' in html and ".hide-tags .shot .tag" in html
    assert 'data-on="ov">Overlay' in html and 'data-on="ov" checked' not in html  # side by side is the default
    assert "localStorage.setItem" in html and "try {" in html and "position: sticky" in html
    assert html.count('class="shotrow"') == len(ls) and ">PlumcotAI agent, <" not in html
    assert '<span class="tagm">Sonnet web</span>' in html  # missed the count line entirely
    assert "50.0%" in html and "40.0%" in html and "Quantities" in html
    assert "<script" in html and "src=" not in html.replace('img src="data:', "")  # one file, nothing fetched


def test_tags_are_unique():
    assert misses._tags(["PlumcotAI agent", "Sonnet web", "Sonnet wide"]) == ["Gold", "PA", "SW", "SW'"]


def _sbs_html(tmp_path, view="sbs"):
    subs, c, ress = _three_way()
    ls = misses.lines(subs, c, ress)
    for ln in ls:
        ln.shot = misses.Row("Line", ln.item, ln.name, 1, "", 0.0, img="data:image/png;base64,QUJD", size=(900, 800),
                             xf={"x0": 0, "y0": 0, "cw": 600, "ch": 533, "s": 1.5, "rot": 0})  # fmt: skip
    path = misses.write_multi_page(
        tmp_path / "m.html", ["PlumcotAI agent", "Sonnet web"], "UtilitiesBench",
        [{"project": "P", "lines": ls, "sheet_of": lambda p: f"p.{p}", "scores": [0.5, 0.4]}],
        {"pool": ["P"], "pooled": [None, None], "note": ""}, view=view,
    )  # fmt: skip
    return ls, path.read_text()


def test_side_by_side_panels_one_layer_each(tmp_path):
    import re

    ls, html = _sbs_html(tmp_path)
    rows = re.findall(r'<div class="pans".*?</figure></div>', html)
    assert len(rows) == len(ls)
    for row in rows:
        figs = re.findall(r'<figure class="pan P(\d)">(.*?)</figure>', row)
        assert [int(i) for i, _ in figs] == [0, 1, 2]  # Gold | PlumcotAI agent | Sonnet web, in the given order
        for i, f in figs:
            assert re.findall(r'class="lay L(\d)"', f) == [i]  # only that layer's marks
            assert f.count('<figcaption class="ph">') == 1 and f.count('<p class="pq') == 1
            assert f.count('<use class="im" href="#im') == 1  # the shared crop, not a copy
        caps = [re.search(r'<figcaption class="ph"><i class="sw"></i>(.*?)</figcaption>', f).group(1) for _, f in figs]
        assert caps == ["Gold (estimator)", "PlumcotAI agent", "Sonnet web"]
    assert html.count("data:image/png;base64,QUJD") == len(ls)  # each crop inlined once, shared by its panels
    pipe = rows[[ln.item for ln in ls].index("i2")]
    qs = re.findall(r'<p class="pq[^"]*">(.*?)</p>', pipe)
    assert qs == ["100 LF", "50 LF · \u221250%", "105 LF · +5%"]
    count = rows[[ln.item for ln in ls].index("i1")]
    assert re.findall(r'<p class="pq[^"]*">(.*?)</p>', count)[2] == "missed"


def test_overlay_view_is_the_switch_default_when_asked(tmp_path):
    _, html = _sbs_html(tmp_path, view="overlay")
    assert 'data-on="ov" checked' in html and ".ov .pan { grid-area: 1 / 1;" in html


def test_crop_aspect_side_by_side_is_about_square():
    tall = misses.Row("Line", "", "", 1, "", 0.0, box=(1000, 500, 1100, 1500))
    wide = misses.Row("Line", "", "", 1, "", 0.0, box=(500, 1000, 2500, 1100))
    for r in (tall, wide):
        for rot in (0, 90):
            x0, y0, x1, y1 = misses._crop_box(r, 5000, 4000, 0.35, 90.0, rot, misses.SBS_ASPECT)
            across, down = (y1 - y0, x1 - x0) if rot == 90 else (x1 - x0, y1 - y0)
            assert 1.0 - 1e-9 <= across / down <= 4 / 3 + 1e-9, (r.box, rot)
    x0, y0, x1, y1 = misses._crop_box(tall, 5000, 4000, 0.35, 90.0, 0, misses.SHOT_ASPECT)
    assert abs((x1 - x0) / (y1 - y0) - 1.6) < 1e-9  # the overlay view keeps its 16:10 widening
    assert misses._crop_box(tall, 5000, 4000) == misses._crop_box(tall, 5000, 4000, aspect=None)  # 2-way: untouched
