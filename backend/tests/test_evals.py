"""The eval suite is part of the test gate: pytest fails whenever `python -m evals.runner --min-pass 0.95` would."""
from evals import runner


def test_eval_runner_checks_and_gate_rules_hold():
    assert runner.self_test() == 0


def test_eval_suite_passes_the_gate(tmp_path):
    args = runner.parse_args(["--suite", "all", "--min-pass", "0.95", "--judge", "mock", "--out", str(tmp_path / "evals.jsonl")])
    code, summary, results = runner.run(args)
    failed = [r.id for r in results if not r.passed and not r.xfail]
    assert summary["scored"] >= 40
    assert not summary["safety_failures"], f"safety eval cases failed: {summary['safety_failures']}"
    assert code == 0, f"eval gate failed: pass rate {summary['pass_rate']:.1%} (min 95%); failed cases: {failed}"
