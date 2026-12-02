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

# Autocomplete lists are loose so partly typed queries still find things; a
# suggestion made with nobody typing (from a marker's name) has to be closer.
DEFAULT_THRESHOLD = 40
SUGGESTION_THRESHOLD = 60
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
    aliases: dict[str, str] | None = None,
) -> list[str]:
    """The candidates that best match `query`, best first.

    aliases maps extra names to a candidate: they're searched too but never
    listed, so {"Healthy Jog": "Healthy Medium"} makes "jog" find "Healthy Medium".
    """
    if not query.strip() or not candidates:
        return list(dict.fromkeys(candidates))[:limit]

    listed = set(candidates)
    # Every searchable name -> the candidate it stands for.
    names = {candidate: candidate for candidate in candidates}
    for alias, candidate in (aliases or {}).items():
        if candidate in listed:
            names.setdefault(alias, candidate)

    normalized_query = tokenize(query)
    # rapidfuzz's process.extract, given a {key: value} mapping as choices, returns
    # (value, score, key) tuples -- the key here is the original (un-normalized)
    # name, which maps back to the candidate we hand to the UI.
    normalized_names = {name: tokenize(name) for name in names}

    scored = process.extract(
        normalized_query,
        normalized_names,
        scorer=_combined_score,
        limit=None,
    )
    matches: list[str] = []
    for _value, score, name in scored:  # best first: a candidate's first hit is its best
        candidate = names[name]
        if score >= threshold and candidate not in matches:
            matches.append(candidate)
            if len(matches) == limit:
                break
    return matches
