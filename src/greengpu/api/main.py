"""API de collecte : reçoit les rapports des agents, les stocke, les expose.

    uvicorn greengpu.api.main:app --reload
"""

import json
import os
import sqlite3
from contextlib import closing

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ..report import to_markdown

DB_PATH = os.environ.get("GREENGPU_DB", "greengpu.db")

app = FastAPI(title="GreenGPU API", version="0.1.0")


class Run(BaseModel):
    run_id: str
    name: str
    started_at: str
    duration_s: float
    energy_j: dict[str, float]
    energy_kwh: float
    avg_power_w: float
    peak_power_w: float
    co2_g: float
    country: str
    pue: float
    collectors: list[str]
    host: str
    slurm_job_id: str | None = None
    k8s_pod: str | None = None
    exit_code: int | None = None
    samples: list[tuple[float, float]] = []


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, started_at TEXT, data TEXT)")
    return conn


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/runs", status_code=201)
def create_run(run: Run) -> dict:
    with closing(db()) as conn, conn:
        try:
            conn.execute(
                "INSERT INTO runs VALUES (?, ?, ?)", (run.run_id, run.started_at, run.model_dump_json())
            )
        except sqlite3.IntegrityError:
            raise HTTPException(409, f"run {run.run_id} déjà enregistré") from None
    return {"run_id": run.run_id}


def _all_runs() -> list[dict]:
    with closing(db()) as conn:
        rows = conn.execute("SELECT data FROM runs ORDER BY started_at DESC").fetchall()
    return [json.loads(r[0]) for r in rows]


@app.get("/runs")
def list_runs(limit: int = 100) -> list[dict]:
    return [{k: v for k, v in r.items() if k != "samples"} for r in _all_runs()[:limit]]


@app.get("/runs/{run_id}")
def get_run(run_id: str) -> dict:
    with closing(db()) as conn:
        row = conn.execute("SELECT data FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if not row:
        raise HTTPException(404, "run introuvable")
    return json.loads(row[0])


@app.get("/report", response_class=PlainTextResponse)
def report() -> str:
    return to_markdown(_all_runs())


@app.get("/metrics", response_class=PlainTextResponse)
def metrics() -> str:
    """Format Prometheus : à scraper par Prometheus, à afficher dans Grafana."""
    runs = _all_runs()
    lines = [
        "# HELP greengpu_runs_total Nombre d'exécutions enregistrées",
        "# TYPE greengpu_runs_total counter",
        f"greengpu_runs_total {len(runs)}",
        "# HELP greengpu_energy_kwh_total Énergie cumulée (kWh)",
        "# TYPE greengpu_energy_kwh_total counter",
        f"greengpu_energy_kwh_total {sum(r['energy_kwh'] for r in runs)}",
        "# HELP greengpu_co2_grams_total Émissions cumulées (gCO2e)",
        "# TYPE greengpu_co2_grams_total counter",
        f"greengpu_co2_grams_total {sum(r['co2_g'] for r in runs)}",
    ]
    return "\n".join(lines) + "\n"
