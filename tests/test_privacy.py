"""15f8c52 — a burst of camera probes is waited out.

Discord opens and closes all four cameras every three seconds. Every open and
every close ran a scan of /proc, some thirty a burst. `inotifywait` now reports
the event as well, a burst is read to its end, and /proc is read only when the
opens and closes in that burst did not cancel.

What is testable on its own is `read_burst`: everything the watcher wrote until
it went quiet, in one piece, and None once it has closed. The counter itself
(the opens-less-closes map and the "did it change" test) lives inside `main()`
next to the bus, so it is stated here as a property but not run.
"""

import os
import threading
import time

from hypothesis import given, settings, strategies as st
from conftest import load

privacy = load("privacy")

SETTLE = 0.02


def settle(seconds=SETTLE):
    """A shorter quiet period, so a burst costs milliseconds."""
    kept = getattr(privacy, "SETTLE", 0.25)
    privacy.SETTLE = seconds
    return kept


def restore(kept):
    privacy.SETTLE = kept


@given(st.binary(min_size=1, max_size=4096))
@settings(max_examples=40, deadline=None)
def test_every_byte_the_watcher_wrote_comes_back_in_one_piece(payload):
    """The watcher stays open — as inotifywait does — and the burst is one
    string, not a byte per call."""
    kept = settle()
    read, write = os.pipe()
    try:
        os.write(write, payload)
        assert privacy.read_burst(read) == payload
    finally:
        os.close(write)
        os.close(read)
        restore(kept)


@settings(max_examples=1, deadline=None)
@given(st.binary(min_size=1, max_size=64))
def test_a_watcher_that_ends_mid_burst_ends_the_read(payload):
    """A closed watcher is None, which is how `main` stops: the bytes it had
    already buffered go with it, and nothing is reported for them."""
    kept = settle()
    read, write = os.pipe()
    try:
        os.write(write, payload)
        os.close(write)
        assert privacy.read_burst(read) is None
    finally:
        os.close(read)
        restore(kept)


@given(st.lists(st.binary(min_size=1, max_size=200), min_size=1, max_size=4))
@settings(max_examples=10, deadline=None)
def test_a_burst_is_read_to_its_end(chunks):
    """Two events a few milliseconds apart are one read: that is what keeps
    the /proc scan to one a burst."""
    kept = settle(0.05)
    read, write = os.pipe()
    try:
        def writer():
            for chunk in chunks:
                os.write(write, chunk)
                time.sleep(0.002)

        thread = threading.Thread(target=writer)
        thread.start()
        try:
            got = privacy.read_burst(read)
        finally:
            thread.join()
        assert got == b"".join(chunks)
    finally:
        os.close(write)
        os.close(read)
        restore(kept)


def test_a_watcher_that_has_closed_gives_nothing():
    kept = settle()
    read, write = os.pipe()
    os.close(write)
    try:
        assert privacy.read_burst(read) is None
    finally:
        os.close(read)
        restore(kept)
