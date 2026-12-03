"""Work skipped at login is only skipped when its answer would be the same."""

import json
import os
import tempfile

from hypothesis import given, settings, strategies as st

from conftest import load

theme_manager = load("theme_manager")
greeting = load("greeting")

METHODS = st.sampled_from(["vibrant", "dominant", "muted", "complement"])


@settings(max_examples=30, deadline=None)
@given(st.lists(st.tuples(METHODS, st.integers(0, 2), st.booleans()), min_size=1, max_size=12))
def test_a_cached_accent_is_the_accent_picking_would_give(steps):
    """Whatever the order of picks and edits to the pictures, pick_for answers
    what pick_uncached would for the picture as it is now."""
    with tempfile.TemporaryDirectory() as folder:
        pictures = [os.path.join(folder, f"{n}.png") for n in range(3)]
        for n, path in enumerate(pictures):
            with open(path, "w") as handle:
                handle.write(str(n))
        truth = lambda method, path: {"hex": f"{method}:{open(path).read()}"}
        saved = theme_manager.ACCENT_CACHE_FILE, theme_manager.pick_uncached
        theme_manager.ACCENT_CACHE_FILE = os.path.join(folder, "cache", "accents.json")
        theme_manager.pick_uncached = truth
        try:
            for clock, (method, n, edit) in enumerate(steps):
                if edit:
                    with open(pictures[n], "a") as handle:
                        handle.write("+")
                    os.utime(pictures[n], ns=(clock * 10**9 + 1, clock * 10**9 + 1))
                assert theme_manager.pick_for(method, pictures[n]) == truth(method, pictures[n])
        finally:
            theme_manager.ACCENT_CACHE_FILE, theme_manager.pick_uncached = saved


COLOUR = st.from_regex(r"#[0-9a-f]{6}", fullmatch=True)
PAINT = st.dictionaries(st.sampled_from(["accent", "ground", "text"]), COLOUR, min_size=1)


@settings(max_examples=40, deadline=None)
@given(PAINT, PAINT, st.sets(st.sampled_from(sorted(greeting.SCENES))), st.booleans())
def test_greetings_are_skipped_only_when_finished_in_this_paint(drawn_in, asked, present, stamped):
    with tempfile.TemporaryDirectory() as folder:
        saved = greeting.STATE_DIR, greeting.PAINT_FILE, greeting.STAMP_FILE
        greeting.STATE_DIR = folder
        greeting.PAINT_FILE = os.path.join(folder, "greeting-paint.json")
        greeting.STAMP_FILE = os.path.join(folder, "greeting.stamp")
        try:
            with open(greeting.PAINT_FILE, "w") as handle:
                json.dump(drawn_in, handle)
            for scene in present:
                open(greeting.scene_file(scene), "w").close()
            if stamped:
                open(greeting.STAMP_FILE, "w").close()
                later = max(os.stat(greeting.__file__).st_mtime,
                            os.stat(greeting.PAINT_FILE).st_mtime) + 1
                os.utime(greeting.STAMP_FILE, (later, later))
            finished = stamped and present == set(greeting.SCENES)
            assert greeting.drawn(asked) == (finished and asked == drawn_in)
        finally:
            greeting.STATE_DIR, greeting.PAINT_FILE, greeting.STAMP_FILE = saved
