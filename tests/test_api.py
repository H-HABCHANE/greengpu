import importlib
import json
import sqlite3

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


def test_run_round_trip_and_limit(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    runs = [sample_run() | {"started_at": f"2026-01-0{d}T00:00:00+00:00"} for d in (1, 2, 3)]
    for run in runs:
        client.post("/runs", json=run)

    stored = client.get(f"/runs/{runs[0]['run_id']}").json()
    assert stored == json.loads(json.dumps(runs[0]))
    assert [r["run_id"] for r in client.get("/runs?limit=2").json()] == [runs[2]["run_id"], runs[1]["run_id"]]
    assert client.get("/runs?limit=0").status_code == 422


def test_compare(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    a = sample_run() | {"run_id": "a", "duration_s": 100.0, "energy_kwh": 2.0, "co2_g": 0.0}
    b = a | {"run_id": "b", "duration_s": 50.0, "energy_kwh": 3.0, "collectors": ["rapl"]}
    for run in (a, b):
        client.post("/runs", json=run)

    result = client.get("/compare?ids=a&ids=b").json()
    assert result["reference"] == "a"
    ref, other = result["runs"]
    assert ref["delta_pct"]["duration_s"] == 0
    assert other["delta_pct"]["duration_s"] == -50
    assert other["delta_pct"]["energy_kwh"] == 50
    assert other["delta_pct"]["co2_g"] is None  # référence nulle : écart non défini
    assert ref["simulated"] and not other["simulated"]

    assert client.get("/compare?ids=a").status_code == 422
    assert client.get("/compare?ids=a&ids=nope").status_code == 404


def test_migrates_v01_database(tmp_path, monkeypatch):
    run = sample_run()
    with sqlite3.connect(tmp_path / "t.db") as conn:
        conn.execute("CREATE TABLE runs (run_id TEXT PRIMARY KEY, started_at TEXT, data TEXT)")
        conn.execute("INSERT INTO runs VALUES (?, ?, ?)", (run["run_id"], run["started_at"], json.dumps(run)))
    conn.close()

    client = make_client(tmp_path, monkeypatch)
    assert client.get(f"/runs/{run['run_id']}").json() == json.loads(json.dumps(run))
    assert len(client.get("/runs").json()) == 1
