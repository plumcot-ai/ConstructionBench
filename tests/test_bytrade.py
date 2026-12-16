"""The benchmark per trade: every task on one trade group's gold only, pooled as the overall is."""

from __future__ import annotations

import copy

import pytest
from conftest import ctx, key, square, sub, view

from construction_bench.bytrade import by_trade, collect, cut_key, score_trades
from construction_bench.common import f1
from construction_bench.overall import block
from construction_bench.schema import Instance, KeyItem, Sheet
from construction_bench.score import score_resolved

ITEMS = [
    KeyItem("c1", "1", "PCC SIDEWALK", "SF", "Site Concrete (estimator)", "sidewalk", trade_group="Concrete"),
    KeyItem("c2", "2", "CURB", "LF", "Site Concrete (estimator)", "curb", trade_group="Concrete"),
    KeyItem("c3", "3", "DRIVEWAY", "SF", "Site Concrete (estimator)", "other", trade_group="Concrete"),
    KeyItem("s1", "4", "18 IN RCP", "LF", "Storm Drainage (estimator)", "other", trade_group="Storm"),
]


def line(item, page, x0=0, x1=100, y=500) -> Instance:
    return Instance(item, page, "polyline", [(x0, y), (x1, y)])


def two_trade_key():
    """Concrete on pages 1-2 (3 items), Storm on page 3 (1 item); page 4 a reference sheet; 1 pt = 1 ft."""
    return key(
        items=ITEMS,
        sheets=[Sheet(1, "takeoff"), Sheet(2, "takeoff"), Sheet(3, "takeoff"), Sheet(4, "reference")],
        views=[view(page=p) for p in (1, 2, 3, 4)],
        instances=[square(0, 0, 100, "c1", 1), line("c2", 2), square(200, 200, 50, "c3", 1), line("s1", 3)],
        quantities={"c1": 10_000.0, "c2": 100.0, "c3": 2_500.0, "s1": 100.0},
    )


def submission(c2_marked: bool):
    """Every page picked as takeoff; c1 and c3 exact; c2 marked or not; s1 drawn on the wrong page (4); one extra."""
    insts = [square(0, 0, 100, "c1", 1), square(200, 200, 50, "c3", 1), line("s1", 4)]
    if c2_marked:
        insts.append(line("c2", 2))
    return sub(
        sheets=[Sheet(p, "takeoff") for p in (1, 2, 3, 4)],
        views=[view(page=1), view(s=36.0, page=2), view(page=3), view(page=4)],
        instances=insts,
        quantities={"c1": 10_000.0, "c2": 100.0 if c2_marked else 150.0, "c3": 2_500.0, "s1": 100.0, "x9": 5.0},
    )


def test_trade_t1_uses_only_that_trades_sheets():
    k = two_trade_key()
    s = submission(c2_marked=False)
    tr = score_trades(s, ctx(k))
    assert list(tr) == ["Concrete", "Storm"]
    c = tr["Concrete"]["T1"].stats
    # gold takeoff = pages with Concrete gold {1, 2}; predicted takeoff = pages where Concrete is marked {1}
    assert (c.c("t1.tp.takeoff"), c.c("t1.gold.takeoff"), c.c("t1.pred.takeoff")) == (1, 2, 1)
    st = tr["Storm"]["T1"].stats  # Storm gold on page 3, drawn on page 4 (a gold reference sheet): no sheet right
    assert (st.c("t1.tp.takeoff"), st.c("t1.gold.takeoff"), st.c("t1.pred.takeoff")) == (0, 1, 1)
    full = score_resolved(s, ctx(k))["T1"].stats  # the overall: every page picked, 3 of 3 found, 4 picked
    assert (full.c("t1.tp.takeoff"), full.c("t1.gold.takeoff"), full.c("t1.pred.takeoff")) == (3, 3, 4)


def test_trade_t2_t7_t8_on_that_trades_items():
    k = two_trade_key()
    s = submission(c2_marked=False)
    full = score_resolved(s, ctx(k))
    tr = score_trades(s, ctx(k))
    # T2: the views on the trade's gold takeoff sheets (Concrete: pages 1, 2 with page 2 wrong; Storm: page 3)
    assert tr["Concrete"]["T2"].stats.c("t2.gold") == 2 and tr["Concrete"]["T2"].stats.c("t2.correct") == 1
    assert tr["Storm"]["T2"].stats.c("t2.gold") == 1 and tr["Storm"]["T2"].stats.c("t2.correct") == 1
    # T7: exactly the overall's item scores, split by trade
    t7 = full["T7"].details["items"]
    assert set(tr["Concrete"]["T7"].details["items"]) == {"c1", "c2", "c3"}
    assert set(tr["Storm"]["T7"].details["items"]) == {"s1"}
    for g in ("Concrete", "Storm"):
        for i, d in tr[g]["T7"].details["items"].items():
            assert d["s"] == pytest.approx(t7[i]["s"])
    # T8: the overall has the extra x9; the trades have no extras (coverage only)
    assert full["T8"].stats.c("t8.extras") == 1
    assert tr["Concrete"]["T8"].stats.c("t8.extras") == 0 and tr["Storm"]["T8"].stats.c("t8.extras") == 0
    # T5: no symbol gold in either trade
    assert tr["Concrete"]["T5"].status == "no_gold"


def test_trade_scoring_leaves_the_overall_unchanged():
    k = two_trade_key()
    s = submission(c2_marked=False)
    k0, s0 = copy.deepcopy(k), copy.deepcopy(s)
    before = score_resolved(s, ctx(k))
    score_trades(s, ctx(k))
    after = score_resolved(s, ctx(k))
    assert k == k0 and s == s0  # the cut never edits the key or the submission
    assert {t: before[t].stats for t in before} == {t: after[t].stats for t in after}
    assert len(cut_key(k, {"s1"}).instances) == 1 and len(k.instances) == 4


def test_pooled_per_trade_over_projects_and_small_sample():
    k = two_trade_key()
    keys = {"P1": k, "P2": two_trade_key()}
    results, trade_res = {}, {}
    for p, marked in (("P1", False), ("P2", True)):
        s = submission(c2_marked=marked)
        results[p] = {1: score_resolved(s, ctx(keys[p]))}
        collect(trade_res, p, 1, score_trades(s, ctx(keys[p])))
    bt = by_trade(trade_res, keys, ["P1", "P2"])
    g = bt["groups"]
    assert list(g) == ["Concrete", "Storm"]  # more items first
    assert g["Concrete"]["items"] == 6 and g["Concrete"]["projects"] == ["P1", "P2"]
    assert not g["Concrete"]["small_sample"] and g["Storm"]["small_sample"]  # 2 items < 3
    assert g["Concrete"]["trades"] == ["Site Concrete (estimator)"]
    # T1 pooled as the overall pools: counts summed over projects (P1 1/2 from 1, P2 2/2 from 2)
    t1 = g["Concrete"]["pooled"]["tasks"]["T1"]
    assert t1["value"] == pytest.approx(f1(3, 4, 3))
    assert g["Concrete"]["per_project"]["P2"]["tasks"]["T1"]["value"] == pytest.approx(1.0)
    # the overall per trade: the task weights over the tasks with gold, as `block` computes for the whole
    assert g["Storm"]["pooled"] == block(trade_res["Storm"], ["P1", "P2"], ci=False)
    assert by_trade({}, keys, ["P1"]) == {}


def test_a_benchmark_without_sub_trades_is_not_split():
    """Flooring, Drywall and Exterior Glazing (bench.json "sub_trades": false): no "By trade" section."""
    import dataclasses

    from construction_bench.bench import Bench

    k = key([KeyItem("i1", "1", "CPT1", "SF", "flooring", "other", trade_group="Flooring")])
    c = ctx(k)
    one = dataclasses.replace(c, bench=dataclasses.replace(Bench(), sub_trades=False))
    assert score_trades(sub(), one) == {}
    assert set(score_trades(sub(), c)) == {"Flooring"}
