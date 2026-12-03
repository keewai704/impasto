"""7d11a0e — a log rotated away while it is being listed is skipped.

`codex_usage.py` lists the newest session logs by modification time. A log the
CLI rotates away between `rglob` and `stat` used to throw out of the sort, and
the whole figure was lost. `modified()` answers 0 for a file that is not there,
so a log that has gone is simply the oldest and is skipped.

Also covered here: `window()`, which the same review touched — a share that is
missing, of the wrong type or outside 0–100 is no window at all rather than a
figure of nonsense.
"""

import os
import tempfile
import time
from pathlib import Path

from hypothesis import given, settings, strategies as st
from conftest import load

codex = load("codex_usage")


def modified():
    """`modified` when the script has it, else what the fix replaced: a
    `stat` that throws for a log rotated away since it was listed."""
    if hasattr(codex, "modified"):
        return codex.modified
    return lambda path: path.stat().st_mtime


# Names a file can really have: no separator, no NUL, and no lone surrogate
# (which Python refuses to encode, so no directory entry ever holds one).
name_in_a_directory = st.text(
    min_size=1, max_size=20,
    alphabet=st.characters(blacklist_characters="/\x00",
                           blacklist_categories=("Cs",)))


@given(name_in_a_directory)
@settings(max_examples=50, deadline=None)
def test_a_log_that_is_not_there_has_no_time(name):
    """The fix: 0 rather than an exception, for a file gone since it was listed."""
    with tempfile.TemporaryDirectory() as directory:
        assert modified()(Path(directory) / name) == 0
        assert modified()(Path(directory) / name / "deeper.jsonl") == 0


@given(st.floats(min_value=0, max_value=2 ** 32, allow_nan=False))
@settings(max_examples=30, deadline=None)
def test_a_log_that_is_there_has_the_time_it_carries(when):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory, "rollout-1.jsonl")
        path.write_text("{}")
        os.utime(path, (when, when))
        assert modified()(path) == path.stat().st_mtime


@given(st.lists(st.floats(min_value=0, max_value=2 ** 32, allow_nan=False), max_size=6))
@settings(max_examples=30, deadline=None)
def test_sorting_logs_never_raises_when_one_of_them_is_gone(times):
    """The list is sorted by `modified`, and a missing log sorts last."""
    with tempfile.TemporaryDirectory() as directory:
        paths = []
        for index, when in enumerate(times):
            path = Path(directory, f"rollout-{index}.jsonl")
            path.write_text("{}")
            os.utime(path, (when, when))
            paths.append(path)
        paths.append(Path(directory, "rollout-gone.jsonl"))
        ordered = sorted(paths, key=modified(), reverse=True)
        assert ordered[-1].name == "rollout-gone.jsonl"


# ── a share that is not a share ──────────────────────────────────────────────

share = st.one_of(
    st.none(), st.booleans(), st.text(max_size=4),
    st.floats(min_value=-1e6, max_value=1e6, allow_nan=False),
    st.integers(min_value=-100, max_value=200),
)


@given(share, st.floats(min_value=0, max_value=2 ** 31, allow_nan=False))
@settings(max_examples=200, deadline=None)
def test_a_window_is_either_whole_or_absent(used, observed):
    """A window either reports a share between 0 and 1, or is None. It never
    raises, and never reports a share of nothing."""
    limit = {"used_percent": used, "window_minutes": 10080, "resets_at": observed}
    one = codex.window(limit, observed)
    if one is None:
        return
    assert 0 <= one["used"] <= 1, one
    assert one["minutes"] == 10080
    assert isinstance(one["resets"], int)
    assert one["name"] == "Week"


@given(st.integers(min_value=0, max_value=100_000))
def test_a_window_is_named_by_its_length(minutes):
    name = codex.window_name(minutes)
    if minutes >= 40000:
        assert name == "Month"
    elif minutes >= 10080:
        assert name == "Week"
    elif minutes >= 1440:
        assert name == f"{round(minutes / 1440)} days"
    else:
        assert name == f"{round(minutes / 60)} hours"
