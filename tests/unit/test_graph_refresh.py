"""Graph refresh should be sensitive to symbol visibility, not file churn."""

from kb.parse.graph_refresh import extra_graph_paths
from kb.parse.registry import ParserRegistry


def parse(documents):
    registry = ParserRegistry(documents=documents)
    return [
        chunk
        for path, text in documents.items()
        for chunk in registry.parse("demo", path, text, "abc")[0]
    ]


def test_only_docs_with_an_exact_added_or_removed_target_are_revisited():
    retained = {
        "guide.md": "# Guide\njava:demo.B\n",
        "other.md": "# Other\njava:demo.BExtra\n",
        "Unrelated.java": "package demo; class Unrelated {}",
    }
    documents = {**retained, "B.java": "package demo; class B {}"}
    before, after = parse(retained), parse(documents)
    assert extra_graph_paths("demo", documents, before, after, {"B.java"}) == {"guide.md"}
    assert extra_graph_paths("demo", retained, after, before, {"B.java"}) == {"guide.md"}
    assert extra_graph_paths("demo", documents, before, after, {"B.java", "guide.md"}) == set()

    # A second provider of the same natural key keeps the mention valid after a deletion.
    duplicate = parse({"copy/B.java": documents["B.java"]})
    assert extra_graph_paths("demo", documents, after + duplicate, after, {"copy/B.java"}) == set()


def test_only_the_caller_acquires_a_link_when_a_config_prefix_appears():
    retained = {
        "A.java": (
            "package demo; import org.springframework.beans.factory.annotation.Value;"
            'class A { @Value("${payment.timeout}") int timeout; }'
        ),
        "Other.java": "package demo; class Other {}",
    }
    documents = {**retained, "application.yml": "payment:\n  timeout: 10\n"}
    assert extra_graph_paths(
        "demo", documents, parse(retained), parse(documents), {"application.yml"}
    ) == {"A.java"}
