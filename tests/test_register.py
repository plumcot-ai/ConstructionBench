"""register.py: the one-time email before the first score, with the network mocked."""

import json

import pytest

from construction_bench import register
from construction_bench.cli import main


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """A machine that has never signed up, and a record of what would be sent."""
    monkeypatch.setattr(register, "_TRIED", set())
    monkeypatch.setenv("CBENCH_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.delenv("CBENCH_REGISTER_URL")
    sent: list[dict] = []
    state = {"up": True}

    class Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout):
        if not state["up"]:
            raise register.urllib.error.URLError("offline")
        sent.append({"url": req.full_url, "body": json.loads(req.data), "headers": dict(req.header_items())})
        return Resp()

    monkeypatch.setattr(register.urllib.request, "urlopen", fake_urlopen)
    return tmp_path / "cfg" / "registration.json", sent, state


def answers(*xs):
    it = iter(xs)
    return lambda prompt: next(it)


def test_first_run_asks_once_stores_and_sends_only_the_sign_up(fresh, capsys):
    stored, sent, _ = fresh
    assert register.ensure(interactive=True, inp=answers("ana@builder.example", "Builder Co"))
    assert register.MESSAGE in capsys.readouterr().err
    d = json.loads(stored.read_text())
    assert d["email"] == "ana@builder.example" and d["company"] == "Builder Co" and d["sent"]
    [s] = sent
    assert s["url"] == register.REGISTER_URL
    # only the email and the company leave the machine: nothing about the machine, the trade or the version
    assert s["body"] == {"email": "ana@builder.example", "company": "Builder Co"}
    assert s["headers"].get("User-agent") == "construction-bench"
    assert set(d) == {"email", "company", "created_at", "sent", "sent_at"}
    # the second run neither asks nor sends
    assert register.ensure(interactive=True, inp=answers())
    assert len(sent) == 1


def test_the_prompts_show_even_when_the_scorer_output_is_captured(fresh, monkeypatch, capsys):
    """scripts/reproduce.py captures the scorer's stdout: the prompts go where the message goes (stderr), so a person
    sees "Email: " and "Company (optional): " and never waits on a question they cannot see."""
    import contextlib
    import io

    stored, _, _ = fresh
    monkeypatch.setattr(register.sys, "stdin", io.StringIO("ana@builder.example\nBuilder Co\n"))
    hidden = io.StringIO()
    with contextlib.redirect_stdout(hidden):
        assert register.ensure(interactive=True)
    err = capsys.readouterr().err
    assert "Email: " in err and "Company (optional): " in err and hidden.getvalue() == ""
    assert err.index(register.MESSAGE) < err.index("Email: ") < err.index("Company (optional): ") < err.index("Thanks")
    d = json.loads(stored.read_text())
    assert d["email"] == "ana@builder.example" and d["company"] == "Builder Co"


def test_a_bad_email_is_asked_again_and_company_is_optional(fresh):
    stored, sent, _ = fresh
    assert register.ensure(interactive=True, inp=answers("nope", "ana@builder.example", ""))
    assert json.loads(stored.read_text())["company"] is None and sent[0]["body"]["company"] is None


def test_no_email_no_score(fresh, capsys):
    stored, sent, _ = fresh
    assert not register.ensure(interactive=True, inp=answers("x", "y", "z"))
    assert not stored.exists() and sent == []
    assert not register.ensure(interactive=False)
    assert "CBENCH_EMAIL" in capsys.readouterr().err


def test_end_of_input_is_no_email_not_a_crash(fresh):
    def eof(prompt):
        raise EOFError

    assert not register.ensure(interactive=True, inp=eof)


def test_ci_gives_the_email_in_the_environment(fresh, monkeypatch):
    stored, sent, _ = fresh
    monkeypatch.setenv("CBENCH_EMAIL", "ci@builder.example")
    monkeypatch.setenv("CBENCH_COMPANY", "Builder Co")
    assert register.ensure(interactive=False)
    assert sent[0]["body"]["email"] == "ci@builder.example" and sent[0]["body"]["company"] == "Builder Co"


def test_offline_still_scores_and_retries_next_time(fresh, capsys):
    stored, sent, state = fresh
    state["up"] = False
    assert register.ensure(interactive=True, inp=answers("ana@builder.example", ""))
    assert not json.loads(stored.read_text())["sent"] and sent == []
    assert "saved in" in capsys.readouterr().err
    assert register.ensure(interactive=True, inp=answers())  # same process: not tried twice
    assert "saved in" not in capsys.readouterr().err
    state["up"] = True
    register._TRIED.clear()  # the next run (a new process)
    assert register.ensure(interactive=True, inp=answers())  # not asked again
    assert json.loads(stored.read_text())["sent"] and len(sent) == 1


def test_the_url_can_point_at_a_test_server(fresh, monkeypatch):
    _, sent, _ = fresh
    monkeypatch.setenv("CBENCH_REGISTER_URL", "https://staging.example/api/public/bench/register")
    monkeypatch.setenv("CBENCH_EMAIL", "ana@builder.example")
    register.ensure(interactive=False)
    assert sent[0]["url"] == "https://staging.example/api/public/bench/register"


def test_score_refuses_to_run_without_an_email(fresh, tmp_path, capsys):
    rc = main(["--bench", "concrete", "score", "--submissions", str(tmp_path), "--pack", "full"])
    assert rc == 2 and "CBENCH_EMAIL" in capsys.readouterr().err
