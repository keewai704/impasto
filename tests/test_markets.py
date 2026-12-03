"""The sparkline a coin is drawn with ends on its latest price exactly once."""

from hypothesis import given, strategies as st

from conftest import load

markets = load("markets")


@given(st.lists(st.integers(), max_size=200))
def test_the_thinned_series_ends_on_the_last_price_once(series):
    kept = markets.thinned(list(range(len(series))))
    if not series:
        assert kept == []
        return
    assert kept[-1] == len(series) - 1
    assert kept == sorted(set(kept))
    assert kept[:-1] == list(range(0, len(series) - 1, markets.STRIDE))[:len(kept) - 1]
