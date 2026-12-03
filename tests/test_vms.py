"""6d759aa — a pid is a machine's only if its process is that machine.

`vms.py` records a running machine's qemu pid in $XDG_DATA_HOME/impasto/
machines/<name>/<name>.pid. A pid outlives the machine and gets reused, so the
process behind the file is read back: it must be qemu, and its command line
must name this machine. Before the fix, any process with "qemu" anywhere in
its command line claimed the machine — a recycled pid, or another machine's.
"""

import builtins
import io
import os
import tempfile
from pathlib import Path

from hypothesis import assume, given, settings, strategies as st
from conftest import load

vms = load("vms")

NAME = st.from_regex(r"[A-Za-z0-9][A-Za-z0-9._-]{0,11}", fullmatch=True)
PID = st.integers(min_value=1, max_value=4_194_304)


def machine_at(directory, name, pid):
    """A machine directory holding a pid file, as a run leaves it."""
    Path(directory, name).mkdir(parents=True, exist_ok=True)
    Path(directory, name, f"{name}.pid").write_text(str(pid))
    return pid


def with_cmdline(pid, line):
    """`open`, answering /proc/<pid>/cmdline with `line` (bytes)."""
    real = builtins.open

    def opener(path, *arguments, **keywords):
        if str(path) == f"/proc/{pid}/cmdline":
            return io.BytesIO(line)
        return real(path, *arguments, **keywords)
    return opener


def pid_of(directory, name):
    previous_home, previous_open = vms.HOME, vms.open
    vms.HOME = str(directory)
    try:
        return vms.pid_of(name)
    finally:
        vms.HOME = previous_home


@given(NAME, PID, st.binary(max_size=200))
@settings(max_examples=200, deadline=None)
def test_a_process_that_is_not_this_machine_is_not_its_pid(name, pid, line):
    """Only qemu, and only with this machine's name in its command line."""
    with tempfile.TemporaryDirectory() as directory:
        machine_at(directory, name, pid)
        vms.open = with_cmdline(pid, line)
        try:
            found = pid_of(directory, name)
        finally:
            vms.open = builtins.open
    expected = pid if (b"qemu" in line and name.encode() in line) else 0
    assert found == expected


# A name that cannot occur by accident in the rest of a command line: the
# test below is about the machine's name, not about substrings of "-m 4096".
distinct = st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=6, max_size=10)


@given(distinct, PID, distinct)
@settings(max_examples=100, deadline=None)
def test_another_machines_qemu_does_not_claim_this_one(name, pid, other):
    """Two machines on one desk: the qemu of one is not the pid of the other."""
    assume(other != name)
    assume(name not in other and other not in name)
    line = f"/usr/bin/qemu-system-x86_64 -name {other} -m 4096".encode()
    with tempfile.TemporaryDirectory() as directory:
        machine_at(directory, name, pid)
        vms.open = with_cmdline(pid, line)
        try:
            assert pid_of(directory, name) == 0
        finally:
            vms.open = builtins.open


@given(NAME, st.one_of(st.text(alphabet="0123456789", max_size=8),
                       st.text(max_size=8)))
@settings(max_examples=100, deadline=None)
def test_a_pid_file_that_does_not_hold_a_number_is_no_machine(name, body):
    with tempfile.TemporaryDirectory() as directory:
        machine_at(directory, name, body if body.strip() else "0")
        assert pid_of(directory, name) == 0


@given(NAME)
def test_a_machine_that_was_never_started_has_no_pid(name):
    with tempfile.TemporaryDirectory() as directory:
        Path(directory, name).mkdir(parents=True)
        assert pid_of(directory, name) == 0


@given(NAME, PID, st.binary(max_size=50))
def test_a_machine_whose_process_is_gone_has_no_pid(name, pid, line):
    """No /proc entry at all: the machine is not running."""
    with tempfile.TemporaryDirectory() as directory:
        machine_at(directory, name, pid)

        def opener(path, *arguments, **keywords):
            if str(path).startswith("/proc/"):
                raise FileNotFoundError(path)
            return builtins.open(path, *arguments, **keywords)

        vms.open = opener
        try:
            assert pid_of(directory, name) == 0
        finally:
            vms.open = builtins.open
