import pytest

from kb.span_redact import redact_findings


def test_coordinate_redaction_preserves_matching_identifier_on_other_lines():
    raw = (
        b"public class SecretConfig {\n"
        b'  String token_abc123 = "safe";\n'
        b'  String real = "token_abc123";\n'
        b"}\n"
    )
    # StartColumn=3 points to the rule match start on line 3 rather than the secret literal itself.
    findings = [{"Secret": "token_abc123", "StartLine": 3, "EndLine": 3, "StartColumn": 3}]
    redacted, count = redact_findings(raw, findings)
    text = redacted.decode("utf-8")
    assert count == 1
    assert 'String token_abc123 = "safe";' in text
    assert 'String real = "[REDACTED]";' in text


def test_multiline_secret_preserves_line_numbers():
    raw = b"line1\nBEGIN_KEY\nline_a\nEND_KEY\nline5\n"
    findings = [
        {"Secret": "BEGIN_KEY\nline_a\nEND_KEY", "StartLine": 2, "EndLine": 4, "StartColumn": 1}
    ]
    redacted, count = redact_findings(raw, findings)
    lines = redacted.decode("utf-8").splitlines()
    assert count == 1
    assert len(lines) == 5
    assert lines[0] == "line1"
    assert lines[1] == "[REDACTED]"
    assert lines[4] == "line5"


def test_overlapping_and_duplicate_findings_redact_once():
    raw = b'key = "ghp_supersecretvalue123456"\n'
    findings = [
        {"Secret": "ghp_supersecretvalue123456", "StartLine": 1, "StartColumn": 8},
        {"Secret": "supersecretvalue123456", "StartLine": 1, "StartColumn": 12},
        {"Secret": "ghp_supersecretvalue123456", "StartLine": 1, "StartColumn": 8},
    ]
    redacted, count = redact_findings(raw, findings)
    assert count == 1
    assert redacted == b'key = "[REDACTED]"\n'


def test_iso_8859_1_properties_supported_and_non_properties_rejected():
    raw = b"label=caf\xe9\nsecret=tok_live_998877\n"
    findings = [{"Secret": "tok_live_998877", "StartLine": 2, "StartColumn": 8}]
    redacted, count = redact_findings(raw, findings, is_properties=True)
    assert count == 1
    assert redacted == b"label=caf\xe9\nsecret=[REDACTED]\n"
    with pytest.raises(ValueError, match="Cannot decode"):
        redact_findings(raw, findings, is_properties=False)
