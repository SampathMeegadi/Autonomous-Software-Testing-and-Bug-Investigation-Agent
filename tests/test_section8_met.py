"""§8 PRD success metrics — all measured from real data, recomputed independently here."""

import statistics
from datetime import datetime

import pytest

from config.settings import settings
from db.models import Base, BugReport, Execution, Investigation, MutationCampaign, MutationResult, Scenario, TestCase
from execution.mutation import generate_mutants
from pipeline_helpers import (
    VALID_LOGIN_PLAN,
    WRONG_PASSWORD_PLAN,
    confirm,
    execute,
    generate_case,
    investigate,
    seed_failed_execution,
)

ELEMENT_ERR = "E   AssertionError: Could not click login button"


def _latest_per_case(db):
    latest = {}
    for e in db.query(Execution).order_by(Execution.created_at).all():
        latest[e.test_case_id] = e.status
    return latest


def test_met_01_coverage_recomputation(client, db_session):
    """MET-01: Coverage = scenarios whose latest execution passed / total scenarios."""
    sc_by_tc = {tc.id: tc.scenario_id for tc in db_session.query(TestCase).all()}
    passing = {sc_by_tc.get(t) for t, s in _latest_per_case(db_session).items() if s == "passed" and sc_by_tc.get(t)}
    total = db_session.query(Scenario).count()
    data = client.get("/api/v1/metrics/coverage").json()
    assert data["total_scenarios"] == total
    assert data["scenarios_with_passing_execution"] == len(passing)
    assert data["coverage_rate"] == (round(len(passing) / total, 4) if total else 0.0)


def test_met_02_passed_never_exceeds_scenarios(client):
    """MET-02: Passed scenarios ≤ total scenarios."""
    cov = client.get("/api/v1/metrics/coverage").json()
    assert cov["scenarios_with_passing_execution"] <= cov["total_scenarios"]


def test_met_03_mutation_score_matches_latest_campaign(client, db_session):
    """MET-03: Mutation score = killed / (killed + survived) of the latest completed campaign."""
    latest = (db_session.query(MutationCampaign).filter(MutationCampaign.status == "completed")
              .order_by(MutationCampaign.finished_at.desc()).first())
    data = client.get("/api/v1/metrics/mutation-score").json()
    if latest is None:
        assert data["total_mutants"] == 0 and data["campaign_id"] is None
    else:
        total = latest.killed + latest.survived
        assert data["mutation_score"] == round(latest.killed / total, 4)


def test_met_04_manual_mutation_entry_removed(client):
    """MET-04: Mutation results can no longer be hand-entered — only measured."""
    resp = client.post("/api/v1/mutations", json={"mutant_id": "MUT-1", "caught": True})
    assert resp.status_code == 405


def test_met_04b_mutant_generation_is_automatic():
    """MET-04b: Mutants come from AST operators on the app source, excluding no-mutate plumbing."""
    src = (
        "def ok(a, b):\n    return a >= 18 and not b\n"
        "def plumbing(x):  # no-mutate\n    return x == 1\n"
    )
    mutants = generate_mutants(src)
    ops = sorted(m.operator for m in mutants)
    assert ops == ["CRP", "CRP", "LCR", "ROR", "UOD"]
    assert all(m.line == 2 for m in mutants)
    for m in mutants:
        compile(m.source, "m", "exec")
        assert m.source != src


def test_met_05_confidence_buckets_partition(db_session):
    """MET-05: Confidence values fall into the 5 buckets exactly once."""
    invs = db_session.query(Investigation).all()
    buckets = [0] * 5
    for i in invs:
        buckets[min(4, max(0, (i.confidence_score - 1) // 20))] += 1
    assert sum(buckets) == len(invs)


def test_met_06_average_confidence_correct_vs_incorrect(client, db_session):
    """MET-06: Averages match an independent recomputation."""
    ok = investigate(client, seed_failed_execution(db_session, error=ELEMENT_ERR).id)
    bad = investigate(client, seed_failed_execution(db_session, error=ELEMENT_ERR).id)
    confirm(client, ok["id"], True)
    confirm(client, bad["id"], False)
    invs = db_session.query(Investigation).all()
    db_session.expire_all()
    correct = [i.confidence_score for i in db_session.query(Investigation).all() if i.was_correct is True]
    incorrect = [i.confidence_score for i in db_session.query(Investigation).all() if i.was_correct is False]
    data = client.get("/api/v1/metrics/accuracy").json()
    assert data["avg_confidence_correct"] == round(sum(correct) / len(correct), 2)
    assert data["avg_confidence_incorrect"] == round(sum(incorrect) / len(incorrect), 2)
    assert len(invs) >= 2


def test_met_07_unlabelled_excluded_from_accuracy(client, db_session):
    """MET-07: Only reviewed investigations count."""
    investigate(client, seed_failed_execution(db_session, error=ELEMENT_ERR).id)
    db_session.expire_all()
    reviewed = [i for i in db_session.query(Investigation).all() if i.was_correct is not None]
    data = client.get("/api/v1/metrics/accuracy").json()
    assert data["reviewed_count"] == len(reviewed)
    assert data["accuracy_rate"] == round(sum(1 for i in reviewed if i.was_correct) / len(reviewed), 4)


def test_met_08_false_positive_rate_excludes_drafts(client, db_session):
    """MET-08: FP rate = rejected / (approved + rejected + fixed); drafts don't dilute it."""
    data = client.get("/api/v1/metrics/false-positive-rate").json()
    bugs = db_session.query(BugReport).all()
    decided = [b for b in bugs if b.status in ("approved", "rejected", "fixed")]
    rejected = sum(1 for b in bugs if b.status == "rejected")
    assert data["decided_count"] == len(decided)
    assert data["false_positive_rate"] == (round(rejected / len(decided), 4) if decided else 0.0)


def test_met_09_time_to_diagnosis_stats(client, db_session):
    """MET-09: min/median/max over human-confirmed diagnoses (odd and even counts)."""
    for _ in range(2):
        confirm(client, investigate(client, seed_failed_execution(db_session, error=ELEMENT_ERR).id)["id"])
    data = client.get("/api/v1/metrics/time-to-diagnosis").json()
    times = [e["time_seconds"] for e in data["entries"]]
    assert len(times) == data["total_diagnosed"] >= 2
    assert data["median_time_seconds"] == round(statistics.median(times), 2)
    assert data["min_time_seconds"] == round(min(times), 2) and data["max_time_seconds"] == round(max(times), 2)


def test_met_10_manual_baseline_is_configuration_not_code(client, monkeypatch):
    """MET-10: No hardcoded baseline — it is reported only when configured."""
    monkeypatch.setattr(settings, "MANUAL_TRIAGE_BASELINE_SECONDS", None)
    assert client.get("/api/v1/metrics/time-to-diagnosis").json()["manual_baseline_seconds"] is None
    monkeypatch.setattr(settings, "MANUAL_TRIAGE_BASELINE_SECONDS", 1800.0)
    assert client.get("/api/v1/metrics/time-to-diagnosis").json()["manual_baseline_seconds"] == 1800.0


def test_met_11_empty_database_no_division_by_zero(client, db_session):
    """MET-11: Empty database → zeros, never NaN/inf/500."""
    for table in reversed(Base.metadata.sorted_tables):
        db_session.execute(table.delete())
    db_session.commit()
    data = client.get("/api/v1/metrics").json()
    assert data["coverage"]["coverage_rate"] == 0.0
    assert data["accuracy"]["accuracy_rate"] == 0.0
    assert data["false_positive"]["false_positive_rate"] == 0.0
    assert data["time_to_diagnosis"]["median_time_seconds"] == 0.0
    assert data["mutation_score"]["mutation_score"] == 0.0


def test_met_12_metrics_update_immediately(client, db_session):
    """MET-12: New data is reflected on the next request."""
    before = client.get("/api/v1/metrics/false-positive-rate").json()["total_bug_reports"]
    inv = investigate(client, seed_failed_execution(db_session, error=ELEMENT_ERR).id)
    confirm(client, inv["id"])
    client.post("/api/v1/bug-reports", json={"investigation_id": inv["id"]})
    assert client.get("/api/v1/metrics/false-positive-rate").json()["total_bug_reports"] == before + 1


def test_met_13_status_segments_sum_to_total(client):
    """MET-13: Segments sum to the ticket count."""
    fp = client.get("/api/v1/metrics/false-positive-rate").json()
    assert fp["approved_count"] + fp["rejected_count"] + fp["fixed_count"] + fp["draft_count"] == fp["total_bug_reports"]


def test_met_14_timestamps_iso_utc(client):
    """MET-14: API timestamps are ISO-8601 with an explicit UTC offset."""
    run = client.post("/api/v1/requirements", json={"requirement": "User should be able to log in."}).json()
    for key in ("created_at", "updated_at"):
        ts = datetime.fromisoformat(run[key])
        assert ts.utcoffset() is not None and ts.utcoffset().total_seconds() == 0


def test_met_15_threshold_is_configuration(monkeypatch):
    """MET-15: The FR14 threshold is a documented setting (default 70)."""
    from config.settings import Settings
    assert Settings.model_fields["CONFIDENCE_THRESHOLD"].default == 70


@pytest.mark.browser
def test_met_16_real_mutation_campaign(client, fake_llm, allow_target, monkeypatch, db_session):
    """MET-16 (PRD §8.2): A real campaign mutates the app, runs the generated suite and scores it."""
    monkeypatch.setattr(settings, "TARGET_APP_ORIGIN", allow_target)
    monkeypatch.setattr(settings, "MUTATION_MAX_MUTANTS", 3)
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monkeypatch.setattr(settings, "MUTATION_APP_PORT", s.getsockname()[1])
    for plan in (VALID_LOGIN_PLAN, WRONG_PASSWORD_PLAN):
        case = generate_case(client, fake_llm, allow_target, plan)
        assert execute(client, case["id"], allow_target)["status"] == "passed"

    resp = client.post("/api/v1/mutations/run")
    assert resp.status_code == 202
    campaign = client.get("/api/v1/mutations/campaigns").json()[0]
    assert campaign["status"] == "completed", campaign["error"]
    assert campaign["baseline_passed"] is True and campaign["total_mutants"] == 3
    assert campaign["killed"] + campaign["survived"] == 3
    results = client.get(f"/api/v1/mutations?campaign_id={campaign['id']}").json()
    assert len(results) == 3 and all(r["operator"] in ("ROR", "LCR", "CRP", "UOD") for r in results)
    score = client.get("/api/v1/metrics/mutation-score").json()
    assert score["campaign_id"] == campaign["id"]
    assert score["mutation_score"] == round(campaign["killed"] / 3, 4)
