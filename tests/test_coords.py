import numpy as np
import pypdfium2 as pdfium
import pytest

from construction_bench.coords import PageGeom, page_geoms, resolve
from construction_bench.schema import parse_text


def test_page_geoms_read_unrotated_size_and_rotation(rotated_pdf):
    gs = page_geoms(rotated_pdf)
    assert [(g.w, g.h, g.rotation) for g in gs] == [(200, 100, r) for r in (0, 90, 180, 270)]
    assert gs[1].displayed == (100, 200) and gs[0].displayed == (200, 100)


@pytest.mark.parametrize("rot", [0, 90, 180, 270])
def test_round_trip(rot):
    g = PageGeom(200, 100, rot)
    for x, y in [(0, 0), (10, 5), (199, 99), (37.5, 81.25)]:
        assert g.displayed_to_unrotated(*g.unrotated_to_displayed(x, y)) == pytest.approx((x, y))


def test_rot90_corners():
    g = PageGeom(200, 100, 90)  # clockwise: the displayed top-left is the unrotated bottom-left
    assert g.frac_to_pdf(0, 0) == (0, 100)
    assert g.frac_to_pdf(1, 0) == (0, 0)
    assert g.frac_to_pdf(1, 1) == (200, 0)


@pytest.mark.parametrize("index", [0, 1, 2, 3])
def test_fractions_hit_the_drawn_rect_on_rendered_pages(rotated_pdf, index):
    """The rect drawn at unrotated (10, 5)-(30, 15) is found where the conversion says, on the page as rendered."""
    doc = pdfium.PdfDocument(str(rotated_pdf))
    img = doc[index].render(scale=1).to_numpy()  # the displayed page
    H, W = img.shape[:2]
    ys, xs = np.nonzero(img[:, :, :3].mean(axis=2) < 128)
    fx, fy = (xs.mean() + 0.5) / W, (ys.mean() + 0.5) / H  # dark-pixel centroid as a page fraction
    g = page_geoms(rotated_pdf)[index]
    x, y = g.frac_to_pdf(fx, fy)
    assert (x, y) == pytest.approx((20, 10), abs=1.0)
    box = g.frac_box_to_pdf(((xs.min()) / W, (ys.min()) / H, (xs.max() + 1) / W, (ys.max() + 1) / H))
    assert box == pytest.approx((10, 5, 30, 15), abs=1.0)


def test_resolve_maps_pages_and_drops_pages_outside_the_pack(rotated_pdf):
    gs = page_geoms(rotated_pdf)
    page_map = {1: 7, 2: 9, 3: 12, 4: 20}
    s = parse_text(
        """{"sheets": [{"page": 2, "label": "takeoff"}, {"page": 5, "label": "takeoff"}],
            "instances": [{"item": "i1", "page": 2, "shape": "point", "pts": [[0, 0]]}],
            "by_page": {"i1": {"2": 3, "5": 1}}}"""
    )
    r = resolve(s, page_map, gs)
    assert [(x.page, x.label) for x in r.sheets] == [(9, "takeoff")]
    assert r.instances[0].page == 9 and r.instances[0].pts == [(0, 100)]
    assert r.by_page == {"i1": {9: 3.0}}
    assert len(r.dropped) == 2 and r.resolved


def test_resolve_pdf_pt_keeps_coordinates():
    s = parse_text('{"coords": "pdf_pt", "occurrences": [{"page": 1, "box": [10, 20, 30, 40], "item": "i1"}]}')
    r = resolve(s, {1: 4}, None)
    assert r.occurrences[0].page == 4 and r.occurrences[0].box == (10, 20, 30, 40)
