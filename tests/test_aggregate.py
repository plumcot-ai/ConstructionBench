import pytest

from construction_bench.aggregate import bootstrap, compare, pooled, project_metrics, resamples
from construction_bench.common import Stats, TaskResult


def res(tp, gold, pred=None):
    s = Stats()
    s.add("t4.tp", tp), s.add("t4.gold", gold), s.add("t4.pred", gold if pred is None else pred)
    return {"T4": TaskResult("T4", "scored", s)}


def test_runs_mean_and_spread():
    runs = {1: res(1, 2), 2: res(2, 2), 3: res(0, 2)}
    r = project_metrics(runs, "T4")["recall"]
    assert r["mean"] == pytest.approx(0.5) and r["min"] == 0.0 and r["max"] == 1.0 and r["n_runs"] == 3


def test_pooled_is_micro():
    results = {"A": {1: res(1, 2)}, "B": {1: res(3, 4)}}
    assert pooled(results, ["A", "B"], "T4")["recall"]["mean"] == pytest.approx(4 / 6)


def test_no_gold_projects_are_left_out():
    results = {"A": {1: res(1, 2)}, "B": {1: {"T4": TaskResult("T4", "no_gold")}}}
    assert pooled(results, ["A", "B"], "T4")["recall"]["mean"] == 0.5


def test_bootstrap_is_deterministic_and_brackets():
    results = {p: {1: res(t, 10)} for p, t in zip("ABCDEFGH", [2, 4, 5, 6, 7, 8, 9, 3], strict=True)}
    projects = sorted(results)
    ci1 = bootstrap(results, projects, "T4")["recall"]
    ci2 = bootstrap(results, projects, "T4")["recall"]
    assert ci1 == ci2
    point = pooled(results, projects, "T4")["recall"]["mean"]
    assert ci1[0] < point < ci1[1]
    assert (resamples(8) == resamples(8)).all() and resamples(8).shape == (2000, 8)


def test_paired_comparison():
    a = {p: {1: res(8, 10)} for p in "ABCDE"}
    same = compare(a, a, list("ABCDE"), "T4")["metrics"]["recall"]
    assert same["diff"] == 0 and not same["significant"]
    b = {p: {1: res(t, 10)} for p, t in zip("ABCDE", [3, 4, 5, 4, 3], strict=True)}
    better = compare(a, b, list("ABCDE"), "T4")["metrics"]["recall"]
    assert better["diff"] == pytest.approx(0.8 - 19 / 50) and better["significant"]


# --------------------------------------------------------------------------- overall score

from construction_bench.common import Stats as _S  # noqa: E402
from construction_bench.common import TaskResult as _TR  # noqa: E402
from construction_bench.overall import block, summarize, summary_from_report  # noqa: E402
from construction_bench.tasks import TASKS as _TASKS  # noqa: E402


def _run(**counts_by_task):
    """One run: tasks not given are no_gold; given ones carry the counts."""
    out = {t: _TR(t, "no_gold") for t in _TASKS}
    for t, (counts, lists) in counts_by_task.items():
        out[t] = _TR(t, "scored", _S(dict(counts), {k: list(v) for k, v in lists.items()}))
    return out


def _t7_t8(s_vals, w10, answered, scoped, extras):
    t7 = ({"t7.n": len(s_vals), "t7.w10": w10}, {"t7.s": [(v, 1) for v in s_vals], "t7.abs": [(0.2, 1)]})
    t8 = ({"t8.answered": answered, "t8.answered_pos": answered, "t8.scoped": scoped, "t8.extras": extras,
           "t8.projects": 1}, {})  # fmt: skip
    return {"T7": t7, "T8": t8}


def test_headlines_and_overall_exclude_no_gold():
    res = {"A": {1: _run(**_t7_t8([1.0, 0.5], 1, 2, 4, 1))}, "B": {1: _run(**_t7_t8([0.0], 0, 1, 2, 0))}}
    b = block(res, ["A", "B"])
    t7, t8 = b["tasks"]["T7"], b["tasks"]["T8"]
    assert t7["value"] == pytest.approx(0.5)  # items pooled: (1 + 0.5 + 0) / 3
    assert t7["line"].startswith("1 of 3 measured items within 10%")
    assert t8["value"] == pytest.approx(3 / 6 * (1 - 1 / 6))  # answered x (1 - distinct extras / scored), pooled
    assert t8["line"] == "3 of 6 items answered, 1 extra"
    assert b["tasks"]["T1"]["status"] == "no_gold"
    ov = b["overall"]
    assert ov["tasks_scored"] == 2 and ov["value"] == pytest.approx(
        (3 * 0.5 + 2 * (3 / 6 * 5 / 6)) / 5
    )  # weighted: T7 3, T8 2
    assert ov["ci"] is None  # fewer than 6 projects: no range


def test_t8_headline_floors_at_zero_and_runs_average():
    res = {"A": {1: _run(**_t7_t8([1.0], 1, 1, 2, 5)), 2: _run(**_t7_t8([0.0], 0, 2, 2, 0))}}
    t8 = block(res, ["A"])["tasks"]["T8"]
    assert t8["value"] == pytest.approx((0 + 1) / 2)
    assert t8["counts"]["x"] == 1.5 and t8["line"].startswith("1.5 of 2 items answered")


def test_overall_range_needs_six_projects_and_per_project():
    res = {p: {1: _run(**_t7_t8([v], 1, 1, 1, 0))} for p, v in (("A", 1.0), ("B", 0.5), ("C", 0.0))}
    s = summarize(res, ["A", "B", "C"])
    assert s["pooled"]["overall"]["ci"] is None  # 3 projects: too few distinct resamples for an interval
    vals = (("A", 1.0), ("B", 0.5), ("C", 0.0), ("D", 1.0), ("E", 0.5), ("F", 0.0))
    res = {p: {1: _run(**_t7_t8([v], 1, 1, 1, 0))} for p, v in vals}
    s = summarize(res, [p for p, _ in vals])
    lo, hi = s["pooled"]["overall"]["ci"]
    assert 0 <= lo <= s["pooled"]["overall"]["value"] <= hi <= 1
    assert s["projects"]["A"]["overall"]["value"] == pytest.approx(1.0)
    assert s["projects"]["C"]["tasks"]["T7"]["value"] == 0.0


def test_summary_from_report_without_scores():
    rep = {
        "pooled": {"projects": ["A"], "tasks": {
            "T7": {"status": "scored", "metrics": {"item_score": {"mean": 0.4}}},
            "T8": {"status": "scored", "metrics": {"coverage": {"mean": 0.5}, "extras": {"mean": 1.0}}},
            "T1": {"status": "no_gold"}}},
        "projects": {"A": {"tasks": {}, "scored_items": ["i1", "i2"], "no_measured_gold": ["i3", "i4"]}},
    }  # fmt: skip
    s = summary_from_report(rep)
    assert s["pooled"]["tasks"]["T8"]["value"] == pytest.approx(0.5 * (1 - 1 / 4))
    assert s["pooled"]["overall"]["tasks_scored"] == 2 and s["counts"] is False
