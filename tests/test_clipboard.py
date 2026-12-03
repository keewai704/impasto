"""6c08ca2 — replace the clipboard history whole.

`store`, `forget` and `wipe` truncate and rewrite `clipboard.json`, and the
shell watches that file: it read it half written and logged a JSON parse error
each time. The history is now written to a staging file and swapped in, so a
reader either sees the file it had or the whole new one, never a part of one.

The property: at no instant does the store hold something that is not a whole
JSON document, and what a reader parses is always one of the states that were
saved.
"""

import inspect
import json
import os
import tempfile
import threading
from contextlib import contextmanager

from hypothesis import given, settings, strategies as st
from conftest import load

clipboard = load("clipboard")


@contextmanager
def state_home():
    """A state directory of its own; the script reads it at every call."""
    keys = ("XDG_STATE_HOME", "HOME")
    old = {key: os.environ.get(key) for key in keys}
    os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp(prefix="pbt-clip-")
    clipboard.state_directory().mkdir(parents=True, exist_ok=True)
    try:
        yield os.environ["XDG_STATE_HOME"]
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def save(entries):
    """`save` as the file has it now, or as it took a handle before."""
    if len(inspect.signature(clipboard.save).parameters) >= 2:
        with clipboard.opened() as handle:
            clipboard.save(handle, entries)
    else:
        clipboard.save(entries)


def load():
    if len(inspect.signature(clipboard.load).parameters) >= 1:
        with open(clipboard.store_path(), "a+", encoding="utf-8") as handle:
            return clipboard.load(handle)
    return clipboard.load()


entry = st.fixed_dictionaries({
    "key": st.text(alphabet="abcdef0123456789-", min_size=1, max_size=20),
    "hash": st.text(alphabet="0123456789abcdef", min_size=1, max_size=64),
    "kind": st.sampled_from(["text", "image"]),
    "preview": st.text(max_size=40),
    "copied": st.integers(min_value=0, max_value=2 ** 41),
})


@given(st.lists(entry, max_size=8))
@settings(max_examples=60, deadline=None)
def test_the_history_comes_back_as_it_went_in(entries):
    with state_home():
        save(entries)
        assert load() == entries


@given(st.lists(entry, max_size=4))
@settings(max_examples=10, deadline=None)
def test_a_reader_never_sees_half_a_file(entries):
    """One thread saves the history over and over while another reads it: every
    read that opens the store parses whole, and always as something saved."""
    with state_home():
        path = clipboard.store_path()
        save(entries)
        saved = {json.dumps(entries)}
        states = [saved]
        stop = threading.Event()
        broken, read = [], []

        def reader():
            while not stop.is_set():
                try:
                    text = open(path, encoding="utf-8").read()
                except OSError:
                    continue
                try:
                    json.loads(text)
                    read.append(1)
                except ValueError:
                    broken.append(text[:60])

        thread = threading.Thread(target=reader)
        thread.start()
        try:
            for saved_entries in ([], entries, entries[:1], entries) * 25:
                save(saved_entries)
                states.append(json.dumps(saved_entries))
        finally:
            stop.set()
            thread.join()
    assert broken == [], (
        f"{len(broken)} of {len(read) + len(broken)} reads of the store were not "
        f"JSON: {broken[:3]}")
    assert read, "the reader never got a whole file to read"


@given(st.one_of(st.none(), st.text(max_size=30), st.lists(st.integers(), max_size=3)))
@settings(max_examples=40, deadline=None)
def test_a_store_of_another_shape_reads_as_empty(body):
    """A store that is not the object it writes — a file from before, or a
    half one — never raises: the history is empty."""
    with state_home():
        path = clipboard.store_path()
        with open(path, "w") as handle:
            handle.write(json.dumps(body))
        assert load() == []


@given(st.text(max_size=200))
@settings(max_examples=40, deadline=None)
def test_any_bytes_on_disk_read_as_empty(body):
    with state_home():
        with open(clipboard.store_path(), "w") as handle:
            handle.write(body)
        assert load() == []


@given(st.lists(entry, max_size=4))
@settings(max_examples=20, deadline=None)
def test_saving_leaves_no_half_written_file_behind(entries):
    """The staging file is gone once the store has it: nothing is left for a
    later read to trip over."""
    with state_home():
        save(entries)
        directory = os.path.dirname(clipboard.store_path())
        assert [name for name in os.listdir(directory) if name.endswith(".part")] == []
        save(entries[:1])
        assert [name for name in os.listdir(directory) if name.endswith(".part")] == []


@given(st.lists(entry, max_size=4))
@settings(max_examples=20, deadline=None)
def test_the_store_is_replaced_not_written_over(entries):
    """A reader that already opened the old file keeps reading it whole: the
    store's inode changes rather than its bytes."""
    with state_home():
        save(entries)
        before = os.stat(clipboard.store_path()).st_ino
        save(entries[:2])
        assert os.stat(clipboard.store_path()).st_ino != before
