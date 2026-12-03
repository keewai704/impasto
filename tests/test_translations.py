"""A key appears once in each translation table: JavaScript keeps the last of
two, so an earlier one is text nobody sees."""

import collections
import re
from pathlib import Path

TR = Path(__file__).resolve().parent.parent / "home/.config/quickshell/theme/Tr.qml"


def test_no_translation_key_repeats():
    keys = re.findall(r'^ {12}("(?:[^"\\]|\\.)*")\s*:', TR.read_text(encoding="utf-8"), re.M)
    assert keys
    assert [key for key, count in collections.Counter(keys).items() if count > 1] == []
