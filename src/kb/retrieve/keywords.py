"""Build a bounded OR query from text; user punctuation never becomes tsquery syntax."""

import re

from kb.parse.java import identifiers

STOP = set(
    "a an the is are was were be been being to of for in on at by with from and or "
    "as this that these those i we you it its how where what which when why can could "
    "would should do does did please show me code source implementation method class".split()
)


def keyword_query(query: str) -> tuple[str, list[str]]:
    original = re.findall(r"[A-Za-z_$][\w$]*(?:[.#][A-Za-z_$][\w$]*)*|\d+", query)
    terms = []
    symbols = []
    for token in original:
        for term in [token.lower(), *identifiers(token).split()]:
            if re.fullmatch(r"[a-z0-9]+", term) and term not in STOP and term not in terms:
                terms.append(term)
        if token.lower() not in STOP and (
            token[:1].isupper()
            or any(c.isupper() for c in token[1:])
            or any(c in token for c in "_.#")
        ):
            symbol = token.lower().replace("#", ".")
            if symbol not in symbols:
                symbols.append(symbol)
    return " | ".join(terms[:64]), symbols[:16]
