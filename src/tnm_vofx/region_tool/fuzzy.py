"""Word-order- and camelCase-insensitive fuzzy matching for the autocomplete fields.

"light attack", "attack light", and "LightAttack" must all surface a stored
value of "LightAttack". Strategy: split on camelCase/PascalCase boundaries and
punctuation, lowercase, then score with rapidfuzz's token_sort_ratio so token
order doesn't matter.
"""

import re

from rapidfuzz import fuzz, process

_CAMEL_BOUNDARY = re.compile(r"(?<!^)(?=[A-Z])")
_SEPARATORS = re.compile(r"[\s_\-/]+")

DEFAULT_THRESHOLD = 60
DEFAULT_LIMIT = 8


def tokenize(value: str) -> str:
    split = _CAMEL_BOUNDARY.sub(" ", value)
    split = _SEPARATORS.sub(" ", split)
    return split.lower().strip()


def _combined_score(s1: str, s2: str, processor=None, score_cutoff=None) -> float:
    # token_sort_ratio handles word-order variation ("light attack" vs "attack
    # light"); a plain ratio on the space-stripped forms handles the query being
    # typed as one run-on word ("lightattack") with no word boundaries at all.
    token_score = fuzz.token_sort_ratio(s1, s2)
    compact_score = fuzz.ratio(s1.replace(" ", ""), s2.replace(" ", ""))
    return max(token_score, compact_score)


def best_matches(
    query: str,
    candidates: list[str],
    *,
    limit: int = DEFAULT_LIMIT,
    threshold: float = DEFAULT_THRESHOLD,
) -> list[str]:
    if not query.strip() or not candidates:
        return list(dict.fromkeys(candidates))[:limit]

    normalized_query = tokenize(query)
    # rapidfuzz's process.extract, given a {key: value} mapping as choices, returns
    # (value, score, key) tuples -- the key here is the original (un-normalized)
    # candidate string, which is what we want to hand back to the UI.
    normalized_candidates = {candidate: tokenize(candidate) for candidate in candidates}

    scored = process.extract(
        normalized_query,
        normalized_candidates,
        scorer=_combined_score,
        limit=limit,
    )
    return [original_key for _value, score, original_key in scored if score >= threshold]
