import pytest

from app.services import latency
from app.services.llm import LLMUnavailable
from app.services.match import Profile


def test_percentile_is_nearest_rank():
    values = list(range(1, 101))  # 1..100
    assert latency.percentile(values, 50) == 50
    assert latency.percentile(values, 95) == 95
    assert latency.percentile([7.0], 95) == 7.0
    assert latency.percentile([3, 1, 2], 50) == 2  # sorts first
    with pytest.raises(ValueError):
        latency.percentile([], 50)


def test_line_shows_both_percentiles():
    out = latency.line("api: job list", [10.0, 20.0, 30.0])
    assert "n=3" in out and "P50" in out and "P95" in out and "30.0" in out
    assert latency.line("empty", []).endswith("n=0")


def test_counting_writer_counts_requests():
    w = latency.CountingWriter(latency.FakeWriter())
    w._generate("LinkedIn note please")
    w._generate("email")
    assert w.calls == 2 and w.model == "fake"


class Broken:
    model = "broken"

    def _generate(self, prompt, temperature=0.0):
        raise LLMUnavailable("quota")


def test_failed_drafts_are_counted_not_timed():
    job = {"id": 1, "title": "Backend Engineer", "company": "Acme", "location": "Austin, TX", "description": "Python"}
    grouped, failed = latency.bench_llm(Broken(), job, profile=Profile(skills={"python": 3}, role_weights={"software": 1.0}), resume_text="resume", runs=5)
    assert grouped == {}
    assert sum(failed.values()) == 1  # stops after the first: the key or quota is the problem


def test_report_marks_a_dry_run():
    report = latency.Report(fake=True, rules=[1.0], llm={"linkedin, 1 request · fake": [5.0]})
    text = "\n".join(report.lines())
    assert text.startswith("DRY RUN") and "failed drafts" in text
