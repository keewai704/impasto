"""Load the shell's scripts from the repository by path.

Nothing in the repository is imported the ordinary way: no package exists, and
the point of these tests is to run the file that is on disk, unmodified.

Each script can be pointed elsewhere with `PBT_<NAME>` (e.g. `PBT_LYRICS`),
which is how a property is checked against the parent of the commit that
established it: the old file is written to /tmp and the same test is run again.
"""

import importlib.util
import os
import pathlib
import sys

REPO = pathlib.Path(os.environ.get("PBT_REPO") or pathlib.Path(__file__).resolve().parent.parent)
SCRIPTS = REPO / "home" / ".config" / "quickshell" / "scripts"

_loaded = {}


def load(name):
    """The module `<name>.py`, from the repository or from $PBT_<NAME>."""
    override = os.environ.get(f"PBT_{name.upper().replace('-', '_')}")
    path = pathlib.Path(override) if override else SCRIPTS / f"{name}.py"
    if not path.exists():
        raise FileNotFoundError(f"no {name}.py at {path}")
    key = str(path)
    if key in _loaded:
        return _loaded[key]
    # A script may import its siblings (theme_manager imports greeting and
    # tray_icons); they always come from the repository.
    for entry in (str(path.parent), str(SCRIPTS)):
        if entry not in sys.path:
            sys.path.insert(0, entry)
    spec = importlib.util.spec_from_file_location(f"pbt_{name}_{abs(hash(key))}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _loaded[key] = module
    return module
