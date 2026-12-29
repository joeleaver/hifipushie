"""find_tool's pin for a block-in head: a feature of it leads with the hand step, a start with the start (C458)."""


from hifipushie import head_route


def test_a_feature_of_a_block_in_head_leads_with_the_hand_step_and_a_start_with_the_start():
    s = {"block_in_start": 1.0, "block_in_step": 0.2, "face_ruler": 0.1, "build_forms": 0.9}
    lead = lambda q: max(head_route.pin_block_in(q, s).items(), key=lambda kv: kv[1])[0]  # noqa: E731
    assert lead("fit the nose and mouth of my block-in head to the photos") == "block_in_step"
    assert sorted(head_route.pin_block_in("move the nose of my block-in head", s).items(), key=lambda kv: -kv[1])[1][0] == "face_ruler"
    assert lead("start a block-in of a person from photos") == "block_in_start"
    assert lead("make this head from the references") == "block_in_start"
    assert head_route.pin_block_in("lay the brows and sockets of the reference on my block-in", s) == s  # (any model's block-out)
    assert head_route.pin_block_in("the nose of the hair on my block-in head", s) == s  # (another domain is named)
