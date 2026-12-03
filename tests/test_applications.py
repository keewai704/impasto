"""8442cc0 — keep desktop entries that repeat a key (#22).

The property: parsing a desktop entry never turns a showable application into
nothing. Whatever keys a file repeats in one group, an entry that names itself,
declares itself an Application and hides itself from nothing is still listed,
and for every key it repeats the last value is the one kept — the same value
GLib (and so gtk-launch, which starts the application) reads.
"""

import configparser

import pytest
from hypothesis import given, strategies as st
from conftest import load

apps = load("applications")

# A value a .desktop file can hold: no newline, no leading or trailing space
# (configparser drops those, and so does every reader of the format).
value = st.text(alphabet=st.characters(blacklist_categories=("Cc", "Cs", "Zs")),
                min_size=1, max_size=12).map(str.strip).filter(bool)

# The keys the parser reads back, each with a value that survives a round trip.
read_keys = {
    "Name": value,
    "Comment": value,
    "Exec": value,
    "Icon": value,
    "StartupWMClass": value,
    "Keywords": value,
    "GenericName": value,
}


@st.composite
def desktop_files(draw):
    """A showable [Desktop Entry] with keys, some of them repeated."""
    chosen = {}
    for key, values in read_keys.items():
        repeats = draw(st.lists(values, min_size=0, max_size=3))
        if repeats:
            chosen[key] = repeats
    # Name has to be there: an entry with none is not an application.
    chosen.setdefault("Name", [draw(value)])
    lines = ["[Desktop Entry]", "Type=Application"]
    for key, repeats in chosen.items():
        for one in repeats:
            lines.append(f"{key}={one}")
    separator = draw(st.sampled_from(["\n", "\n\n"]))
    return separator.join(lines) + draw(st.sampled_from(["\n", "\n\n", ""])), chosen


@given(desktop_files())
def test_a_repeated_key_never_drops_the_entry(entry):
    text, chosen = entry
    written = write(tmp_path_for(), text)
    parsed = apps.read_entry(str(written))
    assert parsed is not None, f"the entry was dropped:\n{text}"


@given(desktop_files())
def test_the_last_value_of_a_repeated_key_wins(entry):
    text, chosen = entry
    written = write(tmp_path_for(), text)
    parsed = apps.read_entry(str(written))
    assert parsed is not None
    for key, column in (("Name", "name"), ("Exec", "exec"), ("Icon", "icon"),
                        ("StartupWMClass", "wmclass")):
        if key in chosen:
            assert parsed[column] == chosen[key][-1].strip(), key


def test_the_parse_agrees_with_configparser_on_every_repeated_key():
    """Whatever configparser keeps, the entry's fields show: the fix is the
    parser, not a second reading of the file."""
    text = "[Desktop Entry]\nType=Application\nName=First\nName=Second\nExec=a\nExec=b\n"
    parsed = apps.read_entry(str(write(tmp_path_for(), text)))
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read_string(text)
    assert parsed["name"] == parser["Desktop Entry"]["Name"]
    assert parsed["exec"] == parser["Desktop Entry"]["Exec"]


# ── what the entry is not ────────────────────────────────────────────────────

@given(st.text().filter(lambda text: "\x00" not in text))
def test_a_file_that_is_not_an_application_is_not_listed(body):
    """Any text at all: the reader answers None or a dict, and never raises."""
    parsed = apps.read_entry(str(write(tmp_path_for(), body)))
    assert parsed is None or parsed["kind"] == "app"


@pytest.mark.parametrize("extra", ["Hidden=true", "NoDisplay=true", "Type=Link", "Name="])
def test_a_hidden_or_nameless_entry_is_not_listed(extra):
    text = "[Desktop Entry]\nType=Application\nName=Shown\n" + extra + "\n"
    assert apps.read_entry(str(write(tmp_path_for(), text))) is None


# ── scratch ──────────────────────────────────────────────────────────────────

import tempfile, pathlib

_root = None


def tmp_path_for():
    global _root
    if _root is None:
        _root = tempfile.mkdtemp(prefix="pbt-desktop-")
    return pathlib.Path(_root)


def write(directory, text):
    handle = directory / "entry.desktop"
    handle.write_text(text, encoding="utf-8")
    return handle
