from typer.testing import CliRunner

from kb.cli import app


def test_explicit_empty_groups_are_not_replaced_by_an_environment_grant(monkeypatch):
    observed = []

    def capture(config, query, *, groups, **kwargs):
        observed.extend(groups)
        return []

    monkeypatch.setenv("KB_GROUPS", "private-team")
    monkeypatch.setattr("kb.retrieve.hybrid.search_code", capture)
    result = CliRunner().invoke(app, ["search", "question", "--as", ""])
    assert result.exit_code == 0
    assert observed == [""]
