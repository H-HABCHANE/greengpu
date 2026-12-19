"""API de collecte : reçoit les rapports des agents, les stocke, les expose.

    uvicorn greengpu.api.main:app --reload
"""

import json
import os
import sqlite3
from contextlib import closing

from fastapi import FastAPI, HTTPException, Query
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


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id       TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    started_at   TEXT NOT NULL,
    duration_s   REAL NOT NULL,
    energy_kwh   REAL NOT NULL,
    avg_power_w  REAL NOT NULL,
    peak_power_w REAL NOT NULL,
    co2_g        REAL NOT NULL,
    country      TEXT NOT NULL,
    pue          REAL NOT NULL,
    collectors   TEXT NOT NULL,  -- liste JSON
    host         TEXT NOT NULL,
    slurm_job_id TEXT,
    k8s_pod      TEXT,
    exit_code    INTEGER,
    samples      TEXT NOT NULL   -- courbe de puissance, JSON
);
CREATE INDEX IF NOT EXISTS idx_runs_started_at ON runs (started_at);
CREATE TABLE IF NOT EXISTS energy (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    domain TEXT NOT NULL,        -- ex. "cpu:intel-rapl:0:package-0", "gpu:0"
    joules REAL NOT NULL,
    PRIMARY KEY (run_id, domain)
);
"""

# Colonnes de `runs`, dans l'ordre du schéma. Constante : aucune entrée utilisateur.
COLUMNS = [f for f in Run.model_fields if f != "energy_j"]
INSERT_RUN = f"INSERT INTO runs ({', '.join(COLUMNS)}) VALUES ({', '.join(':' + c for c in COLUMNS)})"
SUMMARY = ", ".join(c for c in COLUMNS if c != "samples")


def _insert(conn: sqlite3.Connection, run: Run) -> None:
    row = run.model_dump(exclude={"energy_j"})
    row["collectors"] = json.dumps(row["collectors"])
    row["samples"] = json.dumps(row["samples"])
    conn.execute(INSERT_RUN, row)
    conn.executemany(
        "INSERT INTO energy (run_id, domain, joules) VALUES (?, ?, ?)",
        [(run.run_id, domain, joules) for domain, joules in run.energy_j.items()],
    )


def _migrate_v01(conn: sqlite3.Connection) -> None:
    """Reprend une base v0.1, où chaque exécution était un bloc JSON (colonne `data`)."""
    if "data" not in [c["name"] for c in conn.execute("PRAGMA table_info(runs)")]:
        return
    with conn:  # tout ou rien : en cas d'erreur, l'ancienne base reste intacte
        conn.execute("BEGIN IMMEDIATE")
        # Une autre requête a pu migrer la base pendant l'attente du verrou.
        if "data" not in [c["name"] for c in conn.execute("PRAGMA table_info(runs)")]:
            return
        old = conn.execute("SELECT data FROM runs").fetchall()
        conn.execute("DROP TABLE runs")
        for statement in SCHEMA.split(";"):
            conn.execute(statement)
        for row in old:
            _insert(conn, Run.model_validate_json(row["data"]))


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _migrate_v01(conn)
    conn.executescript(SCHEMA)
    return conn


def _to_dicts(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict]:
    """Convertit des lignes de `runs` et y rattache l'énergie par domaine."""
    runs = []
    for row in rows:
        run = dict(row)
        run["collectors"] = json.loads(run["collectors"])
        if "samples" in run:
            run["samples"] = json.loads(run["samples"])
        energy = conn.execute("SELECT domain, joules FROM energy WHERE run_id = ?", (run["run_id"],))
        run["energy_j"] = {e["domain"]: e["joules"] for e in energy}
        runs.append(run)
    return runs


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/runs", status_code=201)
def create_run(run: Run) -> dict:
    with closing(db()) as conn, conn:
        try:
            _insert(conn, run)
        except sqlite3.IntegrityError:
            raise HTTPException(409, f"run {run.run_id} déjà enregistré") from None
    return {"run_id": run.run_id}


@app.get("/runs")
def list_runs(limit: int = Query(100, ge=1, le=1000)) -> list[dict]:
    with closing(db()) as conn:
        rows = conn.execute(f"SELECT {SUMMARY} FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        return _to_dicts(conn, rows)


@app.get("/runs/{run_id}")
def get_run(run_id: str) -> dict:
    with closing(db()) as conn:
        rows = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchall()
        if not rows:
            raise HTTPException(404, "run introuvable")
        return _to_dicts(conn, rows)[0]


def _delta_pct(value: float, reference: float) -> float | None:
    return round(100 * (value - reference) / reference, 2) if reference else None


@app.get("/compare")
def compare(ids: list[str] = Query(min_length=2, max_length=20)) -> dict:
    """Compare des exécutions à la première : /compare?ids=a&ids=b"""
    metrics = ["duration_s", "energy_kwh", "avg_power_w", "co2_g"]
    marks = ", ".join("?" for _ in ids)
    with closing(db()) as conn:
        rows = conn.execute(f"SELECT {SUMMARY} FROM runs WHERE run_id IN ({marks})", ids).fetchall()
        found = {r["run_id"]: r for r in _to_dicts(conn, rows)}
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(404, f"runs introuvables : {', '.join(missing)}")
    reference = found[ids[0]]
    return {
        "reference": ids[0],
        "runs": [
            {
                "run_id": i,
                "name": found[i]["name"],
                **{m: found[i][m] for m in metrics},
                "energy_j": found[i]["energy_j"],
                "simulated": "sim" in found[i]["collectors"],
                "delta_pct": {m: _delta_pct(found[i][m], reference[m]) for m in metrics},
            }
            for i in ids
        ],
    }


@app.get("/report", response_class=PlainTextResponse)
def report() -> str:
    with closing(db()) as conn:
        rows = conn.execute(f"SELECT {SUMMARY} FROM runs ORDER BY started_at DESC").fetchall()
        return to_markdown(_to_dicts(conn, rows))


@app.get("/metrics", response_class=PlainTextResponse)
def metrics() -> str:
    """Format Prometheus : à scraper par Prometheus, à afficher dans Grafana."""
    with closing(db()) as conn:
        count, kwh, co2 = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(energy_kwh), 0), COALESCE(SUM(co2_g), 0) FROM runs"
        ).fetchone()
    lines = [
        "# HELP greengpu_runs_total Nombre d'exécutions enregistrées",
        "# TYPE greengpu_runs_total counter",
        f"greengpu_runs_total {count}",
        "# HELP greengpu_energy_kwh_total Énergie cumulée (kWh)",
        "# TYPE greengpu_energy_kwh_total counter",
        f"greengpu_energy_kwh_total {kwh}",
        "# HELP greengpu_co2_grams_total Émissions cumulées (gCO2e)",
        "# TYPE greengpu_co2_grams_total counter",
        f"greengpu_co2_grams_total {co2}",
    ]
    return "\n".join(lines) + "\n"
