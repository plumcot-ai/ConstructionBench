"""The one-time email before the first score on a machine.

ConstructionBench is free; the scorer asks for an email (company optional) once per machine, keeps it in
`~/.config/construction-bench/registration.json` and shares the email and the company with PlumcotAI. Nothing else
is ever sent: nothing about the machine, the benchmark or the version, and no plans, submissions or scores. A failed
send never stops a run.

CI and other non-interactive runs give the email in the environment: `CBENCH_EMAIL` (and optionally
`CBENCH_COMPANY`).
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

REGISTER_URL = "https://plumcot.ai/api/public/bench/register"
"""Where the email is sent; `CBENCH_REGISTER_URL` overrides it (for testing)."""
TIMEOUT_S = 5.0

MESSAGE = (
    "ConstructionBench by PlumcotAI is free and open source. To run the scorer, please share your email. No spam. "
    "Your plans, submissions and scores never leave your machine."
)
NEEDS_EMAIL = (
    "ConstructionBench asks for an email once per machine before the first score. This run is not "
    "interactive: set CBENCH_EMAIL (and optionally CBENCH_COMPANY) in the environment and run it again."
)
_TRIED: set[str] = set()  # sign-ups already tried by this process (reproduce.py scores ten times)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def config_dir() -> Path:
    env = os.environ.get("CBENCH_CONFIG_DIR")
    if env:
        return Path(env)
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "construction-bench"


def path() -> Path:
    return config_dir() / "registration.json"


def valid_email(s: str | None) -> bool:
    return bool(s) and len(s) <= 254 and bool(_EMAIL.match(s.strip()))


def load() -> dict | None:
    try:
        d = json.loads(path().read_text())
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and valid_email(d.get("email")) else None


def save(d: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1) + "\n")
    tmp.replace(p)


def _reader(out):
    """Ask on `out`, where the message is, and read the answer from stdin. Not `input()`: it writes its prompt to
    stdout, which a caller may be capturing (scripts/reproduce.py does), and the run then waits on a question nobody
    can see."""

    def read(prompt: str) -> str:
        out.write(prompt)
        out.flush()
        line = sys.stdin.readline()
        if not line:
            raise EOFError
        return line.rstrip("\r\n")

    return read


def ask(inp=None, out=None) -> tuple[str, str | None] | None:
    """The prompt: an email (asked again until it looks like one, three tries) and an optional company."""
    out = out or sys.stderr
    inp = inp or _reader(out)
    print(MESSAGE, file=out)
    try:
        for _ in range(3):
            email = inp("Email: ").strip()
            if valid_email(email):
                company = inp("Company (optional): ").strip()
                return email, company or None
            print("That does not look like an email address (name@company.com).", file=out)
    except (EOFError, KeyboardInterrupt):
        print(file=out)
    return None


def send(d: dict) -> bool:
    """POST the sign-up; True when it was accepted. Never raises."""
    body = {"email": d["email"], "company": d.get("company")}
    req = urllib.request.Request(
        os.environ.get("CBENCH_REGISTER_URL") or REGISTER_URL,
        data=json.dumps(body).encode(),
        method="POST",
        headers={"content-type": "application/json", "user-agent": "construction-bench"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:  # noqa: S310 (fixed https URL or the user's own)
            return 200 <= r.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False


def ensure(*, interactive: bool | None = None, inp=None, out=None) -> bool:
    """Before a score: True when this machine is signed up (or now is), False when no email could be had."""
    out = out or sys.stderr
    d = load()
    if d is None:
        email, company = os.environ.get("CBENCH_EMAIL"), os.environ.get("CBENCH_COMPANY")
        if valid_email(email):
            email, company = email.strip(), (company or "").strip() or None
        else:
            if interactive is None:
                interactive = sys.stdin.isatty()
            got = ask(inp, out) if interactive else None
            if got is None:
                print(NEEDS_EMAIL if not interactive else "No email given; the scorer did not run.", file=out)
                return False
            email, company = got
        d = {
            "email": email,
            "company": company,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "sent": False,
        }
        save(d)
    if not d.get("sent") and d["email"] not in _TRIED:
        _TRIED.add(d["email"])
        if send(d):
            d.update(sent=True, sent_at=datetime.now(UTC).isoformat(timespec="seconds"))
            save(d)
            print(f"Thanks: registered {d['email']} (stored in {path()}).", file=out)
        else:
            print(f"Thanks: {d['email']} saved in {path()}.", file=out)
    return True
