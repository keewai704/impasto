"""Three more fixes in the shell's scripts, each a property about a command.

· a94b163 — capture.py grabs the screen the keyboard is on: grim is told
  -o <output> for a named screen, and nothing when there is none, since grim
  with no output takes every screen side by side.
· 62b43a2 — theme_manager.py reports a failed awww rather than saving the
  state and pushing the palette of a picture that never reached the screen.
· 9a6af46 — account.py passes the new real name after `--`, so a name
  starting with a dash is text and not an option.
"""

import os
import subprocess
import tempfile
from pathlib import Path

from hypothesis import given, settings, strategies as st
from conftest import load

capture = load("capture")
account = load("account")
theme = load("theme_manager")

screen = st.from_regex(r"[A-Za-z0-9-]{1,12}", fullmatch=True)


class finished:
    """What subprocess.run gives back, without a process."""

    def __init__(self, returncode=0, stdout="", stderr=b""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def stub(module, name, replacement):
    kept = getattr(module, name)
    setattr(module, name, replacement)
    return kept


@given(screen)
@settings(max_examples=30, deadline=None)
def test_a_grab_names_the_screen_it_is_for(which):
    """The fix: without an output, grim takes every screen side by side, and
    that picture is no single screen."""
    asked = []

    def run(command, **keywords):
        asked.append(command)
        return finished(0)

    # `take` since a94b163; before it the same work lived in `grab`.
    grab = getattr(capture, "take", None) or capture.grab
    kept = (stub(capture, "run", run), stub(capture.shutil, "which", lambda name, *rest: "/usr/bin/grim"))
    try:
        taken = grab(which)
        grab("")
    finally:
        stub(capture, "run", kept[0])
        stub(capture.shutil, "which", kept[1])
    first, second = asked
    assert first[0] == "grim"
    assert first[3:5] == ["-o", which], first
    assert "-o" not in second, second
    assert taken.get("error") is None


@given(st.integers(min_value=1, max_value=255), st.text(max_size=20))
@settings(max_examples=30, deadline=None)
def test_a_failed_apply_is_reported_and_saves_nothing(code, complaint):
    """awww's exit code was ignored: the state was saved and the palette
    pushed for a picture that never reached the screen."""
    picture = Path(tempfile.mkdtemp(prefix="pbt-wall-")) / "wall.png"
    picture.write_bytes(b"\x89PNG")

    saved = []
    kept = (
        stub(theme.shutil, "which", lambda name, *rest: "/usr/bin/awww" if name == "awww" else None),
        stub(theme, "stop_motion", lambda *a, **k: None),
        stub(theme, "save_state", lambda state: saved.append(state)),
        stub(theme, "link_current_wallpaper", lambda *a, **k: None),
        stub(theme, "extract_colors", lambda *a, **k: []),
        stub(theme.subprocess, "run",
             lambda *a, **k: finished(code, stderr=complaint.encode())),
    )
    try:
        applied = theme.set_wallpaper(str(picture))
    finally:
        for name, value in zip(("which", "stop_motion", "save_state",
                                "link_current_wallpaper", "extract_colors"), kept[:5]):
            pass
        stub(theme.shutil, "which", kept[0])
        stub(theme, "stop_motion", kept[1])
        stub(theme, "save_state", kept[2])
        stub(theme, "link_current_wallpaper", kept[3])
        stub(theme, "extract_colors", kept[4])
        stub(theme.subprocess, "run", kept[5])
    assert applied is False
    assert saved == []


@given(st.text(min_size=1, max_size=20).filter(lambda one: "\x00" not in one))
@settings(max_examples=40, deadline=None)
def test_a_name_starting_with_a_dash_is_still_a_name(name):
    """busctl reads its arguments in order: a name after `--` cannot be taken
    for an option, whatever it starts with."""
    asked = []
    kept = (stub(account, "account_path", lambda user: "/org/freedesktop/Accounts/User1000"),
            stub(account.subprocess, "run",
                 lambda command, **keywords: asked.append(command) or finished(0)))
    try:
        told = account.set_name(name)
    finally:
        stub(account, "account_path", kept[0])
        stub(account.subprocess, "run", kept[1])
    assert told is None
    command = asked[0]
    assert command[0] == "busctl"
    assert command[-2:] == ["--", name.strip()], command
    assert command[-3] == "s"


# ── captures saved in the same second keep both pictures ─────────────────────

@settings(max_examples=20, deadline=None)
@given(st.integers(min_value=2, max_value=6))
def test_captures_in_one_second_never_overwrite_each_other(count):
    with tempfile.TemporaryDirectory() as folder:
        saved = []
        old = os.environ.get("IMPASTO_CAPTURES")
        os.environ["IMPASTO_CAPTURES"] = folder
        try:
            for one in range(count):
                cut = Path(folder) / f"cut-{one}"
                cut.write_text(str(one))
                saved.append(capture.keep(cut, "2026-01-01-000000"))
        finally:
            if old is None:
                os.environ.pop("IMPASTO_CAPTURES")
            else:
                os.environ["IMPASTO_CAPTURES"] = old
        assert len(set(saved)) == count
        assert sorted(path.read_text() for path in saved) == [str(one) for one in range(count)]
