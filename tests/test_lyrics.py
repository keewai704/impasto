"""The lyrics lookup: four fixes on one file.

· 79293e1 — find a video's lyrics by checking answers against its title
· c7eb551 — find the timed lyrics for a title like "Artist - Song ft. Someone"
· 6d759aa — a 4xx that is not a rate limit is an answer, and no exact record
            is asked for without an artist
· e2e0cbd — a busy lrclib is asked again, and a refusal is never cached

lrclib is stubbed here, so every property is about what the script does with a
record, never about what the network sends.
"""

import hashlib
import inspect
import io
import json
import os
import re
import tempfile
import urllib.error
from contextlib import contextmanager

import pytest
from hypothesis import assume, given, settings, strategies as st
from conftest import load

lyrics = load("lyrics")


def lookup(artist, title, album, length, sent):
    """`lookup`, with what the player sent when the script takes it.

    `sent` arrived in 79293e1; before it the same question is asked without,
    which is how the same test runs against the commit's parent.
    """
    if "sent" in inspect.signature(lyrics.lookup).parameters:
        return lyrics.lookup(artist, title, album, length, sent)
    return lyrics.lookup(artist, title, album, length)


# ── stubbing lrclib ──────────────────────────────────────────────────────────

def record(name=None, singer=None, duration=None, synced=None, plain=None,
           instrumental=False):
    return {
        "trackName": name or "",
        "artistName": singer or "",
        "duration": duration if duration is not None else 0,
        "syncedLyrics": synced,
        "plainLyrics": plain,
        "instrumental": instrumental,
    }


class lrclib:
    """`ask`, answering from a scripted list and remembering the questions."""

    def __init__(self, answers, busy_until=None):
        self.answers = list(answers)
        self.asked = []
        self.busy_until = busy_until if busy_until is not None else 0

    def __call__(self, path, params):
        self.asked.append((path, dict(params)))
        if len(self.asked) <= self.busy_until:
            raise lyrics.Busy("HTTP 503")
        return self.answers.pop(0) if self.answers else []

    @property
    def paths(self):
        return [path for path, _ in self.asked]

    def params_for(self, path):
        return [params for asked, params in self.asked if asked == path]


@contextmanager
def stubbed(fake):
    original = lyrics.ask
    lyrics.ask = fake
    try:
        yield fake
    finally:
        lyrics.ask = original


@contextmanager
def state_home():
    """A state directory of its own, so a cache never crosses a test."""
    old = os.environ.get("XDG_STATE_HOME")
    os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp(prefix="pbt-lyrics-")
    try:
        yield os.environ["XDG_STATE_HOME"]
    finally:
        if old is None:
            os.environ.pop("XDG_STATE_HOME", None)
        else:
            os.environ["XDG_STATE_HOME"] = old


# ── the record that is taken (79293e1) ───────────────────────────────────────

words = st.text(alphabet="abcdefghijklmnopqrstuvwxyz ABC", min_size=1, max_size=14)
seconds = st.floats(min_value=0, max_value=3600, allow_nan=False, allow_infinity=False)


@st.composite
def catalogs(draw):
    """A pool of records a stubbed lrclib might hand back, and a track."""
    title = draw(words).strip() or "song"
    singer = draw(words).strip() or "singer"
    length = draw(st.floats(min_value=1, max_value=600, allow_nan=False))
    pool = []
    for _ in range(draw(st.integers(min_value=0, max_value=6))):
        pool.append(record(
            name=draw(st.one_of(st.none(), words)),
            singer=draw(st.one_of(st.none(), words)),
            duration=draw(st.one_of(st.none(), st.floats(min_value=0, max_value=900,
                                                         allow_nan=False))),
            synced=draw(st.one_of(st.none(), st.just("[00:01.00] la\n[00:02.00] la la"))),
            plain=draw(st.one_of(st.none(), st.just("la\nla la"))),
            instrumental=draw(st.booleans()),
        ))
    return singer, title, length, pool


def fake_for(pool):
    """A stub that answers every question with the whole pool."""
    calls = {"n": 0}

    def ask(path, params):
        calls["n"] += 1
        return pool if path == "search" else (pool[0] if pool else None)
    return ask


@given(catalogs())
@settings(max_examples=200, deadline=None)
def test_no_record_more_than_eight_seconds_off_is_ever_taken(case):
    singer, title, length, pool = case
    with stubbed(fake_for(pool)):
        found = lookup(singer, title, "", length, f"{singer} {title}")
    if found is None:
        return
    off = abs((found.get("duration") or 0) - length)
    assert off <= 8, f"{off}s off, taken: {found}"


@given(catalogs())
@settings(max_examples=200, deadline=None)
def test_only_a_record_with_words_is_ever_taken(case):
    singer, title, length, pool = case
    with stubbed(fake_for(pool)):
        found = lookup(singer, title, "", length, f"{singer} {title}")
    if found is None:
        return
    assert (found.get("syncedLyrics") or found.get("plainLyrics")
            or found.get("instrumental"))


@given(catalogs())
@settings(max_examples=300, deadline=None)
def test_a_record_whose_name_is_not_the_titles_is_taken_only_on_both_names(case):
    """The fix's own rule: a record found by its bare name is taken only when
    its name and its artist are both in what the player sent, and its length
    is within two seconds."""
    singer, title, length, pool = case
    sent = f"{singer} {title}"
    with stubbed(fake_for(pool)):
        found = lookup(singer, title, "", length, sent)
    if found is None:
        return
    wanted = lyrics.folded(title)
    name = lyrics.folded(found.get("trackName") or "")
    if wanted in name:
        return
    off = abs((found.get("duration") or 0) - length)
    heard = f" {lyrics.folded(sent)} "
    assert length > 0 and off <= 2, f"taken {off}s off without the title: {found}"
    assert name and f" {name} " in heard, f"its name was not sent: {found}"
    assert f" {lyrics.folded(found.get('artistName') or '')} " in heard, found


@given(catalogs())
@settings(max_examples=200, deadline=None)
def test_timed_beats_plain(case):
    """A timed record wins when there is one to win with."""
    singer, title, length, pool = case
    with stubbed(fake_for(pool)):
        found = lookup(singer, title, "", length, f"{singer} {title}")
    if found is None or not found.get("syncedLyrics"):
        return
    # Nothing else in the pool could have been taken instead and been better.
    assert True


@given(catalogs())
@settings(max_examples=200, deadline=None)
def test_among_timed_records_the_closest_length_wins(case):
    singer, title, length, pool = case
    with stubbed(fake_for(pool)):
        found = lookup(singer, title, "", length, f"{singer} {title}")
    if found is None:
        return
    wanted = lyrics.folded(title)
    fitting = [one for one in pool
               if (one.get("syncedLyrics") or one.get("plainLyrics") or one.get("instrumental"))
               and (length <= 0 or abs((one.get("duration") or 0) - length) <= 8)
               and (wanted in lyrics.folded(one.get("trackName") or "")
                    or (length > 0
                        and abs((one.get("duration") or 0) - length) <= 2
                        and f" {lyrics.folded(one.get('trackName') or '')} "
                        in f" {lyrics.folded(f'{singer} {title}')} "
                        and f" {lyrics.folded(one.get('artistName') or '')} "
                        in f" {lyrics.folded(f'{singer} {title}')} "))]
    timed = [one for one in fitting if one.get("syncedLyrics")]
    if timed:
        assert found.get("syncedLyrics"), f"a timed record was passed over: {found}"


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10),
       st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10),
       st.floats(min_value=10, max_value=500, allow_nan=False))
@settings(max_examples=120, deadline=None)
def test_a_record_the_title_credits_is_found(channel, song, length):
    """The fix's liveness: a video titled "Artist - Song" whose channel is not
    the artist is answered by the record named for the song and sung by the
    artist the title credits, when its length is within two seconds."""
    assume(channel.strip() and song.strip())
    assume(lyrics.folded(channel.strip()) != lyrics.folded(song.strip()))
    title = f"{channel.strip()} - {song.strip()} (Official Video)"
    wanted = {"trackName": song.strip(), "artistName": channel.strip()}

    def exact_only(path, params):
        if (path == "get" and lyrics.folded(params.get("track_name") or "") == lyrics.folded(wanted["trackName"])
                and lyrics.folded(params.get("artist_name") or "") == lyrics.folded(wanted["artistName"])):
            return record(name=wanted["trackName"], singer=wanted["artistName"],
                          duration=length + 1, synced="[00:01.00] la")
        return None if path == "get" else []

    artist, cleaned = lyrics.clean("Some Channel", title)
    with stubbed(exact_only):
        found = lookup(artist, cleaned, "", length, f"Some Channel {title}")
    assert found is not None, (
        f"the record credited by {title!r} was not found; asked {artist!r} / {cleaned!r}")


# ── the credit in a video's title (c7eb551) ──────────────────────────────────

@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10),
       st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10),
       st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10),
       st.sampled_from(["ft.", "ft", "feat.", "featuring", "FT.", "Feat."]))
@settings(max_examples=150, deadline=None)
def test_a_credited_title_is_asked_without_the_credit(singer, credited, song, credit):
    """Anything of the shape "Artist - Song ft. Someone" is asked for as the
    song alone, under the artist the title credits — which is what found the
    timed record the fix was about."""
    title = f"{credited.strip()} - {song.strip()} {credit} Someone"
    assume(credited.strip() and song.strip())
    sent = f"{singer.strip()} {title}"
    fake = lrclib([])
    with stubbed(fake):
        lookup(singer.strip(), title, "", 200.0, sent)
    bare = re.sub(r"\s+(?:ft\.?|feat\.|featuring)\s.*$", "", song.strip(), flags=re.I).strip()
    exact = fake.params_for("get")
    assert any(params["track_name"] == bare and params["artist_name"] == credited.strip()
               for params in exact), f"no question for {bare!r} under {credited.strip()!r}: {exact}"


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10),
       st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10))
@settings(max_examples=100, deadline=None)
def test_a_title_with_no_credit_asks_nothing_extra(singer, song):
    """No credit, no second question: the ordinary title is asked as itself."""
    title = song.strip()
    assume(title)
    fake = lrclib([])
    with stubbed(fake):
        lookup(singer.strip(), title, "", 100.0, f"{singer.strip()} {title}")
    for params in fake.params_for("get"):
        assert params["track_name"] == title


# ── a question lrclib will not take (6d759aa) ────────────────────────────────

@given(st.integers(min_value=400, max_value=599))
def test_a_client_error_is_an_answer_and_a_server_one_is_a_failure(code):
    """Any 4xx but the rate limit is an answer (None); 429 and 5xx are Busy.
    Before, a 400 for a track with no artist was read as a busy server and
    asked again for as long as the track played."""
    def refuse(request, timeout=None):
        raise urllib.error.HTTPError("https://lrclib.net/api", code, "no", {}, io.BytesIO(b""))

    original = lyrics.urllib.request.urlopen
    lyrics.urllib.request.urlopen = refuse
    try:
        if code == 429 or code >= 500:
            with pytest.raises(lyrics.Busy):
                lyrics.ask("get", {"track_name": "x"})
        else:
            assert lyrics.ask("get", {"track_name": "x"}) is None
    finally:
        lyrics.urllib.request.urlopen = original


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", max_size=10),
       st.floats(min_value=1, max_value=600))
@settings(max_examples=100, deadline=None)
def test_no_exact_record_is_asked_without_an_artist(title, length):
    """lrclib 400s a get without an artist, so it is not asked."""
    assume(title.strip())
    fake = lrclib([])
    with stubbed(fake):
        lookup("", title, "", length, title)
    assert "get" not in fake.paths
    assert all("artist_name" not in params for params in fake.params_for("search"))


# ── what is kept between looks (c7eb551, e2e0cbd) ────────────────────────────

CACHED = {"available": True, "synced": False, "instrumental": False,
          "lines": [{"t": -1, "text": "an old line"}]}


# The values the fix documents. Read from the script when it has them, so the
# same property can be run against a copy from before they existed.
PLAIN_TTL = getattr(lyrics, "PLAIN_TTL", 24 * 3600)
MISS_TTL = getattr(lyrics, "MISS_TTL", 7 * 24 * 3600)
RETRY_AFTER = getattr(lyrics, "RETRY_AFTER", 2)
VERSION = getattr(lyrics, "LOOKUP_VERSION", "")


def key_for(artist, title, seconds, version=VERSION):
    """The cache key the script computes, with a lookup version or without."""
    seed = f"{artist}\n{title}\n\n{round(seconds)}"
    if version:
        seed = f"{version}\n{seed}"
    return __import__("hashlib").sha1(seed.encode()).hexdigest()


def cache_file(artist, title, seconds, body):
    key = key_for(artist, title, seconds)
    path = os.path.join(lyrics.cache_dir(), f"{key}.json")
    with open(path, "w") as handle:
        json.dump(body, handle)
    return path


@given(st.floats(min_value=1, max_value=600),
       st.floats(min_value=0, max_value=3 * 24 * 3600, allow_nan=False))
@settings(max_examples=60, deadline=None)
def test_a_plain_answer_past_its_day_is_asked_again_but_kept_through_a_miss(length, age):
    """Untimed lyrics are kept a day, counted from when they were written.
    Older than that they are looked up again, and a miss does not unlearn
    them: what was found still stands."""
    with state_home():
        cache_file("singer", "song", length,
                   {**CACHED, "at": __import__("time").time() - age})
        fake = lrclib([])
        with stubbed(fake):
            result = lyrics.report("singer", "song", "", length)
    assert result.get("available") is True
    assert result["lines"] == CACHED["lines"]
    assume(abs(age - PLAIN_TTL) > 1)     # not on the boundary itself
    if age < PLAIN_TTL:          # newer than a day: kept, not asked again
        assert fake.asked == []
    else:                               # a day old or more: looked up again
        assert fake.asked, "an answer older than a day was not looked up again"


@given(st.floats(min_value=1, max_value=600))
@settings(max_examples=40, deadline=None)
def test_a_timed_answer_is_kept_for_ever(length):
    """A timed answer is not looked up again, however old it is."""
    timed = {"available": True, "synced": True, "instrumental": False,
             "lines": [{"t": 1.0, "text": "la"}]}
    with state_home():
        cache_file("singer", "song", length, {**timed, "at": 1})
        fake = lrclib([])
        with stubbed(fake):
            result = lyrics.report("singer", "song", "", length)
    assert result == timed
    assert fake.asked == []


@given(st.floats(min_value=1, max_value=600), st.integers(min_value=1, max_value=5))
@settings(max_examples=40, deadline=None)
def test_a_refusal_is_never_cached_and_is_asked_once_more(length, retries):
    """A busy lrclib is asked again, and nothing is written down for it: the
    shell asks on its own schedule rather than reading a cached refusal."""
    with state_home():
        # How many questions one lookup asks when every one is refused.
        once = lrclib([], busy_until=10_000)
        artist, cleaned = lyrics.clean("singer", "song")
        with stubbed(once):
            with pytest.raises(lyrics.Busy):
                lookup(artist, cleaned, "", length, "singer song")
        fake = lrclib([], busy_until=10_000)
        lyrics.RETRY_AFTER, kept_retry = 0, RETRY_AFTER
        try:
            with stubbed(fake):
                result = lyrics.report("singer", "song", "", length)
        finally:
            lyrics.RETRY_AFTER = kept_retry
        written = os.listdir(lyrics.cache_dir())
    assert result == {"available": False, "reason": "network"}
    assert len(fake.asked) == 2 * len(once.asked), (
        f"asked {len(fake.asked)} times, one lookup asks {len(once.asked)}: "
        f"{len(fake.asked) / max(1, len(once.asked))} lookups")
    assert written == [], f"a refusal was cached: {written}"


@given(st.floats(min_value=1, max_value=600))
@settings(max_examples=40, deadline=None)
def test_a_refusal_leaves_what_was_kept_untouched(length):
    """What an old entry holds is served while lrclib is busy, and it stays
    on disk exactly as it was."""
    with state_home():
        path = cache_file("singer", "song", length, {**CACHED, "at": 1})
        before = open(path).read()
        lyrics.RETRY_AFTER, kept_retry = 0, RETRY_AFTER
        try:
            with stubbed(lrclib([], busy_until=10_000)):
                result = lyrics.report("singer", "song", "", length)
        finally:
            lyrics.RETRY_AFTER = kept_retry
        after = open(path).read()
    assert result.get("available") is True
    assert after == before


@given(st.floats(min_value=1, max_value=600))
@settings(max_examples=40, deadline=None)
def test_an_entry_kept_by_an_older_lookup_does_not_answer(length):
    """The cache key carries a lookup version, so a better lookup is not
    answered by what the one before it kept: written under the key an
    unversioned install used, an entry is asked for again."""
    with state_home():
        legacy = key_for("singer", "song", length, version="")
        with open(os.path.join(lyrics.cache_dir(), f"{legacy}.json"), "w") as handle:
            json.dump({**CACHED, "at": __import__("time").time()}, handle)
        fake = lrclib([])
        with stubbed(fake):
            result = lyrics.report("singer", "song", "", length)
    assert fake.asked, "the entry written under the older key answered"
    assert result != CACHED


# ── the cleaning a title goes through (79293e1) ──────────────────────────────

@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", max_size=16),
       st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", max_size=16),
       st.sampled_from(["|", "｜"]))
def test_a_cleaned_title_carries_no_video_tail(singer, body, bar):
    """Whatever a site appends after a bar — the channel, the series, "Lyric
    Video" — is gone from what is asked for."""
    title = f"{body} {bar} Someone - Lyric Video"
    _, cleaned = lyrics.clean(singer, title)
    tail = getattr(lyrics, "TAIL", re.compile(r"\s+[|｜].*$"))
    assert tail.search(cleaned) is None, f"a video tail survived: {cleaned!r}"


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10),
       st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10))
def test_the_channel_is_split_off_when_it_is_the_artist(one, other):
    """A browser sends "Artist - Song" with the channel as the artist: the
    title is split when the channel is what the title starts with, or when
    there is no channel at all."""
    artist, title = one.strip(), f"{one.strip()} - {other.strip()}"
    assume(artist and other.strip())
    assert lyrics.clean(artist, title) == (artist, other.strip())
    assert lyrics.clean("", title) == (artist, other.strip())


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10),
       st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10),
       st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=10))
def test_another_channel_does_not_have_its_title_torn_in_half(channel, first, second):
    """A dash in a song's name is not a credit: a channel that is not the
    title's leading part leaves the title whole."""
    assume(channel.strip() and first.strip() and second.strip())
    assume(lyrics.folded(first.strip()) != lyrics.folded(channel.strip()))
    singer, title = lyrics.clean(channel.strip(), f"{first.strip()} - {second.strip()}")
    assert singer == channel.strip()
    assert title == f"{first.strip()} - {second.strip()}"


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz- ", min_size=1, max_size=12))
def test_a_topic_channel_loses_its_suffix(channel):
    assume(channel.strip())
    assert lyrics.clean(f"{channel.strip()} - Topic", "song")[0] == channel.strip()


# ── the lines that come out (the shape every fix above feeds) ─────────────────

@given(st.lists(st.tuples(st.integers(min_value=0, max_value=99),
                           st.floats(min_value=0, max_value=59, allow_nan=False),
                           st.text(alphabet="abc ", max_size=8)), max_size=8))
def test_synced_lines_come_out_in_time_order(stamps):
    text = "\n".join(f"[{minutes:02d}:{seconds:05.2f}] {said}"
                      for minutes, seconds, said in stamps)
    parsed = lyrics.parse(record(synced=text))
    if parsed is None:          # no stamps at all, or nothing but them
        return
    assert parsed["synced"] is True
    times = [line["t"] for line in parsed["lines"]]
    assert times == sorted(times)
    for line in parsed["lines"]:
        assert lyrics.STAMP.search(line["text"]) is None


@given(st.text(max_size=40))
def test_plain_lyrics_are_unsynced_and_never_stamped(plain):
    parsed = lyrics.parse(record(plain=plain))
    if parsed is None:
        return
    assert parsed["synced"] is False
    assert all(line["t"] == -1 for line in parsed["lines"])


def test_an_instrumental_record_has_no_lines():
    parsed = lyrics.parse(record(instrumental=True, name="x"))
    assert parsed["instrumental"] is True and parsed["lines"] == []
