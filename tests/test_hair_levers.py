"""(round 47) A card-selecting lever that is ON and matches nothing fails loudly (r46g's BEND_ROWS matched 0 cards for a
whole round)."""
import pytest

from hifipushie import hair_cards as hc
from hifipushie import hair_cards_budget


def test_lever_matched_raises_on_zero():
    hc.LEVER_MATCHES.clear()
    assert hair_cards_budget.lever_matched("x", 3, 10) == 3
    with pytest.raises(hair_cards_budget.LeverMatchedNothing):
        hair_cards_budget.lever_matched("x", 0, 10)
    assert hc.LEVER_MATCHES["x"] == [(3, 10), (0, 10)]
    hair_cards_budget.lever_matched("x", 0, 0)  # an empty population (e.g. a short cut has no tail) is not a dead filter
