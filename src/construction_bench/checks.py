"""Plain messages for the mistakes people make on the command line: each says what is wrong and what to type instead.

A `UserError` is printed by `cli.main` as `error: ...` (exit 2, no traceback). Anything else that goes wrong is a bug
and keeps its traceback."""

from __future__ import annotations

import argparse
import difflib
import re
from pathlib import Path

from .bench import available
from .bench import load as load_bench

READS = (".json", ".pdf", ".xlsx", ".xlsm", ".csv", ".tsv")


class UserError(Exception):
    """A mistake in what was typed or handed in; the message is shown as it is."""


class Parser(argparse.ArgumentParser):
    """argparse with short errors: no usage dump, and the nearest name for a typo."""

    def error(self, message: str):
        if m := re.search(r"argument (\S+): invalid choice: '([^']*)' \(choose from (.*)\)", message):
            arg, got, choices = m[1], m[2], [c.strip(" '") for c in m[3].split(",")]
            near = difflib.get_close_matches(got.lower(), choices, n=1)
            what = "trade" if arg == "--bench" else arg
            message = f"{got!r} is not a {what}" if what == "trade" else f"{got!r} does not work for {arg}"
            message += f". Did you mean {near[0]}?" if near else f". Choose one of: {', '.join(choices)}."
        elif m := re.search(r"the following arguments are required: (.*)", message):
            message = f"{m[1]} is missing."
        self.exit(2, f"error: {message}\nTo see every option: {self.prog} --help\n")


def project_ids(projects_dir: Path) -> list[str]:
    d = Path(projects_dir)
    return sorted(p.parent.name for p in d.glob("*/scope.json")) if d.is_dir() else []


def project(pid: str, projects_dir: Path, trade: str) -> str:
    """The project id as its folder spells it (`fl-01` -> `FL-01`), or a message naming the right trade."""
    ids = project_ids(projects_dir)
    spelled = {i.lower(): i for i in ids}
    if pid.lower() in spelled:
        return spelled[pid.lower()]
    for slug in available():
        folder = load_bench(slug).dir
        if folder and pid.lower() in {i.lower() for i in project_ids(folder / "projects")}:
            raise UserError(f"{pid} is a {slug} project. Use: --bench {slug}")
    if ids:
        raise UserError(f"There is no project {pid} in {trade}. Choose one of: {', '.join(ids)}.")
    raise UserError(f"There is no project {pid}. Add the trade, like: --bench flooring")


def system_name(name: str) -> None:
    """A system's name is a folder's name: it must not lead anywhere else."""
    if not name.strip() or name.startswith(".") or re.search(r"[/\\]", name):
        raise UserError(f"{name!r} does not work as a --system name. Use letters, numbers and dashes, like: my-system")


def file_there(path: Path) -> None:
    if path.is_dir():
        raise UserError(f"{path} is a folder. Give the file inside it.")
    if not path.exists():
        raise UserError(f"There is no file at {path}. Check its name and folder.")


def takeoff_file(path: Path) -> None:
    file_there(path)
    if path.suffix.lower() not in READS:
        raise UserError(f"{path.name} can't be read. Hand in a .json, .pdf, .xlsx or .csv file.")


def unreadable(path: Path) -> UserError:
    return UserError(f"{path.name} could not be opened. It may be damaged or only partly downloaded: get it again.")


def same_project(named: object, pid: str, path: Path) -> None:
    """A JSON that names another of the bench's projects was handed in for the wrong one. Any other text there (an AI
    may write the project's title) is let through: --project says which it is."""
    named = named.strip().upper() if isinstance(named, str) else ""
    folders = [load_bench(slug).dir for slug in available()]
    known = {i.upper() for d in folders if d for i in project_ids(d / "projects")}
    if named in known and named != pid.upper():
        raise UserError(
            f"{path.name} says it is for {named}, not {pid}. Use: --project {named}\n"
            f'If it really is {pid}, change "project" in the file to {pid}.'
        )


def has_takeoff(sub: dict, page: dict, path: Path) -> None:
    """Something to score: a quantity, a mark or a line waiting for a person. A JSON in the bench's own format passes
    (a system may honestly find nothing)."""
    found = any(sub.get(k) for k in ("quantities", "instances", "occurrences"))
    if found or page["lines"] or page["read_as"].startswith("strict"):
        return
    kind = path.suffix.lower()
    if kind == ".json":
        say = "Hand in the JSON the AI made for you, not a file from this repository."
    elif kind == ".pdf":
        say = "It has no markups. Hand in the marked-up PDF, not the plain plans."
    else:
        say = "It needs a row per item, with the item's name and its quantity."
    raise UserError(f"There is no takeoff in {path.name}. {say}")


def system_dir(folder: Path, name: str, trade: str) -> None:
    """`score --submissions NAME`: the folder is there."""
    if folder.is_dir():
        return
    have = sorted(p.name for p in folder.parent.iterdir() if p.is_dir()) if folder.parent.is_dir() else []
    msg = f"There is no takeoff saved as {name!r} in {trade}."
    if have:
        msg += f" Saved names: {', '.join(have)}."
    raise UserError(f"{msg}\nBring a takeoff in first: cbench --bench {trade} intake submission --help")
