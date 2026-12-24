"""Filet de sécurité : une lecture peu fréquente de squeue retrouve les fins de job sans épilogue
(job annulé avant son démarrage, contrôleur arrêté au mauvais moment)."""

import subprocess
import time

from .model import FINISHED, JobEvent
from .spool import Spool

FINAL = {"BOOT_FAIL", "CANCELLED", "COMPLETED", "DEADLINE", "FAILED", "NODE_FAIL", "OUT_OF_MEMORY", "TIMEOUT"}


def parse(text: str, cluster: str, now: float) -> list[JobEvent]:
    out = []
    for line in text.splitlines():
        job, state, restart = line.split()
        if state in FINAL:
            out.append(JobEvent(cluster, int(job), FINISHED, now, int(restart), reason=state, source="reconcile"))
    return out


def run_once(spool: Spool, cluster: str) -> int:
    text = subprocess.run(["squeue", "-h", "-t", "all", "-O", "JobID:20,State:20,RestartCnt:10"],
                          capture_output=True, text=True, timeout=20, check=True).stdout
    return sum(spool.put(e) for e in parse(text, cluster, time.time()))
