"""b2cff48 — show the night glyph for the current weather at night (#34).

The property: whether the current reading is drawn day or night follows the sun
where the reading was taken — the observation's local time against today's
sunrise and sunset — and no reading is ever called night without both times to
prove it. A missing or malformed sun stays at day. The observation's own time
is used when wttr.in sends one that parses; when it does not, this machine's
clock stands in (added later, in the code the fix introduced).
"""

from datetime import datetime as real_datetime, time

import pytest
from hypothesis import given, strategies as st
from conftest import load

weather = load("weather")

# Whole minutes: wttr.in's "%I:%M %p" carries no seconds, so a time drawn with
# them would be compared at a precision the script never sees.
clock = st.times(min_value=time(0, 0), max_value=time(23, 59)).map(
    lambda moment: moment.replace(second=0, microsecond=0))


def as_wttr(moment):
    """wttr.in's own shape: "%I:%M %p", leading zero, upper-case meridian."""
    return moment.strftime("%I:%M %p")


@st.composite
def a_reading(draw):
    sunrise, sunset, observed = draw(clock), draw(clock), draw(clock)
    current = {"localObsDateTime": "2026-01-02 " + as_wttr(observed)}
    today = {"astronomy": [{"sunrise": as_wttr(sunrise), "sunset": as_wttr(sunset)}]}
    return current, today, observed, sunrise, sunset


class frozen(real_datetime):
    """The module's clock, held still, so a fallback to it is testable."""

    moment = real_datetime(2026, 1, 2, 12, 0)

    @classmethod
    def now(cls, tz=None):
        return cls.moment


def hold_the_clock_at(moment):
    """The module's `datetime`, replaced for one call: this machine's clock."""
    weather.datetime = type("held", (frozen,), {"moment": moment})


def let_the_clock_go():
    weather.datetime = real_datetime


@given(a_reading())
def test_day_is_the_sun_being_up(one):
    current, today, observed, sunrise, sunset = one
    assert weather.daytime_now(current, today) is (sunrise <= observed < sunset)


@given(a_reading())
def test_the_answer_is_never_night_without_a_sun(one):
    """Both times or neither: a reading missing either is day."""
    current, today, _, _, _ = one
    for missing in ("sunrise", "sunset"):
        broken = {"astronomy": [dict(today["astronomy"][0])]}
        del broken["astronomy"][0][missing]
        assert weather.daytime_now(current, broken) is True
    assert weather.daytime_now(current, {"astronomy": []}) is True
    assert weather.daytime_now(current, {}) is True


@given(a_reading(), st.sampled_from(["04:xx PM", "", "not a time", "13:70 PM", "0:00"]))
def test_an_observation_that_does_not_parse_reads_this_machine_clock(one, spoiled):
    """A time wttr.in malformed falls to the clock here, not to day and not to
    a crash — the local clock is right for the place it geolocated."""
    _, today, _, sunrise, sunset = one
    held = real_datetime(2026, 1, 2, 3, 17)
    expected = sunrise <= time(held.hour, held.minute) < sunset
    hold_the_clock_at(held)
    try:
        answer = weather.daytime_now({"localObsDateTime": "2026-01-02 " + spoiled}, today)
    finally:
        let_the_clock_go()
    assert answer is expected


@given(st.text(max_size=20), st.text(max_size=20))
def test_a_body_of_any_shape_answers_boolean(body, other):
    """The card must never take the shell down: any JSON shape at all."""
    for current in ({}, {"localObsDateTime": body}, {"localObsDateTime": None},
                    {"localObsDateTime": other}):
        for today in ({}, {"astronomy": []}, {"astronomy": [{}]},
                      {"astronomy": [{"sunrise": other, "sunset": body}]}):
            assert isinstance(weather.daytime_now(current, today), bool)


# ── the glyphs the reading is drawn with ─────────────────────────────────────

@given(st.integers(min_value=-1000, max_value=10_000))
def test_every_code_has_a_glyph_and_an_icon(code):
    assert weather.glyph(code, True) != ""
    assert weather.glyph(code, False) != ""
    assert weather.icon(code, True) != ""
    assert weather.icon(code, False) != ""


@given(st.sampled_from(sorted({code for codes, _, _ in weather.GLYPHS for code in codes})),
       st.booleans())
def test_a_code_the_table_knows_answers_from_the_table(code, daytime):
    """A known code is answered by its own row, day or night, never the
    fallback the fix was about."""
    row = next(row for row in weather.GLYPHS if code in row[0])
    assert weather.glyph(code, daytime) == (row[1] if daytime else row[2])
    icons = next(row for row in weather.ICONS if code in row[0])
    assert weather.icon(code, daytime) == (icons[1] if daytime else icons[2])
