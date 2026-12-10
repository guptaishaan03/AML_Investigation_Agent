"""Metrics render, readiness proves invariants, liveness stays dumb."""
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_metrics_exposition_has_live_and_derived_series():
    client.get("/health")
    body = client.get("/metrics").text
    assert "aml_http_requests_total" in body
    assert "aml_review_queue_pending" in body
    assert "aml_registry_drift_problems 0" in body
    assert "aml_regression_gate_passing 1" in body


def test_readiness_passes_on_a_healthy_tree():
    r = client.get("/health/ready")
    assert r.status_code == 200
    checks = r.json()["checks"]
    assert checks["registry_drift"] == [] and checks["regression_gate"] == []


def test_liveness_never_depends_on_readiness():
    assert client.get("/health").json()["status"] == "ok"
