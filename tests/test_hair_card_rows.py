"""Hair card tiers (hair_cards_clumps.clump_cards) fit their budgets.json triangle budgets, back faces counted."""

from hifipushie import hair_clumps_cut
from test_hair_clumps import C, S, _groom


def test_every_tier_fits_its_drawn_budget_back_faces_counted():
    """(c13, coordinator 2026-10-19) a tier's budgets.json hair_cards DEFAULT (tier_triangles) counts CARD FACES (one
    side); its DRAWN triangles (the cap once, every other triangle twice when cards export their back faces) stay within
    the tier's role's RANGE maximum (hero 50k, main_npc 20k, secondary_npc 8k, crowd 1.5k). Both hold for the cards
    fitted to card_allowance, and the binding one is met within a card's triangles when cards are plentiful."""
    from hifipushie import hair_cards as hc
    from hifipushie import hair_cards_budget
    from hifipushie import hair_job
    from hifipushie import hair
    assert {t: hair_job.tier_drawn_max(t) for t in hair.CARD_TIERS} == {"hero": 50000, "main": 20000, "npc": 8000, "far": 1500}
    D, locks = _groom()
    for tier in hair.CARD_TIERS:
        budget, dmax = hair.tier_triangles(tier), hair_job.tier_drawn_max(tier)
        S_ = {**hc.STRANDS, **S, **{k: v for k, v in hair_job.tier_settings(tier).items() if k not in ("triangles", "cap_step", "cap")}}
        cards = hair_clumps_cut.cut(D, locks, C, S_, None, 0, triangles=budget)
        assert cards, tier
        for bf in (True, False):
            cap, other = budget // 10, 40
            f, fixed, allow = hair_job.card_allowance(budget, cap, other, back_faces=bf, drawn_max=dmax)
            assert f == (2 if bf else 1)
            # the arithmetic: the allowance meets the tighter of the two limits exactly
            assert allow == max(min(budget - cap - other, (dmax - cap - f * other) // f), 200), (tier, bf, allow)
            keep, seg, info = hair_cards_budget.fit_budget(cards, S_, allow)
            n = hair_cards_budget.triangles(keep, S_, seg)
            faces, drawn = cap + other + n, cap + f * (other + n)
            assert faces <= budget, (tier, bf, faces, budget)
            assert drawn <= dmax, (tier, bf, drawn, dmax)
    # legacy (drawn_max None): the budget itself counts drawn triangles (c10 / c11 callers)
    assert hair_job.card_allowance(25000, 2000, 100, back_faces=True) == (2, 2200, 11400)
