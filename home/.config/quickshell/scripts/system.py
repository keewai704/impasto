#!/usr/bin/env python3

# ╭──────────────────────────────────────────────────────────────────────────╮
# │                                                                          │
# │   S Y S T E M                                                            │
# │   whether the power profile daemon answers                               │
# │                                                                          │
# │   github.com/andreumassanet/impasto                                      │
# │                                                                          │
# ╰──────────────────────────────────────────────────────────────────────────╯

"""Whether power-profiles-daemon answers.

The shell follows and sets the profile over D-Bus; this only tells it
whether there is a daemon to talk to. A missing tool reads as `None`,
which the UI renders as an unavailable control.
"""

import json
import shutil
import subprocess
import sys


def run(*command):
    """Run a command and return its stdout, or None if it is unavailable."""
    if not shutil.which(command[0]):
        return None
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def status():
    return {"powerProfile": run("powerprofilesctl", "get")}


def main():
    if sys.argv[1:] != ["status"]:
        sys.stderr.write("Usage: system.py status\n")
        sys.exit(1)
    print(json.dumps(status()))


if __name__ == "__main__":
    main()
