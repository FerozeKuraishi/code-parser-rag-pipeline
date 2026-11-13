import pytest
from typer.testing import CliRunner

from kb.cli import app


@pytest.mark.parametrize("vector,hybrid,exit_code", [(0.8, 0.9, 0), (1.0, 1.0, 1)])
def test_quality_check_requires_strict_recall_improvement(monkeypatch, vector, hybrid, exit_code):
    reports = [
        {"variant": name, "recall_at_10": score, "mrr": 1.0}
        for name, score in (("baseline-fixed", 0.7), ("ast-vector", vector), ("ast-hybrid", hybrid))
    ]
    monkeypatch.setattr("kb.evaluation.run.run_evaluation", lambda *args, **kwargs: reports)
    result = CliRunner().invoke(app, ["eval", "--check", "--json"])
    assert result.exit_code == exit_code
    if exit_code:
        assert "gate not met" in result.output


def test_quality_check_needs_the_baseline_variants():
    result = CliRunner().invoke(app, ["eval", "--check", "--variant", "ast-hybrid"])
    assert result.exit_code == 2
