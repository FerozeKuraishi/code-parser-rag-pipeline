"""M7 acceptance: the registry pins acme-pay to v2, so vendor answers come from v2, not v3."""

import shutil
from pathlib import Path

import pytest
from test_ingestion import CountingEmbedder, pipeline  # noqa: F401

from kb.ingest import ingest_repo
from kb.retrieve.hybrid import search_code
from kb.retrieve.symbols import get_symbol, get_vendor_integration

pytestmark = pytest.mark.integration
CORPUS = Path(__file__).parents[2] / "corpus"
V3 = "vendor:acme-pay:v3:openapi#POST /v3/payment-intents"
QUESTION = "How do we charge a card with acme-pay and which error codes can it return?"


class QueryVector:
    def embed_query(self, query):
        return [1.0] + [0.0] * 1023


@pytest.fixture
def vendor_index(pipeline):  # noqa: F811
    cfg, source, git, repo = pipeline
    cfg.generate.summaries_enabled = False
    for relative in ("vendor", "registry", "adapters"):
        shutil.copytree(CORPUS / relative, repo / "corpus" / relative)
    git("add", ".")
    git("commit", "-m", "vendor corpus")
    result = ingest_repo(cfg, "fixture", embedder=CountingEmbedder(), source=source)
    return cfg, result


@pytest.mark.parametrize("mode", ["keyword", "hybrid", "vector"])
def test_vendor_search_returns_pinned_v2_docs_not_v3(vendor_index, mode):
    cfg, _ = vendor_index
    hits = search_code(
        cfg,
        QUESTION,
        groups=["team"],
        mode=mode,
        embedder=QueryVector(),
        k=20,
        source_types=["vendor"],
    )
    keys = {hit.nkey for hit in hits}
    assert any(key.startswith("vendor:acme-pay:v2:") for key in keys)
    assert not any(key.startswith("vendor:acme-pay:v3:") for key in keys)
    # v3 is indexed and reachable by key; it is only excluded from ranked answers.
    assert get_symbol(cfg, V3, groups=["team"]).parts


def test_vendor_integration_lists_pinned_docs_adapter_and_network_path(vendor_index):
    cfg, result = vendor_index
    integration = get_vendor_integration(cfg, "acme-pay", groups=["team"])
    assert [item.nkey for item in integration.registry] == ["integration:acme-pay"]
    assert integration.versions == ["v2"]
    docs = {doc.nkey for doc in integration.docs}
    assert "vendor:acme-pay:v2:openapi#POST /v2/charges" in docs
    assert "vendor:acme-pay:v2:error-codes#Acme Pay v2 Error Codes/Charge errors/table-1" in docs
    assert not any(":v3:" in key for key in docs)
    assert [link.nkey for link in integration.adapters] == [
        "java:com.example.payments.AcmePayAdapter"
    ]
    assert integration.adapters[0].citation.startswith(
        f"fixture@{result.commit_sha}:corpus/adapters/"
    )
    assert integration.network_paths == [
        "net:payments-service -> egress-proxy -> api.acme-pay.example:443"
    ]
    hidden = get_vendor_integration(cfg, "acme-pay", groups=["nobody"])
    # Edges carry no ACL, so nothing derived from them may leak without the visible entry.
    assert hidden.registry == hidden.docs == hidden.adapters == []
    assert hidden.versions == hidden.network_paths == []
