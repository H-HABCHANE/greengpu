import importlib

from fastapi.testclient import TestClient

from greengpu.meter import Meter
from greengpu.collectors import SimulatedCollector


def make_client(tmp_path, monkeypatch):
    monkeypatch.setenv("GREENGPU_DB", str(tmp_path / "t.db"))
    import greengpu.api.main as api

    importlib.reload(api)
    return TestClient(api.app)


def sample_run():
    with Meter(name="test", collectors=[SimulatedCollector()], interval_s=0.05) as m:
        pass
    return m.report.to_dict()


def test_post_list_get_metrics(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    run = sample_run()

    assert client.post("/runs", json=run).status_code == 201
    assert client.post("/runs", json=run).status_code == 409

    listed = client.get("/runs").json()
    assert len(listed) == 1 and "samples" not in listed[0]
    assert client.get(f"/runs/{run['run_id']}").json()["name"] == "test"
    assert client.get("/runs/nope").status_code == 404

    metrics = client.get("/metrics").text
    assert "greengpu_runs_total 1" in metrics
    assert "Rapport" in client.get("/report").text
