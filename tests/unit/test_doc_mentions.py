import re
import time

from kb.parse.doc_mentions import MentionIndex, extract_doc_mentions


def _reference_mentions(content: str, valid_keys: set[str], self_key: str | None = None):
    return sorted(
        key
        for key in valid_keys
        if key != self_key and re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", content)
    )


def test_exact_equivalence_across_punctuation_spaces_and_overlaps():
    valid_keys = {
        "java:com.acme.Owner",
        "java:com.acme.Owner#getTelephone()",
        "api:GET /owners/{ownerId}",
        "py:pkg.Owner",
        "py:pkg.Owner.save",
        "kt:app/Main.kt#Main.run(String)",
        "table:PUBLIC.OWNERS",
        "doc:repo:README.md#Intro",
    }
    samples = [
        "Calls `java:com.acme.Owner#getTelephone()` and `api:GET /owners/{ownerId}`.",
        "Prefix overlap: py:pkg.Owner.save also mentions py:pkg.Owner!",
        "Boundary rejection: xjava:com.acme.Owner and py:pkg.Owner_extra and table:PUBLIC.OWNERS2.",
        "(kt:app/Main.kt#Main.run(String))x vs (kt:app/Main.kt#Main.run(String)).",
    ]
    index = MentionIndex(valid_keys)
    for sample in samples:
        expected = _reference_mentions(sample, valid_keys, self_key="doc:repo:README.md#Intro")
        assert index.find_in(sample, self_key="doc:repo:README.md#Intro") == expected
        assert (
            extract_doc_mentions(sample, valid_keys, self_key="doc:repo:README.md#Intro")
            == expected
        )


def test_self_key_excluded():
    keys = {"doc:r:a.md#Top", "java:p.A"}
    assert extract_doc_mentions(
        "See doc:r:a.md#Top and java:p.A", keys, self_key="doc:r:a.md#Top"
    ) == ["java:p.A"]


def test_mention_index_scales_sublinearly_over_large_symbol_sets():
    valid_keys = {f"java:com.acme.mod{i // 50}.Service{i}#op(String)" for i in range(5000)}
    docs = [
        f"Guide {d}: calls `java:com.acme.mod0.Service{d}#op(String)` in production."
        for d in range(50)
    ]
    start = time.perf_counter()
    index = MentionIndex(valid_keys)
    total = sum(len(index.find_in(doc)) for doc in docs)
    elapsed = time.perf_counter() - start
    assert total == 50
    assert elapsed < 0.5
