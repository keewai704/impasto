"""76a1a4f — the shell hands its lists over in the environment.

Two things the shell writes into a settings file are read by scripts that can
run before the file is written: the calendar links, and the applications the
palette is pushed to. Both now read $IMPASTO_CALENDAR_LINKS / $IMPASTO_THEME_TARGETS
when they are set, and the file only when they are not.

The same review made an `apply-*` for a program switched off say so: it exits
3 rather than 0, which told `setup` to stamp a palette it never applied.
"""

import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st
from conftest import load

agenda = load("agenda")
theme = load("theme_manager")


@contextmanager
def environment(**values):
    old = {key: os.environ.get(key) for key in values}
    for key, value in values.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    try:
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@contextmanager
def settings_file(**body):
    """A settings.json of the shell's, and `agenda`/`theme` reading it."""
    directory = tempfile.mkdtemp(prefix="pbt-settings-")
    path = Path(directory, "settings.json")
    path.write_text(json.dumps(body))
    kept = (getattr(agenda, "SETTINGS", None), getattr(theme, "SHELL_SETTINGS_FILE", None))
    agenda.SETTINGS = str(path)
    theme.SHELL_SETTINGS_FILE = str(path)
    try:
        yield path
    finally:
        agenda.SETTINGS, theme.SHELL_SETTINGS_FILE = kept


link = st.fixed_dictionaries({"name": st.text(max_size=8),
                               "url": st.text(min_size=1, max_size=20)})


@given(st.lists(link, max_size=5))
@settings(max_examples=50, deadline=None)
def test_the_environment_carries_the_links_the_file_does_not_have_yet(links):
    """A link just added is read from the environment, before any file holds
    it: this is the calendar card that said Reading… for a day."""
    with settings_file(calendarLinks=[]):
        with environment(IMPASTO_CALENDAR_LINKS=json.dumps(links)):
            assert agenda.links() == links


@given(st.lists(link, max_size=5), st.lists(link, max_size=5))
@settings(max_examples=50, deadline=None)
def test_the_environment_wins_over_the_file(links, older):
    with settings_file(calendarLinks=older):
        with environment(IMPASTO_CALENDAR_LINKS=json.dumps(links)):
            assert agenda.links() == links


@given(st.lists(st.one_of(link, st.integers(), st.none(), st.text(max_size=6)), max_size=6))
@settings(max_examples=50, deadline=None)
def test_a_link_is_kept_only_when_it_has_a_url(links):
    """Whatever shape the list holds, only `{..., "url": ...}` entries survive."""
    with environment(IMPASTO_CALENDAR_LINKS=json.dumps(links)):
        expected = [one for one in links if isinstance(one, dict) and one.get("url")]
        assert agenda.links() == expected


@given(st.one_of(st.dictionaries(st.text(max_size=4), st.integers(), max_size=3),
                  st.just(3), st.just("links"), st.none()))
@settings(max_examples=30, deadline=None)
def test_a_list_that_is_not_a_list_is_no_links(body):
    with environment(IMPASTO_CALENDAR_LINKS=json.dumps(body)):
        assert agenda.links() == []


@given(st.sampled_from(["{", "not json at all", "{bad}", "[", "}"]))
@settings(max_examples=10, deadline=None)
def test_an_environment_that_is_not_json_is_no_links(body):
    """A half-written environment is not a crash: it is no links at all. (It
    is not read as a fallback to the file either — the environment is the
    answer whenever it is set and non-empty.)"""
    with settings_file(calendarLinks=[{"name": "one", "url": "https://example.invalid/x.ics"}]):
        with environment(IMPASTO_CALENDAR_LINKS=body):
            assert agenda.links() == []


# ── which applications the palette is written to ─────────────────────────────

targets = ["gtk", "qt", "nautilus", "vscodium", "vesktop", "nvim", "imv", "spotify"]


@given(st.lists(st.sampled_from(targets), unique=True), st.sampled_from(targets))
@settings(max_examples=60, deadline=None)
def test_a_target_is_enabled_only_when_it_is_listed(listed, target):
    with settings_file(themeTargets=listed):
        with environment(IMPASTO_THEME_TARGETS=json.dumps(listed)):
            assert theme.target_enabled(target) is (target in listed)


@given(st.sampled_from(targets),
       st.sampled_from([None, "", "{}", "nonsense", "3", '"gtk"', "true"]))
@settings(max_examples=60, deadline=None)
def test_a_setting_that_is_not_a_list_writes_everything(target, override):
    """As before the setting existed: no list means every application. An
    empty string is no value at all, so the file answers — and it has none."""
    with settings_file():
        with environment(IMPASTO_THEME_TARGETS=override):
            assert theme.target_enabled(target) is True


@given(st.sampled_from(targets), st.lists(st.sampled_from(targets), unique=True))
@settings(max_examples=40, deadline=None)
def test_a_list_without_the_target_leaves_it_alone(target, listed):
    """A list is the whole answer, even an empty one."""
    with settings_file(themeTargets=["everything"]):
        with environment(IMPASTO_THEME_TARGETS=json.dumps(listed)):
            assert theme.target_enabled(target) is (target in listed)


def test_a_program_switched_off_says_it_was_left_alone():
    """`setup` stamps what an apply-* did; a 0 for a switched-off program
    stamped a palette that was never written."""
    left_alone = getattr(theme, "LEFT_ALONE", 0)
    argv = sys.argv
    sys.argv = ["theme_manager.py", "apply-nautilus"]
    try:
        with settings_file(themeTargets=["gtk"]):
            with environment(IMPASTO_THEME_TARGETS=json.dumps(["gtk"])):
                with pytest.raises(SystemExit) as ending:
                    theme.main()
    finally:
        sys.argv = argv
    assert ending.value.code == left_alone == 3
