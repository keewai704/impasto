"""c4753e5 — leave a new key unbound when a saved one already holds it.

A profile (keys.tsv, written by the shell) names the combination for a bind by
its description. A bind the profile does not name falls back to the
combination written in the file, and before the fix that fallback could be a
combination the profile had already given to another bind: a profile saved
before a bind existed keeps the old combination on another description, and
both fired from one press.

The property: a fallback gives way. A bind whose description the profile does
not name is bound on its fallback only while no named bind holds that
combination, and is left unbound when one does.

The file is loaded for real, against a stub Hyprland that records every bind
(`lua_keybinds.lua`). Two binds in it bypass the profile — the Super tap and
hold, the lid switch — so they are discovered and left out of the rule.
"""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

LUA = os.environ.get("PBT_LUA") or shutil.which("lua5.4") or shutil.which("lua")
if not LUA:
    pytest.skip("no Lua interpreter to load the keybinds with", allow_module_level=True)
HARNESS = Path(__file__).with_name("lua_keybinds.lua")
HYPR = Path(os.environ.get("PBT_HYPR") or Path(__file__).resolve().parent.parent / "home/.config/hypr")


def normal(combination):
    """The way keybinds.lua compares two spellings of one combination."""
    return combination.upper().replace(" ", "").replace("\t", "")


def bind(profile):
    """Every bind the file makes, as (combination, description)."""
    state = Path(tempfile.mkdtemp(prefix="pbt-keys-"))
    try:
        if profile is not None:
            directory = state / "quickshell"
            directory.mkdir(parents=True)
            (directory / "keys.tsv").write_text(profile)
        finished = subprocess.run(
            [LUA, str(HARNESS)],
            capture_output=True, text=True, timeout=120,
            env={**os.environ, "XDG_STATE_HOME": str(state)})
        assert finished.returncode == 0, finished.stderr
        made = []
        for line in finished.stdout.splitlines():
            combination, _, description = line.partition("\t")
            made.append((combination, description))
        return made
    finally:
        shutil.rmtree(state, ignore_errors=True)


def tsv(names):
    """A keys.tsv from description -> combination, as the shell writes it."""
    return "".join(f"{description}\t{combination}\n"
                   for description, combination in names.items())


# The fallback each description binds with no profile at all, and which
# descriptions the profile has any say over: naming every one of them the same
# thing leaves the ones that answer on that thing.
FALLBACK = dict((description, combination) for combination, description in bind(None))
DESCRIPTIONS = sorted(FALLBACK)
NAMED_ALL = tsv({one: "HFX + K" for one in DESCRIPTIONS})
CONTROLLED = {description for combination, description in bind(NAMED_ALL)
              if combination == "HFX + K"}
UNCONTROLLED = [one for one in DESCRIPTIONS if one not in CONTROLLED]

COMBINATIONS = ["", "SUPER + ALT + left", "SUPER + ALT + right", "SUPER + Z", "SUPER+Z",
                "super + z", "SUPER + SHIFT + Z", "HFX + K"]


@given(st.dictionaries(st.sampled_from(DESCRIPTIONS), st.sampled_from(COMBINATIONS),
                       max_size=6))
@settings(max_examples=40, deadline=None)
def test_a_fallback_never_shares_its_keys_with_a_named_bind(profile):
    """The fix. Two binds may share a combination when the keybinds ask for it
    (Super is tapped and held) — but a bind that only *fell back* onto a
    combination the profile gave to another bind is not bound at all."""
    made = bind(tsv(profile))
    by_combination = {}
    for combination, description in made:
        by_combination.setdefault(normal(combination), []).append(description)
    for combination, descriptions in by_combination.items():
        if len(descriptions) == 1:
            continue
        named = [one for one in descriptions
                 if profile.get(one) and normal(profile[one]) == combination]
        if not named:
            continue              # the tap and the hold, both on their own key
        for description in descriptions:
            if description in CONTROLLED and not profile.get(description):
                raise AssertionError(
                    f"{descriptions} all bind {combination}: {named} named it, and "
                    f"{description} only fell back to it")


@given(st.dictionaries(st.sampled_from(DESCRIPTIONS), st.sampled_from(COMBINATIONS),
                       max_size=6))
@settings(max_examples=40, deadline=None)
def test_every_bind_lands_on_the_combination_the_rules_give(profile):
    """The whole rule, not only its collision: a named bind on the profile's
    combination, an unnamed one on its fallback unless a named bind holds it,
    and nothing at all when the profile says so or the fallback is taken."""
    made = dict((description, combination) for combination, description in bind(tsv(profile)))
    held = {normal(value) for value in profile.values() if value != ""}
    for description in CONTROLLED:
        fallback = FALLBACK[description]
        if description in profile:
            expected = profile[description]
        elif normal(fallback) in held:
            assert description not in made, (
                f"{description} took {made[description]}, which the profile holds")
            continue
        else:
            expected = fallback
        if expected == "":
            assert description not in made, description
        else:
            assert made.get(description) == expected, (
                description, made.get(description), expected)


def test_a_profile_that_names_nothing_binds_every_fallback():
    """Nothing is lost by the new rule when no profile holds anything."""
    made = dict((description, combination) for combination, description in bind(None))
    assert made == FALLBACK


def test_a_saved_key_can_still_take_a_new_binds_combination():
    """The shape the fix was written for: a profile saved before a bind existed
    names a combination that the new bind would fall back onto. The new bind
    is left unbound rather than fired with it."""
    sends = [one for one in CONTROLLED if "Take the workspace to the screen" in one]
    others = [one for one in CONTROLLED if one not in sends]
    if not sends or not others:
        pytest.skip("this version of the keybinds has no screen keys")
    for send in sends:
        for other in others:
            profile = {other: FALLBACK[send]}
            made = dict((description, combination)
                        for combination, description in bind(tsv(profile)))
            assert made.get(other) == FALLBACK[send]
            assert send not in made, f"{send} also bound {made[send]}"
