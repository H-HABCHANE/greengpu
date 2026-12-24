"""Essais sur un vrai mini-cluster Slurm (Docker) : délai de notification et pannes provoquées.

    python bench/essais.py nats        # ou rabbitmq, kafka ; environ 3 minutes chacun, puis : python bench/rapport.py

Attention : le cluster de démonstration (projet Compose « greengpu-slurm ») est recréé à chaque lancement."""

import json
import os
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports"
INSIDE = {"nats": "nats://nats:4222", "rabbitmq": "amqp://guest:guest@rabbitmq:5672/", "kafka": "kafka://kafka:9092"}
OUTSIDE = {"nats": "nats://127.0.0.1:4222", "rabbitmq": "amqp://guest:guest@127.0.0.1:5672/",
           "kafka": "kafka://127.0.0.1:9094"}
POLL_S = 5
REPEATS = 3


class Lab:
    def __init__(self, bus: str):
        self.bus = bus
        self.db = Path(tempfile.mkdtemp()) / "jobs.db"
        self.client = None

    def dc(self, *args: str, crash: bool = False, check: bool = True) -> str:
        env = os.environ | {"GREENGPU_BUS": INSIDE[self.bus], "GREENGPU_CRASH_AFTER_PUBLISH": str(int(crash))}
        cmd = ["docker", "compose", "-f", str(ROOT / "deploy/slurm/compose.yml"), "--profile", self.bus, *args]
        r = subprocess.run(cmd, env=env, capture_output=True, text=True)
        if check and r.returncode:
            raise RuntimeError(f"{args} : {r.stderr[-500:]}")
        return r.stdout

    def ctld(self, script: str) -> str:
        return self.dc("exec", "-T", "ctld", "bash", "-c", script)

    def start_client(self):
        self.client = subprocess.Popen(
            [sys.executable, "-m", "greengpu.cli", "events", "consume", "--bus", OUTSIDE[self.bus], "--db", str(self.db)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop_client(self):
        self.client.kill()
        self.client.wait()

    def submit(self, n: int, command: str = "sleep 0.2", options: str = "") -> list[int]:
        out = self.ctld(f"for i in $(seq {n}); do sbatch --parsable -o /dev/null {options} --wrap '{command}'; done")
        return [int(x) for x in out.split()]

    def states(self) -> dict[int, str]:
        out = self.ctld("squeue -h -t all -O JobID:20,State:20")
        return {int(a): b for a, b in (x.split() for x in out.splitlines())}

    def rows(self, jobs: list[int]) -> list[tuple]:
        if not self.db.exists():
            return []
        with sqlite3.connect(self.db, timeout=10) as db:
            return db.execute("SELECT job_id, state, ts, received, deliveries, reason FROM events "
                              f"WHERE job_id IN ({','.join(map(str, jobs))})").fetchall()


def wait(what: str, condition, timeout: float = 60) -> float:
    t0 = time.time()
    while not condition():
        if time.time() - t0 > timeout:
            raise TimeoutError(what)
        time.sleep(0.2)
    return time.time() - t0


def completed(lab: Lab, jobs: list[int]) -> bool:
    s = lab.states()
    return all(s.get(j) == "COMPLETED" for j in jobs)


def nominal(lab: Lab) -> dict:
    """40 jobs courts : délai entre le fait et sa réception, comparé à un client qui lit squeue toutes les 5 s."""
    seen, stop = {}, threading.Event()

    def poll():
        while not stop.is_set():
            now, s = time.time(), lab.states()
            for j, state in s.items():
                if state == "COMPLETED":
                    seen.setdefault(j, now)
            stop.wait(POLL_S)

    t = threading.Thread(target=poll)
    t.start()
    jobs = []
    for _ in range(8):  # soumissions étalées, pour ne pas dépendre de la phase du sondage
        jobs += lab.submit(5)
        time.sleep(1.3)
    wait("40 jobs notifiés", lambda: len(lab.rows(jobs)) == 80)
    wait("40 jobs vus par le sondage", lambda: set(jobs) <= set(seen))
    stop.set()
    t.join()
    rows = lab.rows(jobs)
    ms = sorted((r[3] - r[2]) * 1000 for r in rows)
    ended = {r[0]: r[2] for r in rows if r[1] == "FINISHED"}
    polled = sorted((seen[j] - ended[j]) * 1000 for j in jobs)
    return {"events": len(rows), "median_ms": statistics.median(ms), "p95_ms": ms[int(0.95 * len(ms))], "max_ms": ms[-1],
            "polling_period_s": POLL_S, "polling_median_ms": statistics.median(polled), "polling_max_ms": polled[-1]}


def bus_down(lab: Lab) -> dict:
    lab.dc("stop", "-t", "5", lab.bus)
    jobs = lab.submit(10)
    wait("jobs terminés malgré la panne", lambda: completed(lab, jobs))
    during = len(lab.rows(jobs))
    lab.dc("start", lab.bus)
    t = wait("rattrapage", lambda: len(lab.rows(jobs)) == 20)
    return {"expected": 20, "received_during": during, "received": len(lab.rows(jobs)), "catch_up_s": t}


def client_down(lab: Lab) -> dict:
    lab.stop_client()
    jobs = lab.submit(10)
    wait("jobs terminés", lambda: completed(lab, jobs))
    time.sleep(1)
    lab.start_client()
    t = wait("rattrapage", lambda: len(lab.rows(jobs)) == 20)
    return {"expected": 20, "received": len(lab.rows(jobs)), "catch_up_s": t}


def relay_crash(lab: Lab) -> dict:
    """Le relais meurt juste après avoir publié, avant d'effacer le fichier : le message partira deux fois."""
    lab.dc("up", "-d", "--no-deps", "--force-recreate", "relay", crash=True)
    jobs = lab.submit(5)
    wait("jobs terminés", lambda: completed(lab, jobs))
    wait("relais arrêté", lambda: "relay" not in lab.dc("ps", "--services", "--status", "running"))
    lab.dc("up", "-d", "--no-deps", "--force-recreate", "relay")
    wait("rattrapage", lambda: len(lab.rows(jobs)) == 10)
    time.sleep(1)
    rows = lab.rows(jobs)
    return {"expected": 10, "received": len(rows), "extra_deliveries": sum(r[4] - 1 for r in rows)}


def cancelled_before_start(lab: Lab) -> dict:
    """Un job annulé avant de démarrer n'exécute ni prologue ni épilogue."""
    jobs = lab.submit(1, options="--begin=now+1hour")
    lab.ctld(f"scancel {jobs[0]}")
    time.sleep(3)
    before = len(lab.rows(jobs))
    lab.ctld("runuser -u slurm -- greengpu events reconcile")
    wait("réconciliation", lambda: len(lab.rows(jobs)) == 1)
    lab.ctld("runuser -u slurm -- greengpu events reconcile")
    time.sleep(1)
    row = lab.rows(jobs)[0]
    return {"before": before, "after": len(lab.rows(jobs)), "deliveries": row[4], "reason": row[5]}


def node_lost(lab: Lab) -> dict:
    job = lab.submit(1, "sleep 100", "-w c2 --no-requeue")
    wait("job démarré", lambda: len(lab.rows(job)) == 1)
    t0 = time.time()
    lab.dc("kill", "c2")
    wait("fin notifiée", lambda: len(lab.rows(job)) == 2, 90)
    end = [r for r in lab.rows(job) if r[1] == "FINISHED"][0]
    out = {"notified_after_s": end[3] - t0, "slurm_state": lab.states().get(job[0])}
    lab.dc("start", "c2")
    return out


def hook_cost(lab: Lab) -> dict:
    """Durée ajoutée par le script de prologue, bus arrêté."""
    lab.dc("stop", "-t", "5", lab.bus)
    out = lab.ctld("mkdir -p /tmp/s/{tmp,new,seen}; export GREENGPU_SPOOL=/tmp/s; for i in $(seq 200); do a=$EPOCHREALTIME; "
                   "SLURM_JOB_ID=$i /opt/greengpu/job-event.sh; b=$EPOCHREALTIME; echo $(( ${b/./} - ${a/./} )); done")
    lab.dc("start", lab.bus)
    us = sorted(map(int, out.split()))
    return {"n": len(us), "median_ms": statistics.median(us) / 1000, "p95_ms": us[int(0.95 * len(us))] / 1000}


def main(bus: str) -> None:
    lab = Lab(bus)
    lab.dc("down", "-v", "--remove-orphans")
    lab.dc("up", "-d")
    try:
        wait("cluster prêt", lambda: "2 " in lab.dc("exec", "-T", "ctld", "sinfo", "-h", "-t", "idle", "-o", "%D ",
                                                   check=False))
        lab.start_client()
        warm = lab.submit(1)
        wait("premier message", lambda: len(lab.rows(warm)) == 2)
        res = {"bus": bus, "nominal": nominal(lab)}
        for name, trial in (("bus_down", bus_down), ("client_down", client_down), ("relay_crash", relay_crash)):
            res[name] = [trial(lab) for _ in range(REPEATS)]
            print(name, res[name], flush=True)
        res["cancelled_before_start"] = cancelled_before_start(lab)
        res["node_lost"] = node_lost(lab)
        res["hook_cost"] = hook_cost(lab)
        mem = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", f"greengpu-slurm-{bus}-1"],
                             capture_output=True, text=True).stdout
        res["bus_memory"] = mem.split("/")[0].strip()
    finally:
        if lab.client:
            lab.stop_client()
        if "--garder" not in sys.argv:
            lab.dc("down", "-v", "--remove-orphans")
    OUT.mkdir(exist_ok=True)
    (OUT / f"essais_{bus}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
