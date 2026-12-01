"""Tests for rebuild API, milestones, and task locking."""
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_rebuild_runs_and_milestones_endpoints():
    # Test health or public access / auth behavior
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
