import shutil
from pathlib import Path

import pytest

from kb.parse.pdf import pdf_to_markdown
from kb.parse.registry import ParserRegistry, snapshot_documents
from kb.parse.vendor import RegistryChunker, VendorChunker, vendor_parts

CORPUS = Path(__file__).parents[2] / "corpus"
OPENAPI = "corpus/vendor/acme-pay/v2/openapi.yaml"
PDF = "corpus/vendor/acme-pay/v2/error-codes.pdf"
REGISTRY = "corpus/registry/acme-pay.yaml"


def read(path):
    return (CORPUS.parent / path).read_text(encoding="utf-8")


def test_vendor_paths_need_vendor_version_and_document():
    assert vendor_parts(OPENAPI) == ("acme-pay", "v2", "openapi")
    assert vendor_parts("vendor/acme-pay/v3.1/guide.md") == ("acme-pay", "v3.1", "guide")
    for bad in (
        "corpus/vendor/acme-pay/openapi.yaml",
        "corpus/vendor/Acme/v2/a.yaml",
        "corpus/vendors/acme-pay/v2/a.yaml",
        "corpus/vendor/acme-pay/2/a.yaml",
        "corpus/vendor/acme-pay/v2/nested/a.yaml",
    ):
        assert vendor_parts(bad) is None


def test_vendor_openapi_operations_are_namespaced_by_vendor_and_version():
    chunks, edges = VendorChunker().parse("corpus", OPENAPI, read(OPENAPI), "sha")
    keys = {chunk.nkey for chunk in chunks}
    assert {
        "vendor:acme-pay:v2:openapi#overview",
        "vendor:acme-pay:v2:openapi#POST /v2/charges",
        "vendor:acme-pay:v2:openapi#POST /v2/charges/{chargeId}/refunds",
    } <= keys
    assert not any(key.startswith("api:") for key in keys) and edges == []
    assert all(c.source_type == "vendor" and c.vendor_id == "acme-pay" for c in chunks)
    charge = next(c for c in chunks if c.nkey.endswith("#POST /v2/charges"))
    assert "AP-402" in charge.content
    assert "Symbol: vendor:acme-pay:v2:openapi#POST /v2/charges" in charge.embed_text


def test_pdf_converts_deterministically_without_stdout_noise(capfd):
    raw = (CORPUS / "vendor/acme-pay/v2/error-codes.pdf").read_bytes()
    markdown = pdf_to_markdown(raw)
    assert markdown == pdf_to_markdown(raw)
    assert markdown.startswith("<!-- page 1 -->")
    assert "# Acme Pay v2 Error Codes" in markdown and "## Charge errors" in markdown
    assert "|AP-402|Card declined|Do not retry; ask for another card|" in markdown
    assert capfd.readouterr().out == ""
    with pytest.raises(ValueError):
        pdf_to_markdown(b"not a pdf")


def test_pdf_tables_are_their_own_chunks_cited_by_page():
    markdown = pdf_to_markdown((CORPUS / "vendor/acme-pay/v2/error-codes.pdf").read_bytes())
    chunks, _ = VendorChunker().parse("corpus", PDF, markdown, "sha")
    by_key = {chunk.nkey: chunk for chunk in chunks}
    table = by_key["vendor:acme-pay:v2:error-codes#Acme Pay v2 Error Codes/Charge errors/table-1"]
    assert table.artifact_kind == "table" and table.content.startswith("|Code|Meaning|")
    assert (table.start_line, table.end_line) == (1, 1)  # PDF citations use page numbers.
    intro = by_key["vendor:acme-pay:v2:error-codes#Acme Pay v2 Error Codes"]
    assert "error.code" in intro.content and "|AP-402|" not in intro.content
    assert "<!--" not in "".join(chunk.content for chunk in chunks)


def test_registry_entry_links_adapter_pinned_version_and_network_path():
    chunks, edges = RegistryChunker().parse("corpus", REGISTRY, read(REGISTRY), "sha")
    assert [chunk.nkey for chunk in chunks] == ["integration:acme-pay"]
    assert chunks[0].vendor_id == "acme-pay" and chunks[0].artifact_kind == "integration"
    assert {(edge.rel, edge.dst_key) for edge in edges} == {
        ("uses_version", "vendor:acme-pay:v2"),
        ("integrates_with", "java:com.example.payments.AcmePayAdapter"),
        ("network_path", "net:payments-service -> egress-proxy -> api.acme-pay.example:443"),
    }


@pytest.mark.parametrize(
    "text",
    [
        "integration: Acme\nversion: v2\n",
        "integration: acme-pay\nversion: 2\n",
        "integration: acme-pay\nversion: v2\nadapter: ../../etc/passwd\n",
        "integration: acme-pay\nversion: v2\nnetwork_path: direct\n",
        "- not\n- a mapping\n",
    ],
)
def test_invalid_registry_entries_fail_closed(text):
    with pytest.raises(ValueError):
        RegistryChunker().parse("corpus", REGISTRY, text, "sha")


def test_snapshot_converts_vendor_pdfs_and_registry_dispatches_each_type(tmp_path):
    for relative in ("vendor", "registry", "adapters"):
        shutil.copytree(CORPUS / relative, tmp_path / "corpus" / relative)
    (tmp_path / "manual.pdf").write_bytes(b"%PDF-1.4 unrelated binary")
    documents = snapshot_documents(tmp_path)
    assert documents[PDF].startswith("<!-- page 1 -->") and "manual.pdf" not in documents
    registry = ParserRegistry(documents=documents)
    keys = set()
    for path, text in documents.items():
        chunks, _, _ = registry.parse("corpus", path, text, "sha")
        keys |= {chunk.nkey for chunk in chunks}
    assert "integration:acme-pay" in keys
    assert "vendor:acme-pay:v3:openapi#POST /v3/payment-intents" in keys
    assert "java:com.example.payments.AcmePayAdapter#charge(long,String,String)" in keys
    assert not any(key.startswith(("api:", "config:")) for key in keys)
