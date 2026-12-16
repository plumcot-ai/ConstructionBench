"""HTML results pages: one per system (`report.html`) and one comparing systems (`results/index.html`).

A fixed template, written by `cbench score`, `cbench html` and `cbench compare-page`; nothing is edited by hand. Top
down: the overall score, the eight task scores with their raw counts, the projects, then collapsed detail. Every
number comes from `report.json` and its `summary` (`overall.py`). A page is one self-contained file: the brand tokens,
the Newsreader font (base64 @font-face) and the PlumcotAI mark (inline SVG) are embedded, so it works offline and as an
e-mail attachment. Light and dark follow the viewer's `prefers-color-scheme` or an explicit `data-theme`.
"""

from __future__ import annotations

import base64
import json
import re
from datetime import date
from functools import cache
from html import escape
from pathlib import Path

from .bench import Bench, by_name
from .bytrade import SMALL_ITEMS
from .leaderboard import CATEGORIES, column_tasks, entry_from_report, matrix_columns, org_of
from .overall import HEADLINES, attach_summary
from .report import item_text
from .tasks import TASKS

BRAND = Path(__file__).parent / "brand"
NEWSREADER = ("Newsreader", "Newsreader-Variable.woff2", "200 800")
FRAGMENT_MONO = ("Fragment Mono", "FragmentMono-Regular.woff2", "400")


def e(x: object) -> str:
    return escape(str(x), quote=True)


# --------------------------------------------------------------------------- brand shell


@cache
def _css_brand(fonts: tuple[tuple[str, str, str], ...] = (NEWSREADER,)) -> str:
    """The PlumcotAI tokens with the given fonts embedded. Light is the bare :root; the Night values apply both under
    `prefers-color-scheme: dark` (unless data-theme="light") and under :root[data-theme="dark"] (in tokens.css)."""
    tokens = (BRAND / "tokens.css").read_text()
    tokens = re.sub(r"@font-face\s*\{.*?\}", "", tokens, flags=re.S)  # fonts are embedded below
    night = re.search(r':root\[data-theme="dark"\]\s*\{(.*?)\}', tokens, flags=re.S)
    faces = []
    for family, file, weight in fonts:
        b64 = base64.b64encode((BRAND / "fonts" / file).read_bytes()).decode()
        faces.append(
            f'@font-face {{ font-family: "{family}"; src: url(data:font/woff2;base64,{b64}) format("woff2"); '
            f"font-weight: {weight}; font-style: normal; font-display: swap; }}"
        )
    dark = (
        f'@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{{night.group(1)}}} }}'
        if night
        else ""
    )
    return "\n".join([*faces, tokens, dark])


@cache
def logo_svg() -> str:
    """The PlumcotAI mark, inline; its two fills follow the theme (ink and signal)."""
    svg = (BRAND / "logos" / "plumcot-mark.svg").read_text()
    svg = re.sub(r'\s(xmlns|width|height)="[^"]*"', "", svg, count=3)
    svg = svg.replace('fill="#0b0c10"', 'class="mk-ink"').replace('fill="#660033"', 'class="mk-sig"')
    return svg.replace("<svg", '<svg class="logo" role="img" aria-label="PlumcotAI"', 1)


def font_notice(fonts: tuple[tuple[str, str, str], ...] = (NEWSREADER,)) -> str:
    who = {
        "Newsreader": "Newsreader (Copyright 2020 The Newsreader Project Authors)",
        "Fragment Mono": "Fragment Mono (Copyright 2022 The Fragment-Mono Project Authors)",
    }
    names = " and ".join(who[f[0]] for f in fonts)
    return f"<!-- Fonts: {names}, SIL Open Font License 1.1, https://openfontlicense.org -->"


def doc(title: str, body: str, css: str, fonts: tuple[tuple[str, str, str], ...] = (NEWSREADER,)) -> str:
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="color-scheme" content="light dark">\n'
        f"<title>{e(title)}</title>\n{font_notice(fonts)}\n<style>\n{_css_brand(fonts)}\n{css}\n</style>\n</head>\n"
        f'<body>\n<div class="wrap">\n{body}\n</div>\n</body>\n</html>\n'
    )


CSS = """
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; background: var(--ground); color: var(--ink); font: 400 16px/24px var(--font-serif);
  font-variant-numeric: tabular-nums lining-nums; }
.wrap { max-width: 880px; margin: 0 auto; padding: 48px 24px 64px; }
.mk-ink { fill: var(--ink); } .mk-sig { fill: var(--signal); }
a { color: inherit; text-decoration-color: var(--line-strong); text-underline-offset: 3px; }
a:hover { text-decoration-color: var(--ink); }
a:focus-visible, summary:focus-visible { outline: none; box-shadow: var(--focus-ring); border-radius: 2px; }
p { margin: 0; }
.muted { color: var(--ink-3); }

header.top { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px 32px;
  flex-wrap: wrap; padding-bottom: 24px; border-bottom: 1px solid var(--line); }
.brand { display: flex; align-items: center; gap: 12px; font: 500 18px/24px var(--font-serif); }
.logo { width: 32px; height: 32px; flex: none; }
.who { text-align: right; min-width: 0; }
.who h1 { font: 500 20px/28px var(--font-serif); margin: 0; overflow-wrap: anywhere; }
.who p { font-size: 14px; line-height: 20px; color: var(--ink-3); }

h2 { font: 500 18px/24px var(--font-serif); margin: 0 0 16px; }
section { margin-top: 48px; }

.big { font-size: 112px; line-height: 1; font-weight: 300; letter-spacing: -0.03em; margin: 0 0 4px; }
.big .u { font-size: 0.5em; letter-spacing: 0; margin-left: 4px; color: var(--ink-2); }
.overall .sub { margin-top: 12px; color: var(--ink-2); }

svg.scale { display: block; width: 100%; overflow: visible; }
svg.scale .trk { fill: var(--line); }
svg.scale .fil { fill: var(--signal); }
svg.scale .tk { stroke: var(--line-control); stroke-width: 1; fill: none; }

ol.tasks { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--line); }
ol.tasks li { display: grid; grid-template-columns: 7rem 3.5rem minmax(120px, 13rem) minmax(0, 1fr);
  grid-template-areas: "name pct bar line"; column-gap: 20px; align-items: center; padding: 14px 0;
  border-bottom: 1px solid var(--line); }
.t-name { grid-area: name; font-weight: 500; }
.t-name .w { display: block; font-size: 12px; line-height: 16px; font-weight: 400; color: var(--ink-3); }
.t-pct { grid-area: pct; text-align: right; font-size: 18px; }
.t-bar { grid-area: bar; }
.t-line { grid-area: line; color: var(--ink-2); font-size: 15px; line-height: 22px; }
ol.tasks li.ng .t-name { color: var(--ink-3); font-weight: 400; }
ol.tasks li.ng .t-none { grid-column: pct / line-end; color: var(--ink-3); font-size: 15px; }

.tw { overflow-x: auto; max-width: 100%; }
table { border-collapse: collapse; width: 100%; font-size: 15px; line-height: 22px; }
th { text-align: left; font-weight: 500; color: var(--ink-2); padding: 8px 16px 8px 0; vertical-align: bottom;
  border-bottom: 1px solid var(--line-strong); white-space: nowrap; }
td { padding: 10px 16px 10px 0; vertical-align: top; border-bottom: 1px solid var(--line); color: var(--ink-2); }
th:last-child, td:last-child { padding-right: 0; }
td.n, th.n { text-align: right; white-space: nowrap; }
td.first { color: var(--ink); }
.nw { white-space: nowrap; }
.small { font-size: 13px; line-height: 18px; color: var(--ink-3); }

details { border-top: 1px solid var(--line); }
details:last-of-type { border-bottom: 1px solid var(--line); }
section.more { margin-top: 64px; }
summary { cursor: pointer; padding: 14px 0; font-weight: 500; list-style-position: inside; }
details > .in { padding: 4px 0 24px; }
details h3 { font: 500 16px/24px var(--font-serif); margin: 20px 0 8px; }
details h3:first-child { margin-top: 0; }
details p.cap { font-size: 14px; line-height: 20px; color: var(--ink-3); margin-bottom: 12px; }
ul.notes { margin: 0; padding-left: 20px; color: var(--ink-2); font-size: 15px; }
ul.notes li + li { margin-top: 6px; }

table.cmp { min-width: 560px; }
table.cmp th.sys { min-width: 150px; white-space: normal; overflow-wrap: anywhere; }
table.cmp td { padding-top: 14px; padding-bottom: 14px; }
table.cmp td.first { font-weight: 500; white-space: nowrap; }
table.cmp .v { font-size: 18px; color: var(--ink-2); }
table.cmp .v.best { color: var(--ink); font-weight: 600; }
table.cmp .c-bar { margin: 8px 0 6px; max-width: 160px; }
table.cmp .ln { font-size: 13px; line-height: 18px; color: var(--ink-3); }
table.cmp th.sys a, table.cmp th.sys { color: var(--ink-2); }
table.cmp th.sys.hi, table.cmp th.sys.hi a { color: var(--signal); }
table.cmp th .lab { display: block; font-size: 13px; line-height: 18px; color: var(--signal); font-weight: 500; }
table.cmp th .small { display: block; font-weight: 400; }
table.cmp tr.cat td { border-top: 1px solid var(--line-strong); }
table.cmp tr.cat td.first { font-size: 17px; }
table.cmp tr.cat .v { font-size: 24px; line-height: 28px; font-weight: 300; }
table.cmp tr.cat .v.best { font-weight: 500; }
table.cmp tr.sub td.first { padding-left: 16px; font-weight: 400; color: var(--ink-2); }
table.items { min-width: 600px; }
.bytrade .trade { margin-top: 32px; }
.bytrade h3 { font: 500 17px/24px var(--font-serif); margin: 0 0 8px; }
.bytrade .t-ov { display: grid; grid-template-columns: 6rem minmax(120px, 20rem); column-gap: 20px;
  align-items: end; }
.bytrade .mid { font-size: 44px; line-height: 1; font-weight: 300; letter-spacing: -0.02em; }
.bytrade .mid .u { font-size: 0.5em; margin-left: 2px; color: var(--ink-2); }
.bytrade .sub { margin: 8px 0 12px; color: var(--ink-2); font-size: 15px; line-height: 22px; }
.bytrade p.lead { margin: 0 0 12px; }
.bytrade .ttoc { font-size: 14px; line-height: 22px; color: var(--ink-3); margin-bottom: 8px; }
.tag { display: inline-block; font: 500 11px/16px var(--font-serif); letter-spacing: 0.02em; color: var(--signal);
  border: 1px solid currentColor; border-radius: 3px; padding: 0 5px; vertical-align: 2px; }
table.cmp.trades td.first .small { display: block; font-weight: 400; white-space: normal; max-width: 16rem; }
p.after { margin-top: 12px; font-size: 14px; line-height: 20px; color: var(--ink-3); }

footer { margin-top: 48px; font-size: 12px; line-height: 18px; color: var(--ink-3); overflow-wrap: anywhere; }
footer p + p { margin-top: 2px; }

@media (max-width: 640px) {
  .wrap { padding: 32px 16px 48px; }
  .who { text-align: left; }
  .big { font-size: 88px; }
  ol.tasks li { grid-template-columns: minmax(0, 1fr) auto; grid-template-areas: "name pct" "bar bar" "line line";
    row-gap: 8px; }
  ol.tasks li.ng { grid-template-areas: "name nk"; }
  ol.tasks li.ng .t-none { grid-column: auto; grid-area: nk; text-align: right; }
  .t-bar { padding-top: 2px; }
}
"""


# --------------------------------------------------------------------------- pieces


def pct(v: float | None) -> str:
    return "–" if v is None else f"{100 * v:.0f}%"


def scale_bar(v: float | None, size: str = "md") -> str:
    """The score drawn as an engineer's scale: a thin track, a tick every 10 % (taller at 50 %), the filled share in
    the signal colour."""
    h, band, short, tall = {"lg": (22, 5, 5, 11), "md": (14, 4, 3, 7), "sm": (12, 3, 3, 6)}[size]
    w = 0.0 if v is None else max(0.0, min(1.0, v)) * 100
    base = h - band
    ticks = " ".join(f"M{x} {base - (tall if x == 50 else short)}V{base}" for x in range(0, 101, 10))
    return (
        f'<svg class="scale" viewBox="0 0 100 {h}" height="{h}" preserveAspectRatio="none" aria-hidden="true">'
        f'<rect class="trk" x="0" y="{base}" width="100" height="{band}"/>'
        f'<rect class="fil" x="0" y="{base}" width="{w:.2f}" height="{band}"/>'
        f'<path class="tk" vector-effect="non-scaling-stroke" d="{ticks}"/></svg>'
    )


def _when(generated: str) -> str:
    try:
        d = date.fromisoformat(generated)
    except ValueError:
        return generated
    return f"{d:%B} {d.day}, {d.year}"


def run_line(rep: dict) -> str:
    """The models and the run dates a report's `run_info` records (from the submissions' meta): "<model>; run
    <date>", "" when the runs carried neither."""
    info = rep.get("run_info") or {}
    models, dates = info.get("models") or [], info.get("dates") or []
    when = ""
    if dates:
        when = f"run {_when(dates[0])}" if len(dates) == 1 else f"runs {_when(dates[0])} to {_when(dates[-1])}"
    return "; ".join(x for x in (", ".join(models), when) if x)


def _short(iso: str) -> str:
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{d:%b} {d.day}, {d.year}"


def _ids_text(ids: list[str]) -> str:
    """CN-03, CN-04, ..., CN-09 -> "CN-03 to CN-09" when they run consecutively."""
    m = [re.fullmatch(r"(.*?)(\d+)", i) for i in ids]
    if len(ids) > 2 and all(m):
        nums = [int(x.group(2)) for x in m]
        if len({x.group(1) for x in m}) == 1 and nums == list(range(nums[0], nums[0] + len(nums))):
            return f"{ids[0]} to {ids[-1]}"
    return ", ".join(ids)


def key_status(rep: dict) -> str:
    st = sorted({p["key_status"] for p in rep["projects"].values()})
    if not st:
        return "No answer key"
    words = {"draft": "draft", "annotated": "final", "final": "final"}
    names = sorted({words.get(s, s) for s in st})
    return (" and ".join(names) + (" answer key" if len(names) == 1 else " answer keys")).capitalize()


def _footer(canary: str, version: str, bench: Bench) -> str:
    return f"<footer><p>{e(bench.canary_line(canary))}</p><p>Generated by {e(bench.cli)} {e(version)}</p></footer>"


def _header(title: str, lines: list[str], bench: Bench) -> str:
    ps = "".join(f"<p>{e(x)}</p>" for x in lines if x)
    return (
        f'<header class="top"><div class="brand">{logo_svg()}<span>{e(bench.name)}</span></div>'
        f'<div class="who"><h1>{e(title)}</h1>{ps}</div></header>'
    )


def _table(head: list[str], rows: list[str], numeric_from: int = 1, cls: str = "") -> str:
    th = "".join(f"<th{' class=n' if i >= numeric_from else ''}>{h}</th>" for i, h in enumerate(head))
    c = f' class="{cls}"' if cls else ""
    return f'<div class="tw"><table{c}><thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def _details(title: str, inner: str, open_: bool = False) -> str:
    return f"<details{' open' if open_ else ''}><summary>{e(title)}</summary><div class=in>{inner}</div></details>"


def _summary(rep: dict) -> dict:
    return rep.get("summary") or attach_summary(rep, None)["summary"]


def _range_text(ci: list[float] | None) -> str:
    return f" 95% range {pct(ci[0])} to {pct(ci[1])}." if ci else ""


# --------------------------------------------------------------------------- one system


def _overall(ov: dict) -> str:
    v = ov["value"]
    num = "–" if v is None else f'{100 * v:.0f}<span class="u">%</span>'
    sub = f"{ov['tasks_scored']} of {ov['tasks_total']} tasks scored." + _range_text(ov.get("ci"))
    return (
        f'<section class="overall"><h2>Overall score</h2><p class="big">{num}</p>{scale_bar(v, "lg")}'
        f'<p class="sub">{e(sub)}</p></section>'
    )


def _tasks(tasks: dict, bench: Bench) -> str:
    return f"<section><h2>Tasks</h2>{_task_list(tasks, bench)}</section>"


def _task_list(tasks: dict, bench: Bench) -> str:
    rows = []
    for t in TASKS:
        h = tasks[t]
        if h["status"] != "scored":  # a task without an answer key is simply not shown
            continue
        w = f'<span class="w">weight {h["weight"]:g}</span>' if h.get("weight") else ""
        rows.append(
            f'<li><span class="t-name">{e(h["name"])}{w}</span><span class="t-pct">{pct(h["value"])}</span>'
            f'<span class="t-bar">{scale_bar(h["value"])}</span><span class="t-line">{e(h.get("line", ""))}</span></li>'
        )
    return f'<ol class="tasks">{"".join(rows)}</ol>'


def _projects(rep: dict, summ: dict, bench: Bench) -> str:
    per = summ["projects"]
    if not per:
        return ""
    scored = [t for t in TASKS if any(b["tasks"][t]["status"] == "scored" for b in per.values())]
    head = ["Project", "Overall", *[e(HEADLINES[t].name) for t in scored]]
    rows = []
    for p, b in per.items():
        tag = ""
        cells = "".join(
            f"<td class=n>{pct(b['tasks'][t].get('value')) if b['tasks'][t]['status'] == 'scored' else '–'}</td>"
            for t in scored
        )
        rows.append(f'<tr><td class="first">{e(p)}{tag}</td><td class=n>{pct(b["overall"]["value"])}</td>{cells}</tr>')
    return f"<section><h2>Projects</h2>{_table(head, rows)}</section>"


def _trade_groups(rep: dict) -> dict:
    """The report's trade groups (scorer 0.3.3: every task per trade); {} for a report without them or with only the
    older T7/T8 roll-up."""
    return (rep.get("by_trade") or {}).get("groups") or {}


def _counts(d: dict) -> str:
    n, k = d["items"], len(d["projects"])
    return f"{n} {'item' if n == 1 else 'items'} on {k} {'project' if k == 1 else 'projects'}"


SMALL = '<span class="tag">small sample</span>'


def _by_trade(rep: dict, bench: Bench) -> str:
    """One sub-benchmark per trade group: its overall, its task list and its projects, as the overall's."""
    groups = _trade_groups(rep)
    if not groups:
        return ""
    parts = [f'<p class="after lead">{e(rep["by_trade"].get("note", ""))}</p>']
    toc = []
    for i, (g, d) in enumerate(groups.items()):
        ov = d["pooled"]["overall"]
        v = ov["value"]
        num = "–" if v is None else f'{100 * v:.0f}<span class="u">%</span>'
        small = SMALL if d["small_sample"] else ""
        trades = "; ".join(d["trades"]) or g
        sub = f"{_counts(d)}. {ov['tasks_scored']} of {ov['tasks_total']} tasks scored. Estimator's trades: {trades}."
        per = d.get("per_project") or {}
        proj = ""
        if per:
            cols = [t for t in TASKS if any(b["tasks"][t]["status"] == "scored" for b in per.values())]
            head = ["Project", "Overall", *[e(HEADLINES[t].name) for t in cols]]
            rows = []
            for p, b in per.items():
                cells = "".join(
                    f"<td class=n>{pct(b['tasks'][t].get('value')) if b['tasks'][t]['status'] == 'scored' else '–'}"
                    "</td>"
                    for t in cols
                )
                rows.append(f'<tr><td class="first">{e(p)}</td><td class=n>{pct(b["overall"]["value"])}</td>'
                            f"{cells}</tr>")  # fmt: skip
            proj = _details(f"{g} per project", _table(head, rows))
        tid = f"trade-{i + 1}"
        toc.append(f'<a href="#{tid}">{e(g)}</a> {pct(v)}')
        parts.append(
            f'<div class="trade" id="{tid}"><h3>{e(g)} {small}</h3>'
            f'<div class="t-ov"><p class="mid">{num}</p>{scale_bar(v, "md")}</div><p class="sub">{e(sub)}</p>'
            f"{_task_list(d['pooled']['tasks'], bench)}{proj}</div>"
        )
    parts.insert(0, f'<p class="ttoc">{" · ".join(toc)}</p>')
    return f'<section class="bytrade"><h2>By trade</h2>{"".join(parts)}</section>'


def _cmp_by_trade(reps: list[dict], names: dict[str, str] | None = None) -> str:
    """Per trade group a block of rows, one column per system (by its name, when named): the trade's overall, then its
    task scores."""
    groups: list[str] = []
    for r in reps:
        groups += [g for g in _trade_groups(r) if g not in groups]
    if not groups:
        return ""
    head = "<th>Trade</th>" + "".join(
        f'<th class="sys">{e((names or {}).get(r["system"], r["system"]))}</th>' for r in reps
    )
    rows = []
    for g in groups:
        ds = [_trade_groups(r).get(g) for r in reps]
        ov = []
        for d in ds:
            if d is None:
                ov.append({})
                continue
            o = d["pooled"]["overall"]
            ov.append({"status": "scored", "value": o["value"],
                       "line": f"{_counts(d)}; {o['tasks_scored']} of {len(TASKS)} tasks scored"})  # fmt: skip
        best = best_of([h.get("value") for h in ov])
        small = SMALL if any(d and d["small_sample"] for d in ds) else ""
        names = sorted({t for d in ds if d for t in d["trades"]})
        lab = f'{e(g)} {small}<span class="small">{e("; ".join(names))}</span>'
        cells = "".join(_mx_cell(h, i in best, cat=True) for i, h in enumerate(ov))
        rows.append(f'<tr class="cat"><td class="first">{lab}</td>{cells}</tr>')
        for t in TASKS:
            hs = [(d["pooled"]["tasks"][t] if d else {}) for d in ds]
            vals = [h.get("value") if h.get("status") == "scored" else None for h in hs]
            if all(v is None for v in vals):
                continue
            best = best_of(vals)
            cells = "".join(_mx_cell(h, i in best) for i, h in enumerate(hs))
            rows.append(f'<tr class="sub"><td class="first">{e(HEADLINES[t].name)}</td>{cells}</tr>')
    table = (
        f'<div class="tw"><table class="cmp trades"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody>'
        "</table></div>"
    )
    note = next((r["by_trade"].get("note") for r in reps if _trade_groups(r)), "")
    cap = f"Bold: best in the row. Small sample: fewer than {SMALL_ITEMS} scored items. {note}"
    return f'<section><h2>By trade</h2>{table}<p class="after">{e(cap)}</p></section>'


def _qty(v: float | None) -> str:
    if v is None:
        return "–"
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.4g}"


def _err(p: float | None, g: float) -> str:
    if p is None or not g:
        return "–"
    x = 100 * (p - g) / g
    return f"{'+' if x >= 0 else '−'}{abs(x):,.0f}%"


def _item_rows(ent: dict, part: str = "t7_items") -> list[str]:
    rows = []
    for item, d in (ent.get(part) or {}).items():
        preds = [p for p in d["pred"] if p is not None]
        p = sum(preds) / len(preds) if preds else None
        s = sum(d["s"]) / len(d["s"]) if d["s"] else None
        sub = ""
        if len(d["pred"]) > 1:
            sub = '<span class="small"><br>runs: ' + e(", ".join(_qty(x) for x in d["pred"])) + "</span>"
        rows.append(
            f'<tr><td class="first">{e(item_text(ent, item))}</td><td>{e(d["unit"])}</td>'
            f"<td class=n>{_qty(d['gold'])}</td><td class=n>{'No answer' if p is None else _qty(p)}{sub}</td>"
            f"<td class=n>{_err(p, d['gold'])}</td><td class=n>{pct(s)}</td></tr>"
        )
    return rows


def _items(rep: dict) -> str:
    parts = []
    multi = any(len(ent["runs"]) > 1 for ent in rep["projects"].values())
    for p, ent in rep["projects"].items():
        rows = _item_rows(ent)
        if not rows:
            continue
        head = ["Item", "Unit", "Answer key", "Predicted", "Error", "Score"]
        parts.append(f"<h3>{e(p)}</h3>" + _table(head, rows, numeric_from=2, cls="items"))
    if not parts:
        return ""
    cap = (
        "Measured quantities (lengths and areas) in the unit measured on the plans. Score 100% is exact; 0% is off by "
        "half or double, or no answer. Counts (EA) are not in this score: counting is scored under Symbols."
    )
    if multi:
        cap += " With several runs: the mean prediction, its error, and the mean score."
    return _details("Item by item", f'<p class="cap">{e(cap)}</p>' + "".join(parts))


def missing_text(missing: list[str], pool: list[str]) -> str:
    """A project with a key and no submission: scored 0 and pooled since scorer 0.6.0 (left out before)."""
    if all(p in pool for p in missing):
        return f"No submission for {_ids_text(missing)}: scored 0 on every task and counted."
    return f"No submission for {_ids_text(missing)}; not counted."


def _notes(rep: dict, summ: dict, bench: Bench) -> list[str]:
    out = []
    pool = rep["pooled"]["projects"]
    if rep["missing_projects"]:
        out.append(missing_text(rep["missing_projects"], pool))
    out += list(rep.get("notes_extra") or [])
    if 0 < len(pool) < 5:
        out.append(f"Only {len(pool)} project{'s' if len(pool) != 1 else ''} scored: expect the scores to move as "
                   "projects are added.")  # fmt: skip
    if any(p["key_status"] == "draft" for p in rep["projects"].values()):
        out.append("Draft answer key: only quantities and scope have an answer key so far.")
    if rep.get("pack") == "brief":
        out.append("Brief pack: the system saw only the plan pages chosen for takeoff, not the full set.")
    for p, ent in rep["projects"].items():
        scored = set(ent.get("scored_items") or [])  # a mismatch on an item with no measured gold changes nothing
        um = sorted({i for v in (ent.get("unit_mismatch") or {}).values() for i in v if not scored or i in scored})
        if um:
            names = "; ".join(item_text(ent, i) for i in um)
            out.append(f"{p}: {len(um)} quantit{'ies' if len(um) != 1 else 'y'} given in a unit that does not convert "
                       f"to the measured unit, counted as no answer ({names}).")  # fmt: skip
        nmg = ent.get("no_measured_gold") or []
        if nmg:
            out.append(f"{p}: {len(nmg)} item{'s' if len(nmg) != 1 else ''} not traced in the answer key yet, not "
                       "scored.")  # fmt: skip
        if ent.get("lump_sum_not_scored"):
            n = len(ent["lump_sum_not_scored"])
            out.append(f"{p}: {n} lump-sum item{'s' if n != 1 else ''}, not scored.")
    runs = sorted({len(ent["runs"]) for ent in rep["projects"].values()})
    if runs and max(runs) > 1:
        out.append(f"{max(runs)} runs per project: scores and counts are the mean per run.")
    if summ.get("counts") is False:
        out.append("Counts are not shown: this report.json has no scores.json beside it.")
    return out


def _money(v: float | None) -> str:
    return "Not recorded" if v is None else f"${v:,.2f}"


def _duration(s: float | None) -> str:
    if s is None:
        return "Not recorded"
    return f"{s:,.0f} s" if s < 90 else f"{s / 60:,.1f} min"


def _ops(rep: dict, bench: Bench) -> str:
    """Run cost and time; left out where the benchmark's settings say so (`show_ops`: UtilitiesBench)."""
    d = rep["pooled"]["tasks"].get("ops") or {}
    if not bench.show_ops or d.get("status") != "scored":
        return ""
    m = {k: (v or {}).get("mean") for k, v in (d.get("metrics") or {}).items()}
    rows = [
        ("Cost per run", _money(m.get("cost_usd"))),
        ("Time per run", _duration(m.get("seconds"))),
        ("Replies read", pct(m.get("parsed"))),
        ("Invalid entries per run", "–" if m.get("invalid") is None else f"{m['invalid']:.1f}"),
    ]
    trs = [f'<tr><td class="first">{e(k)}</td><td class=n>{e(v)}</td></tr>' for k, v in rows]
    return _details("Run cost and time", _table(["", "Mean per run"], trs))


def _mx_cell(h: dict, best: bool, cat: bool = False) -> str:
    if h.get("status") != "scored" or h.get("value") is None:
        return '<td><span class="ln">–</span></td>'
    v = h["value"]
    bar = f'<div class="c-bar">{scale_bar(v, "sm")}</div>' if cat else ""
    num = f'<div class="v{" best" if best else ""}">{pct(v)}</div>'
    return f'<td>{num}{bar}<div class="ln">{e(h.get("line", ""))}</div></td>'


def _mx_head(x: dict, labels: list[str], tested: str | None, link_prefix: str) -> str:
    if x.get("label"):  # a named column (the published compare page): its name only, linked to its report
        href = e(link_prefix + (x.get("dir") or x["system"])) + "/report.html"
        return f'<th class="sys"><a href="{href}">{e(x["label"])}</a></th>'
    name = e(x["system"])
    if x["system"] != tested:
        name = f'<a href="{e(link_prefix + (x.get("dir") or x["system"]))}/report.html">{name}</a>'
    lab = "".join(f'<span class="lab">{e(t)}</span>' for t in labels)
    when = f", scored {_short(x['scored_at'])}" if x.get("scored_at") and tested is None else ""
    meta = f'<span class="small">{e(x.get("pack", ""))} pack{e(when)}</span>'
    return f'<th class="sys{" hi" if labels else ""}">{name}{lab}{meta}</th>'


def matrix(entries: list[dict], tested: str | None, link_prefix: str, plain: bool = False) -> str:
    """The benchmark matrix: columns from `leaderboard.matrix_columns` (`plain`: the entries as given, no labels), one
    block of rows per category (the category's overall, then its task scores), the raw count under each score, the best
    in each row in bold."""
    cols = [(x, []) for x in entries] if plain else matrix_columns(entries, tested)
    head = "<th>Category</th>" + "".join(_mx_head(x, labs, tested, link_prefix) for x, labs in cols)
    rows = []
    for cat, label in CATEGORIES.items():
        cs = [x.get("categories", {}).get(cat) or {} for x, _ in cols]
        ov = [{"status": "scored", "value": c.get("overall"),
               "line": f"{c.get('tasks_scored', 0)} of {len(TASKS)} tasks scored"} for c in cs]  # fmt: skip
        best = best_of([h["value"] for h in ov])
        cells = "".join(_mx_cell(h, i in best, cat=True) for i, h in enumerate(ov))
        rows.append(f'<tr class="cat"><td class="first">{e(label)}</td>{cells}</tr>')
        tasks = [column_tasks(x, cat) for x, _ in cols]
        for t in TASKS:
            hs = [ts[t] for ts in tasks]
            vals = [h.get("value") if h.get("status") == "scored" else None for h in hs]
            if all(v is None for v in vals):  # no answer key for this task: the row is left out
                continue
            best = best_of(vals)
            cells = "".join(_mx_cell(h, i in best) for i, h in enumerate(hs))
            rows.append(f'<tr class="sub"><td class="first">{e(HEADLINES[t].name)}</td>{cells}</tr>')
    table = (
        f'<div class="tw"><table class="cmp"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
    )
    after = ["Bold: best in the row. System names open their full report."]
    if len({x.get("pack") for x, _ in cols}) > 1:
        after.append("Brief vs full plan pack: not strictly comparable.")
    return f'{table}<p class="after">{e(" ".join(after))}</p>'


def _history(rep: dict, generated: str, history: list[dict] | None) -> str:
    """The tested system in the matrix of every system on record (results/leaderboard.json)."""
    others = [x for x in history or [] if x["system"] != rep["system"]]
    if not others:
        return ""
    me = entry_from_report(rep, generated)
    known = {x["system"]: x for x in history or []}
    if not rep.get("org") and rep["system"] in known:
        me["org"] = org_of(known[rep["system"]])
    return f"<section><h2>Every system on record</h2>{matrix([me, *others], rep['system'], '../')}</section>"


def render_report(rep: dict, generated: str, history: list[dict] | None = None) -> str:
    bench = by_name(rep.get("benchmark"))
    summ = _summary(rep)
    pool = rep["pooled"]["projects"]
    lines = [
        f"{len(pool)} project{'s' if len(pool) != 1 else ''}: {_ids_text(pool)}" if pool else "No project scored",
        f"Model: {run_line(rep)}" if run_line(rep) else "",
        key_status(rep),
        _when(generated),
    ]
    b = [_header(rep["system"], lines, bench), _overall(summ["pooled"]["overall"]),
         _tasks(summ["pooled"]["tasks"], bench)]  # fmt: skip
    b.append(_projects(rep, summ, bench))
    b.append(_by_trade(rep, bench))
    b.append(_history(rep, generated, history))
    notes = _notes(rep, summ, bench)
    more = [_items(rep), _details("Notes", "<ul class=notes>" + "".join(f"<li>{e(n)}</li>" for n in notes) + "</ul>")
            if notes else "", _ops(rep, bench)]  # fmt: skip
    b.append(f'<section class="more">{"".join(more)}</section>')
    b.append(_footer(rep["canary"], rep["scorer_version"], bench))
    return doc(f"{rep['system']} on {bench.name}", "\n".join(b), CSS)


# --------------------------------------------------------------------------- several systems


def best_of(vals: list[float | None]) -> set[int]:
    """Indices of the best (highest) value(s) as shown (whole percent); empty with fewer than two values or a tie of
    all."""
    xs = [(i, round(100 * v)) for i, v in enumerate(vals) if v is not None]
    if len(xs) < 2 or len({k for _, k in xs}) == 1:
        return set()
    top = max(k for _, k in xs)
    return {i for i, k in xs if k == top}


def _cmp_notes(reps: list[dict]) -> list[str]:
    out = []
    packs: dict[str, list[str]] = {}
    for r in reps:
        packs.setdefault(r["pack"], []).append(r["system"])
    if len(packs) > 1:
        brief = ", ".join(packs.get("brief", []))
        out.append(f"Mixed packs: {brief} saw only the pages chosen for takeoff (brief pack), the others the full plan "
                   "set. Sheet scores do not compare across packs.")  # fmt: skip
    pools = {tuple(r["pooled"]["projects"]) for r in reps}
    if len(pools) == 1:
        pool = list(next(iter(pools)))
        if pool:
            out.append(f"Every system is scored on {_ids_text(pool)}.")
    else:
        out.append("Systems are scored on different projects: " + "; ".join(
            f"{r['system']} on {_ids_text(r['pooled']['projects']) or 'none'}" for r in reps) + ".")  # fmt: skip
    missing = sorted({p for r in reps for p in r["missing_projects"]})
    if missing:
        out.append(missing_text(missing, sorted({p for r in reps for p in r["pooled"]["projects"]})))
    n = max((len(r["pooled"]["projects"]) for r in reps), default=0)
    if 0 < n < 5:
        out.append(f"Only {n} project{'s' if n != 1 else ''} scored: expect the scores to move as projects are added.")
    if any(p["key_status"] == "draft" for r in reps for p in r["projects"].values()):
        out.append("Draft answer key: only quantities and scope have an answer key so far.")
    multi = [r["system"] for r in reps if any(len(ent["runs"]) > 1 for ent in r["projects"].values())]
    if multi:
        out.append(f"Several runs per project for {', '.join(multi)}: scores and counts are the mean per run.")
    out.append(reps[0]["summary"]["rule"] if reps and reps[0].get("summary") else "")
    # the notes given when each system was scored (an input caveat of a run), each once
    out += list(dict.fromkeys(n for r in reps for n in r.get("notes_extra") or []))
    return [x for x in out if x]


def render_compare(
    reps: list[dict], generated: str, history: list[dict] | None = None, names: dict[str, str] | None = None
) -> str:
    """Every system in one matrix, best overall first; the best on record and PlumcotAI's best labelled. `history`
    (results/leaderboard.json) supplies each system's scoring date and organisation. With `names` ({system: label},
    the published page: 2026-12-09): the systems in the order given, each column its label only."""
    version = reps[0]["scorer_version"] if reps else "0.1.0"
    bench = by_name(reps[0].get("benchmark") if reps else None)
    known = {x["system"]: x for x in history or []}
    entries = []
    for r in reps:
        _summary(r)
        k = known.get(r["system"], {})
        x = entry_from_report(r, k.get("scored_at", ""))
        if not r.get("org") and k:
            x["org"] = org_of(k)
        if names:
            x["label"] = names[r["system"]]
        entries.append(x)
    keys = sorted({key_status(r) for r in reps})
    lines = [f"{len(reps)} system{'s' if len(reps) != 1 else ''}", keys[0] if len(keys) == 1 else "Mixed answer keys",
             _when(generated)]  # fmt: skip
    lines[1:1] = [f"{(names or {}).get(r['system'], r['system'])}: {run_line(r)}" for r in reps if run_line(r)]
    title = "Results" if names else "Every system"
    b = [_header("Results", lines, bench),
         f"<section><h2>{title}</h2>{matrix(entries, None, '', plain=bool(names))}</section>"]  # fmt: skip
    b.append(_cmp_by_trade(reps, names))
    notes = _cmp_notes(reps)
    if notes:
        ul = "<ul class=notes>" + "".join(f"<li>{e(n)}</li>" for n in notes) + "</ul>"
        b.append(f'<section class="more">{_details("Notes", ul)}</section>')
    b.append(_footer(reps[0]["canary"] if reps else "", version, bench))
    return doc(f"{bench.name} results", "\n".join(b), CSS)


# --------------------------------------------------------------------------- loading


def fill_item_labels(rep: dict, projects_dir: Path) -> dict:
    """Item numbers and descriptions from projects/<p>/scope.json for a report.json written before reports carried
    them, so `cbench html` and `compare-page` re-render old results without rescoring."""
    for p, ent in rep.get("projects", {}).items():
        if ent.get("items"):
            continue
        f = Path(projects_dir) / p / "scope.json"
        if f.exists():
            scope = json.loads(f.read_text())
            ent["items"] = {
                str(i["id"]): {"item_no": str(i.get("item_no", "")), "description": i.get("description", "")}
                for i in scope.get("items", [])
            }
    return rep


def load_reports(results: Path) -> list[dict]:
    """Every `<results>/<system>/report.json`, in directory-name order, with its summary recomputed from the
    `scores.json` beside it and the directory name kept (for the links)."""
    out = []
    for f in sorted(Path(results).glob("*/report.json")):
        rep = attach_summary(json.loads(f.read_text()), f.parent)
        rep["_dir"] = f.parent.name
        out.append(rep)
    return out
