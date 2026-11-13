import json

from typer.testing import CliRunner

from kb.cli import app
from kb.doctor import Check

runner = CliRunner()


def test_version():
    assert runner.invoke(app, ["version"]).output.strip() == "0.1.0"


def test_doctor_json_exit_status(monkeypatch):
    monkeypatch.setattr("kb.cli.run_doctor", lambda cfg: [Check("ollama", False, "not available")])
    result = runner.invoke(app, ["doctor", "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout) == [{"name": "ollama", "ok": False, "detail": "not available"}]


def test_invalid_configuration_does_not_print_credentials(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("db_url: 'mysql://owner:private-password@localhost/db'\n")
    result = runner.invoke(app, ["doctor", "--config", str(path)])
    assert result.exit_code == 2
    assert "private-password" not in result.output
    assert "Invalid configuration" in result.output


def test_init_reports_failure_without_credentials(monkeypatch):
    def broken(*args):
        raise RuntimeError("postgresql://owner:private-password@localhost/db")

    monkeypatch.setattr("kb.cli.migrate", broken)
    result = runner.invoke(app, ["init"])
    assert result.exit_code == 1
    assert "private-password" not in result.output


def test_impact_passes_direction_limit_and_groups_and_sanitizes_failures(monkeypatch):
    from kb.retrieve.graph import ImpactHit

    seen = {}

    def walk(cfg, nkey, **kwargs):
        seen.update(kwargs, nkey=nkey)
        if kwargs["direction"] == "sideways":
            raise ValueError("postgresql://owner:private-password@localhost/db")
        return [
            ImpactHit(
                nkey=nkey,
                citation="r@sha:db/schema.sql#L1-L4",
                depth=0,
                rel=None,
                source_type="db",
                artifact_kind="table",
                layer=1,
            )
        ]

    monkeypatch.setattr("kb.retrieve.graph.impact", walk)
    monkeypatch.setenv("KB_GROUPS", "public,team")
    args = ["impact", "table:PUBLIC.OWNERS", "--json", "--direction", "both", "--limit", "7"]
    result = runner.invoke(app, args)
    assert result.exit_code == 0
    assert json.loads(result.stdout)[0]["nkey"] == "table:PUBLIC.OWNERS"
    assert seen["direction"] == "both" and seen["limit"] == 7
    assert seen["groups"] == ["public", "team"]
    assert runner.invoke(app, ["impact", "table:X"]).exit_code == 0
    assert seen["direction"] == "dependents" and seen["limit"] == 500
    capped = runner.invoke(app, ["impact", "table:X", "--json", "--limit", "1"])
    assert capped.exit_code == 0 and "may be omitted" in capped.stderr
    assert json.loads(capped.stdout)[0]["nkey"] == "table:X"
    failed = runner.invoke(app, ["impact", "table:X", "--direction", "sideways"])
    assert failed.exit_code == 1 and "private-password" not in failed.output
    assert runner.invoke(app, ["impact", "table:X", "--limit", "501"]).exit_code == 2
