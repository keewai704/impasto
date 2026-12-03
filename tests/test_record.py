"""98abd6b — record one screen, with whichever encoder starts.

Two properties on `record.py`:

· a take names the screen it is on, or the rectangle to cut, and never both —
  before, a take with no box passed no output and both encoders recorded the
  screen they list first;
· every installed encoder is kept, best first, and a command is only ever
  built for one that is there — before, a single `encoder()` answered, so a
  wl-screenrec that cannot capture on the card was the whole take.
"""

import inspect
import os
import shutil
import tempfile
from pathlib import Path

from hypothesis import given, settings, strategies as st
from conftest import load

record = load("record")


def command_for(tool, geometry, path, audio, output=""):
    """`command_for`, on either side of the `output` argument, with the
    machine's audio sink held still so the command depends on nothing here."""
    kept = record.monitor_source
    record.monitor_source = lambda: "sink.monitor"
    try:
        if "output" in inspect.signature(record.command_for).parameters:
            return record.command_for(tool, geometry, path, audio, output)
        return record.command_for(tool, geometry, path, audio)
    finally:
        record.monitor_source = kept


geometry = st.from_regex(r"[0-9]{1,4},[0-9]{1,4} [0-9]{1,4}x[0-9]{1,4}", fullmatch=True)
screen = st.from_regex(r"[A-Za-z0-9-]{1,12}", fullmatch=True)
tool = st.sampled_from(record.ENCODERS)


@given(tool, st.one_of(st.none(), geometry), screen, st.booleans())
@settings(max_examples=200, deadline=None)
def test_a_take_names_one_place_and_never_two(which, box, output, audio):
    command = command_for(which, box, "/tmp/take.mp4", audio, output)
    assert command[0] == which
    assert command[1:3] == ["-f", "/tmp/take.mp4"]
    if box:
        assert ["-g", box] == command[3:5]
        assert "-o" not in command, f"a rectangle and a screen at once: {command}"
    else:
        assert "-g" not in command, command
        assert ["-o", output] == command[3:5], command


@given(tool, st.booleans())
@settings(max_examples=20, deadline=None)
def test_no_screen_is_named_when_there_is_none(which, audio):
    """A take that is not on a screen (no output, no box) names no output."""
    assert "-o" not in command_for(which, None, "/tmp/x.mp4", audio, "")


@given(tool)
@settings(max_examples=20, deadline=None)
def test_an_encoder_that_takes_no_screen_is_never_told_one(which):
    """Both encoders take -o, so a command never carries one twice."""
    command = command_for(which, None, "/tmp/x.mp4", False, "DP-1")
    assert command.count("-o") == 1


# ── the encoders that are installed ──────────────────────────────────────────

@given(st.lists(st.sampled_from(record.ENCODERS), unique=True))
@settings(max_examples=20, deadline=None)
def test_every_installed_encoder_is_offered_best_first(installed):
    """`encoders()` is the list of those installed, in the order that decides
    which is tried first."""
    original = shutil.which
    shutil.which = lambda name, *rest: f"/usr/bin/{name}" if name in installed else None
    try:
        if not hasattr(record, "encoders"):
            found = [record.encoder()] if record.encoder() else []
        else:
            found = record.encoders()
    finally:
        shutil.which = original
    assert found == [name for name in record.ENCODERS if name in installed]
    assert all(isinstance(name, str) and name for name in found)


@given(st.lists(st.sampled_from(record.ENCODERS), unique=True))
@settings(max_examples=20, deadline=None)
def test_a_take_is_offered_every_encoder_that_is_there(installed):
    """The fix: more than one is kept, so a first that cannot capture is not
    the whole take."""
    original = shutil.which
    shutil.which = lambda name, *rest: f"/usr/bin/{name}" if name in installed else None
    try:
        found = record.encoders() if hasattr(record, "encoders") else [record.encoder()]
    finally:
        shutil.which = original
    assert len(found) == len(installed)


# ── a state file naming pid 0 or below is not a recording ─────────────────────

@given(st.integers(max_value=0))
def test_no_pid_below_one_is_alive(pid):
    assert not record.alive(pid)
