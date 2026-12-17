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


def write_reports(tmp_path, mutate=None):
    import json

    from test_eval_compare import pair

    baseline, candidate = pair()
    if mutate:
        mutate(candidate)
    paths = [tmp_path / "baseline.json", tmp_path / "candidate.json"]
    for path, report in zip(paths, (baseline, candidate), strict=True):
        path.write_text(json.dumps(report), encoding="utf-8")
    return [str(path) for path in paths]


def test_eval_compare_reports_paired_changes_without_services_or_source(tmp_path):
    import json

    result = CliRunner().invoke(app, ["eval-compare", *write_reports(tmp_path), "--json"])
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["gained"] == ["q3"] and payload["lost"] == ["q4"]
    assert payload["by_type"]["find_code"]["count"] == 3
    text = CliRunner().invoke(app, ["eval-compare", *write_reports(tmp_path)])
    assert text.exit_code == 0
    assert "gained: q3" in text.output and "rank regressed: q1" in text.output
    assert "baseline run 1 ast-vector" in text.output
    for output in (result.output, text.output):
        assert "DO NOT COPY" not in output and "hunter2" not in output


def test_eval_compare_rejects_mismatched_provenance_and_unreadable_reports(tmp_path):
    def other_index(report):
        report["config"]["index"]["index_sha256"] = "e" * 64
        report["variant"] = "SECRET-VARIANT"

    mismatched = CliRunner().invoke(app, ["eval-compare", *write_reports(tmp_path, other_index)])
    assert mismatched.exit_code == 1
    assert "not comparable" in mismatched.output and "SECRET-VARIANT" not in mismatched.output
    baseline, candidate = write_reports(tmp_path)
    (tmp_path / "candidate.json").write_text('{"PRIVATE-SOURCE": ', encoding="utf-8")
    broken = CliRunner().invoke(app, ["eval-compare", baseline, candidate])
    assert broken.exit_code == 1
    assert "malformed" in broken.output and "PRIVATE-SOURCE" not in broken.output
    missing = CliRunner().invoke(app, ["eval-compare", baseline, str(tmp_path / "absent.json")])
    assert missing.exit_code == 1 and "Cannot read" in missing.output
