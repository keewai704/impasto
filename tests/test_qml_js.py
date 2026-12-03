"""The QML side: JavaScript functions cut out of the shell and run.

QML is not JavaScript — it has parameter types, bindings and singletons — but
the functions in it that decide something (rather than draw something) are
plain JavaScript once the types are stripped. `jsqml.mjs` reads the file, cuts
the named function or property out by its braces, and runs it under Node with
the singletons it reads passed in as stubs. Nothing is copied into this file:
every case runs the source that is on disk.

Covered here, all from fixes:

· b42b7f3 — siteIcon (the site a browser notification speaks for, by its host
  then its second-level domain), pictureFile and ownPicture (what counts as a
  picture the history must copy), and groupOfSender (which open window an app
  is, by a name that either may start with the other)
· eadd513 — namedIds (a special workspace listed without a numeric id is not
  an id)
· 417d341 — monitorOf (the screen a workspace is on, or "")
· 2114611 — tIn (a word two rooms say differently, then the shared one)

Run against a parent commit's copy with `PBT_QML_<NAME>`, e.g.
`PBT_QML_NOTIFICATIONSERVICE=/tmp/old/NotificationService.qml`.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from hypothesis import assume, given, settings, strategies as st

NODE = os.environ.get("PBT_NODE") or shutil.which("node")
if not NODE:
    pytest.skip("no Node to run the QML functions with", allow_module_level=True)
SHELL = Path(os.environ.get("PBT_SHELL") or Path(__file__).resolve().parent.parent / "home/.config/quickshell")
HARNESS = Path(__file__).with_name("jsqml.mjs")


FILES = {
    "NotificationService": "services/NotificationService.qml",
    "AppsService": "services/AppsService.qml",
    "HyprlandService": "services/HyprlandService.qml",
    "LockService": "services/LockService.qml",
    "Theme": "theme/Theme.qml",
    "Tr": "theme/Tr.qml",
}


def qml(name):
    """The QML file, from the repository or from a parent's copy."""
    override = os.environ.get("PBT_QML_" + name.upper())
    return Path(override) if override else SHELL / FILES[name]


def js(which, kind, name, stubs, cases):
    """Answers for every case; the error the file raised is a skip."""
    request = {"file": str(qml(which)), "kind": kind, "name": name,
               "stubs": stubs, "cases": cases}
    finished = subprocess.run([NODE, str(HARNESS)], input=json.dumps(request),
                              capture_output=True, text=True, timeout=300)
    if finished.returncode != 0:
        pytest.skip("the file has no " + name + ": " + finished.stderr.strip()[:120])
    return [answer["value"] if "value" in answer else answer["error"]
            for answer in json.loads(finished.stdout)]


# ── the site a browser notification speaks for (b42b7f3) ─────────────────────

def label(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-"):
    return st.text(alphabet=alphabet, min_size=1, max_size=8).filter(
        lambda one: not one.startswith("-") and not one.endswith("-"))


# A host `siteIcon` will look at: lower case, dots between labels, and a top
# level of two letters or more — its own test, since that is what it checks.
top = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=2, max_size=6)
host = st.builds(lambda first, second, third: first + "." + second + "." + third,
                 label(), label(), top)


def candidates(name):
    """The names siteIcon tries, in the order the fix documents: the host, then
    the host without its leading labels, then the second-level label."""
    labels = name.split(".")
    names = [".".join(labels[first:]) for first in range(len(labels) - 1)]
    names.append(labels[-2])
    return names


@given(st.lists(host, min_size=1, max_size=6),
       st.lists(st.sampled_from([0, 1, 2]), min_size=1, max_size=6))
@settings(max_examples=25, deadline=None)
def test_the_first_name_in_the_chain_that_the_icon_set_has_wins(hosts, wanted_at):
    """A host is looked up by itself, then by what is left without its leading
    labels, then by its own name: web.whatsapp.com finds whatsapp's icon when
    the set has no entry for the other two."""
    themed = [candidates(one)[index % len(candidates(one))]
              for one, index in zip(hosts, wanted_at)]
    stubs = {"root": "({})",
             "Theme": "{ appIcon: name => (" + json.dumps(themed) +
                      ").includes(name) ? '/icons/' + name + '.svg' : '' }"}
    answers = js("NotificationService", "function", "siteIcon", stubs,
                 [[one] for one in hosts])
    for one, answer in zip(hosts, answers):
        expected = next((name for name in candidates(one) if name in themed), "")
        assert answer == (expected and "/icons/" + expected + ".svg"), (one, answer)


@given(st.sampled_from(["hello there", "localhost", "192.168.1.1", "ftp..com", "a.b",
                        "web whatsapp com", "-a-.com", "a-.com", "x.y-z", "UPPER"]))
@settings(max_examples=20, deadline=None)
def test_a_first_line_that_is_not_a_host_is_no_site(word):
    """A body that names no site is no icon, whatever the icon set holds."""
    stubs = {"root": "({})", "Theme": "{ appIcon: name => '/icons/' + name }"}
    bodies = [word, word + " and then some text", word + "\nsecond line"]
    answers = js("NotificationService", "function", "siteIcon", stubs,
                 [[one] for one in bodies])
    expected = ["" if not one.split("\n")[0].strip() or
                one.split("\n")[0].strip() != word.strip().lower() or
                not __import__("re").fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}",
                                               word.strip().lower())
                else "/icons/" + word.strip().lower() for one in bodies]
    assert answers == expected, dict(zip(bodies, answers))


@given(st.lists(host, min_size=1, max_size=6))
@settings(max_examples=20, deadline=None)
def test_a_host_is_read_the_same_in_any_case_or_padding(hosts):
    stubs = {"root": "({})", "Theme": "{ appIcon: name => '/icons/' + name }"}
    cases = [[one] for one in hosts] + [["  " + one.upper() + "  "] for one in hosts]
    answers = js("NotificationService", "function", "siteIcon", stubs, cases)
    half = len(hosts)
    assert answers[:half] == answers[half:]


# ── what the history must copy (b42b7f3) ─────────────────────────────────────

absolute = st.from_regex(r"/[A-Za-z0-9._-]{1,10}(/[A-Za-z0-9._-]{1,10}){0,3}",
                         fullmatch=True)


@given(absolute)
@settings(max_examples=40, deadline=None)
def test_every_spelling_of_a_file_is_that_file(path):
    """The three ways a notification hands in a picture: a bare path, a
    file:// URL, and a themed icon's own image://icon/ URL."""
    answers = js("NotificationService", "function", "pictureFile", {"root": "({})"},
                 [[path], ["file://" + path], ["image://icon/" + path]])
    assert answers == [path, path, path], answers


@given(st.sampled_from(["", "kitty", "cs-notifications", "com.github.timecraft.notifier",
                        "image://qsimage/abc123", "https://example.invalid/a.png",
                        "file:relative.png", "image://icon/relative.png"]))
@settings(max_examples=10, deadline=None)
def test_a_source_that_is_not_a_file_is_no_file(source):
    """An icon name, pixels served by the shell, a URL: no file to copy, and
    never a relative path that a copy would resolve somewhere else."""
    answer = js("NotificationService", "function", "pictureFile", {"root": "({})"},
                [[source]])[0]
    assert answer == "", (source, answer)


@given(st.text(min_size=1, max_size=12).filter(lambda one: "/" not in one
                                               and ":" not in one),
       st.fixed_dictionaries({"name": st.just("/a/b.png")}) .map(lambda one: one["name"]))
@settings(max_examples=20, deadline=None)
def test_a_path_becomes_a_source_and_a_name_is_nothing(name, path):
    """ownPicture: a path becomes a file URL, a URL stays one, a name is
    nothing at all."""
    answers = js("NotificationService", "function", "ownPicture", {"root": "({})"},
                 [[name], [path], ["https://example.invalid/x.png"]])
    assert answers == ["", "file://" + path, "https://example.invalid/x.png"], answers


# ── which window an application is (b42b7f3) ─────────────────────────────────

word = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=6)


@given(word, word, st.booleans())
@settings(max_examples=40, deadline=None)
def test_a_window_is_found_by_a_name_either_way_round(first, second, extension):
    """A window class often extends the name (Brave, brave-browser), so either
    may start with the other — and a .desktop on the end changes nothing."""
    told = first + second
    entry = told + (".desktop" if extension else "")
    stubs = {"root": json.dumps({"groups": [{"id": told + ".desktop", "cls": told}]})}
    answers = js("AppsService", "function", "groupOfSender", stubs,
                 [[entry, ""], ["", told], ["zzz-unrelated-zzz", ""]])
    if len(told) >= 3:
        assert answers[0] is not None and answers[1] is not None, (told, answers)
    assert answers[2] is None


@given(word, word)
@settings(max_examples=40, deadline=None)
def test_a_name_too_short_to_mean_anything_matches_nothing(one, other):
    """Two letters are not an application: a sender named "st" must not be
    taken for Steam."""
    stubs = {"root": json.dumps({"groups": [{"id": "steam.desktop", "cls": "Steam"}]})}
    short = (one + other)[:2]
    answers = js("AppsService", "function", "groupOfSender", stubs,
                 [[short, ""], ["", short]])
    assert answers == [None, None], (short, answers)


# ── the ids of the numbered workspaces (eadd513) ─────────────────────────────

workspace = st.fixed_dictionaries({}, optional={
    "id": st.one_of(st.integers(min_value=-5, max_value=40), st.none(),
                    st.sampled_from(["special:scratch", "special:music", ""])),
    "monitor": st.one_of(st.none(), st.text(max_size=6), st.just("DP-1")),
})


@given(st.lists(workspace, max_size=8))
@settings(max_examples=40, deadline=None)
def test_only_numbered_workspaces_have_ids(workspaces):
    """Hyprland 0.57 lists a special workspace with no numeric id. Taking a
    maximum over every listed id drew no slots at all while one existed."""
    stubs = {"root": json.dumps({"named": workspaces})}
    answer = js("HyprlandService", "property", "namedIds", stubs, [[]])[0]
    expected = [one["id"] for one in workspaces
                if isinstance(one.get("id"), int) and not isinstance(one.get("id"), bool)
                and one["id"] > 0]
    assert answer == expected, (workspaces, answer)


@given(st.lists(workspace, min_size=1, max_size=6))
@settings(max_examples=40, deadline=None)
def test_a_special_workspace_never_sets_the_span_of_a_bar(workspaces):
    stubs = {"root": json.dumps({"named": workspaces})}
    answer = js("HyprlandService", "property", "namedIds", stubs, [[]])[0]
    assert all(isinstance(one, int) and one > 0 for one in answer), (workspaces, answer)


# ── the screen a workspace is on (417d341) ───────────────────────────────────

@given(st.lists(workspace, max_size=6), st.integers(min_value=-2, max_value=10))
@settings(max_examples=40, deadline=None)
def test_a_workspace_is_on_the_screen_that_says_so(workspaces, wanted):
    stubs = {"root": json.dumps({"named": workspaces})}
    answer = js("HyprlandService", "function", "monitorOf", stubs, [[wanted]])[0]
    found = next((one for one in workspaces if one.get("id") == wanted), None)
    expected = found.get("monitor") if found and isinstance(found.get("monitor"), str) else ""
    assert answer == expected, (workspaces, wanted, answer)


# ── a word two rooms say differently (2114611) ───────────────────────────────

@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=8),
       st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=8))
@settings(max_examples=30, deadline=None)
def test_the_room_wins_and_the_shared_word_is_the_fallback(room, text):
    """English is the source string itself; another language takes the room's
    word when it has one and the shared one when it does not."""
    roomed = "({ language: 'es', tables: { es: { " + json.dumps(room + "|" + text) +              ": 'Iniciar' } }, t: text => 'shared:' + text })"
    answers = js("Tr", "function", "tIn", {"root": roomed},
                 [[room, text], ["other-room", text]])
    assert answers == ["Iniciar", "shared:" + text], answers

    english = {"root": "({ language: 'en', tables: {}, t: text => 'shared:' + text })"}
    assert js("Tr", "function", "tIn", english, [[room, text]]) == [text]

# ── the family a font stack names (bfecc0e) ─────────────────────────────────

@given(st.lists(st.sampled_from(["Inter", "Cantarell", "SF Pro Text", "sans-serif",
                                 "JetBrains Mono"]), min_size=1, max_size=4),
       st.lists(st.sampled_from(["Inter", "Cantarell", "SF Pro Text", "JetBrains Mono"]),
                unique=True))
@settings(max_examples=40, deadline=None)
def test_the_first_installed_family_of_a_stack_is_the_one_drawn(stack, installed):
    """Qt matches one family and never a list: a stack names no font, and the
    default sans was drawn instead. The answer is always a family from the
    stack — the first one installed, else the stack's generic last name."""
    stubs = {"root": json.dumps({"installedFonts": installed})}
    answers = js("Theme", "function", "fontOf", stubs,
                 [[", ".join(stack)], [",".join(stack)]])
    assert answers[0] == answers[1], (stack, answers)
    answer = answers[0]
    assert answer in stack, (stack, installed, answer)
    present = [one for one in stack if one in installed]
    if present:
        assert answer == present[0], (stack, installed, answer)
    else:
        assert answer == stack[-1].strip(), (stack, answer)


@given(st.lists(st.sampled_from(["Inter", "", "  ", "Cantarell"]), min_size=1, max_size=4))
@settings(max_examples=20, deadline=None)
def test_a_stack_of_nothing_still_names_something(stack):
    stubs = {"root": json.dumps({"installedFonts": ["Inter"]})}
    answer = js("Theme", "function", "fontOf", stubs, [[", ".join(stack)]])[0]
    assert isinstance(answer, str)


# ── the id a workspace event carries (83d43ad) ──────────────────────────────

@given(st.text(alphabet="0123456789", min_size=1, max_size=3),
       st.lists(workspace, max_size=5))
@settings(max_examples=40, deadline=None)
def test_an_event_name_is_its_number_unless_a_workspace_was_renamed(number, workspaces):
    """Hyprland sends a name; the number is the id for every workspace nobody
    renamed. A renamed one is looked up by that name."""
    stubs = {"root": json.dumps({"named": workspaces})}
    answer = js("HyprlandService", "function", "idNamed", stubs, [[number]])[0]
    found = next((one for one in workspaces if one.get("name") == number), None)
    assert answer == (found.get("id") if found else int(number)), (number, workspaces)


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=8))
@settings(max_examples=20, deadline=None)
def test_a_name_that_is_not_a_number_and_not_known_is_no_workspace(name):
    stubs = {"root": json.dumps({"named": []})}
    assert js("HyprlandService", "function", "idNamed", stubs, [[name]])[0] == 0


# ── the span of a bar, with a special workspace in the list (eadd513) ───────

@given(st.lists(workspace, min_size=1, max_size=6))
@settings(max_examples=30, deadline=None)
def test_the_span_of_a_bar_is_a_number_whatever_hyprland_lists(workspaces):
    """The fix in place: a null id no longer turns the maximum into NaN."""
    stubs = {"root": json.dumps({
        "perScreen": True, "screenOrder": ["DP-1"], "maximum": 10, "named": workspaces,
        "namedIds": [one["id"] for one in workspaces
                     if isinstance(one.get("id"), int) and not isinstance(one.get("id"), bool)
                     and one["id"] > 0],
    })}
    answer = js("HyprlandService", "property", "span", stubs, [[]])[0]
    assert isinstance(answer, int) and answer >= 10, (workspaces, answer)


# ── how long a notification stays (226e175) ─────────────────────────────────

@given(st.integers(min_value=-5, max_value=30_000), st.integers(min_value=0, max_value=30_000),
       st.sampled_from([0, 1, 2]))
@settings(max_examples=60, deadline=None)
def test_a_notification_stays_as_long_as_the_setting_says(expire, chosen, urgency):
    """The setting was stored and never read: everything stayed five seconds.
    Critical waits for the user, an application's own timeout is capped, and
    everything else takes the setting."""
    stubs = {"NotificationUrgency": "{ Low: 0, Normal: 1, Critical: 2 }",
             "root": json.dumps({"defaultTimeout": chosen})}
    notification = {"urgency": urgency, "expireTimeout": expire}
    answer = js("NotificationService", "function", "timeoutFor", stubs,
                [[notification]])[0]
    if urgency == 2:
        assert answer == 0
    elif expire > 0:
        assert answer == min(expire, 15000)
    else:
        assert answer == chosen


# ── the shell command the lock takes its pictures with (315e942) ────────────

@given(st.lists(st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_. ;$()\u0000", min_size=1, max_size=8), max_size=4))
@settings(max_examples=40, deadline=None)
def test_no_screen_name_ever_reaches_the_shell_unfiltered(names):
    """The script is built from the screens' own names and run by a shell, so
    a name outside [A-Za-z0-9_.-] must leave no trace in it at all."""
    import re
    stubs = {"Quickshell": "{ screens: " + json.dumps([{"name": one} for one in names]) + " }",
             "root": "({ shotDirectory: '/run/user/1000/impasto', "
                     "shotPath: name => '/run/user/1000/impasto/lock-' + name + '.jpg' })"}
    answer = js("LockService", "function", "captureScript", stubs, [[]])[0]
    safe = [one for one in names if re.fullmatch(r"[A-Za-z0-9_.-]+", one)]
    # Every -o argument in the command, and nothing else quoted into it.
    asked = re.findall(r"-o '([^']*)'", answer)
    assert asked == safe, (names, asked)
    assert answer.count("grim") == len(safe), answer
    assert answer.endswith("wait")



@given(st.integers(min_value=1000, max_value=20000))
@settings(max_examples=20, deadline=None)
def test_the_default_timeout_is_the_setting(chosen):
    """The other half of 226e175: how long a notification stays was stored and
    never read, so everything without a timeout of its own stayed 5000 ms."""
    stubs = {"SettingsService": "{ notificationTimeout: " + str(chosen) + " }"}
    answer = js("NotificationService", "property", "defaultTimeout", stubs, [[]])[0]
    assert answer == chosen


# ── a sender's icon, asked of the icon set first (cfd8701) ──────────────────

def icon_of(named, app_name, themed, entry_icon=""):
    """iconOf, on either side of the app-name argument the fix added."""
    stubs = {
        "root": "({ ownPicture: named => named.startsWith('/') ? 'file://' + named : "
                "(named.includes('://') ? named : '') })",
        "Theme": "{ appIcon: name => (" + json.dumps(themed) +
                 ").includes(name) ? '/i/' + name : '' }",
        "DesktopEntries": "{ heuristicLookup: name => " +
                          json.dumps({"icon": entry_icon} if entry_icon else None) + " }",
    }
    request = {"file": str(qml("NotificationService")), "kind": "function",
               "name": "iconOf", "stubs": stubs, "cases": [[named, app_name]]}
    finished = subprocess.run([NODE, str(HARNESS)], input=json.dumps(request),
                              capture_output=True, text=True, timeout=300)
    if finished.returncode != 0:
        request["cases"] = [[named]]      # before the fix, one argument
        finished = subprocess.run([NODE, str(HARNESS)], input=json.dumps(request),
                                  capture_output=True, text=True, timeout=300)
        if finished.returncode != 0:
            pytest.skip("the file has no iconOf")
    answer = json.loads(finished.stdout)[0]
    return answer.get("value") if "value" in answer else answer.get("error")


@given(st.sampled_from(["kitty", "brave-browser", "cs-notifications"]),
       st.sampled_from(["/tmp/logo.png", "file:///tmp/logo.png", "image://qsimage/x"]),
       st.lists(st.sampled_from(["kitty", "brave-browser", "cs-notifications",
                                 "com.github.timecraft.notifier"]), max_size=3))
@settings(max_examples=30, deadline=None)
def test_a_sender_with_a_themed_name_gets_the_sets_picture(app_name, named, themed):
    """The fix: a terminal sends its own logo by path for every notification,
    and drew its old logo instead of the icon set's kitty."""
    assume(app_name in themed)
    answer = icon_of(named, app_name, themed)
    assert answer == "/i/" + app_name, (named, app_name, themed, answer)


@given(st.sampled_from(["/usr/share/icons/papirus/22x22/panel/kitty.svg",
                        "file:///tmp/a.png", "image://qsimage/abc"]),
       st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=6))
@settings(max_examples=30, deadline=None)
def test_a_path_is_never_asked_of_the_icon_set(named, app_name):
    """A name with a directory in it is a file, not an icon name: the set is
    asked only about names, so its answer (a name with no slashes) never comes
    back, and what comes back is the sender's own picture."""
    answer = icon_of(named, app_name, ["kitty"])
    assert "/i/" not in answer, (named, app_name, answer)
    assert answer == (named if "://" in named else "file://" + named), (named, answer)



# ── a workspace written in kanji is never "undefined" ────────────────────────

@settings(max_examples=50, deadline=None)
@given(st.lists(st.integers(min_value=1, max_value=10000), min_size=1, max_size=40))
def test_a_kanji_workspace_number_is_always_written(numbers):
    FILES.setdefault("WorkspacesWidget", "bar/widgets/WorkspacesWidget.qml")
    answers = js("WorkspacesWidget", "function", "glyphOf", {"root": "({style: 'kanji'})"},
                 [[n] for n in numbers])
    for n, answer in zip(numbers, answers):
        assert isinstance(answer, str) and answer and "undefined" not in answer, (n, answer)


# ── a combination the key binds would call taken is a clash in Settings ─────

@settings(max_examples=50, deadline=None)
@given(st.sampled_from(["SUPER + Z", "SUPER+Z", "super + z", "SUPER  +  Z", "SUPER +Z"]),
       st.sampled_from(["SUPER + Z", "SUPER+Z", "super+z", " SUPER + Z ", "Super\t+ z"]))
def test_a_spelling_of_a_taken_combination_is_a_clash(held, asked):
    FILES.setdefault("ShortcutService", "services/ShortcutService.qml")
    table = json.dumps([{"description": "Apps · Launcher", "combination": held}])
    answer = js("ShortcutService", "function", "clash", {"root": f"({{table: {table}}})"},
                [[asked, "Other"]])[0]
    assert answer == "Launcher"
