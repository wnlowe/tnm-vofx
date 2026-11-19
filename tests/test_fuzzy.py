from tnm_vofx.region_tool.fuzzy import best_matches, tokenize


def test_tokenize_splits_camel_case():
    assert tokenize("LightAttack") == "light attack"


def test_tokenize_lowercases_and_strips_punctuation():
    assert tokenize("Heavy_Attack-Combo") == "heavy attack combo"


def test_word_order_insensitive_match():
    candidates = ["LightAttack", "HeavyAttack", "Dodge"]
    assert "LightAttack" in best_matches("light attack", candidates)
    assert "LightAttack" in best_matches("attack light", candidates)


def test_concatenated_word_insensitive_match():
    candidates = ["LightAttack", "HeavyAttack", "Dodge"]
    assert "LightAttack" in best_matches("lightattack", candidates)


def test_does_not_match_unrelated_candidate():
    candidates = ["LightAttack", "HeavyAttack", "Dodge"]
    assert "Dodge" not in best_matches("light attack", candidates)


def test_empty_query_returns_candidates_up_to_limit():
    candidates = ["A", "B", "C"]
    assert best_matches("", candidates, limit=2) == ["A", "B"]
