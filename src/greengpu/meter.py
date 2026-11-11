"""Mesure de l'énergie d'un bloc de code ou d'une commande."""

from __future__ import annotations

import os
import platform
import socket
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from .carbon import DEFAULT_PUE, co2_grams
from .collectors import Collector, build_collectors

J_PER_KWH = 3.6e6


@dataclass
class RunReport:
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
    samples: list[tuple[float, float]] = field(default_factory=list)  # (t, watts)

    def to_dict(self) -> dict:
        return asdict(self)


class Meter:
    """Échantillonne les collecteurs dans un thread de fond.

    Exemple :
        with Meter(name="train-resnet") as m:
            train()
        print(m.report.energy_kwh)
    """

    def __init__(
        self,
        name: str = "run",
        collector: str = "auto",
        interval_s: float = 1.0,
        country: str = "FR",
        pue: float = DEFAULT_PUE,
        collectors: list[Collector] | None = None,
    ):
        self.name = name
        self.interval_s = interval_s
        self.country = country
        self.pue = pue
        self.collectors = collectors if collectors is not None else build_collectors(collector)
        self.report: RunReport | None = None
        self._stop = threading.Event()
        self._samples: list[tuple[float, float]] = []

    def _read_all(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for c in self.collectors:
            out.update(c.read())
        return out

    def _loop(self) -> None:
        prev_t, prev_total = self._t0, 0.0
        while not self._stop.wait(self.interval_s):
            now = time.monotonic()
            total = sum(v - self._start.get(k, 0.0) for k, v in self._read_all().items())
            if now > prev_t:
                self._samples.append((round(now - self._t0, 3), (total - prev_total) / (now - prev_t)))
            prev_t, prev_total = now, total

    def start(self) -> Meter:
        self._started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._t0 = time.monotonic()
        self._start = self._read_all()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def stop(self, exit_code: int | None = None) -> RunReport:
        self._stop.set()
        self._thread.join()
        duration = time.monotonic() - self._t0
        end = self._read_all()
        energy = {k: round(end[k] - self._start.get(k, 0.0), 3) for k in end}
        total_j = sum(energy.values())
        kwh = total_j / J_PER_KWH
        avg = total_j / duration if duration > 0 else 0.0
        peak = max((w for _, w in self._samples), default=avg)
        for c in self.collectors:
            c.close()
        self.report = RunReport(
            run_id=uuid.uuid4().hex[:12],
            name=self.name,
            started_at=self._started_at,
            duration_s=round(duration, 3),
            energy_j=energy,
            energy_kwh=kwh,
            avg_power_w=round(avg, 2),
            peak_power_w=round(peak, 2),
            co2_g=round(co2_grams(kwh, self.country, self.pue), 4),
            country=self.country,
            pue=self.pue,
            collectors=[c.name for c in self.collectors],
            host=socket.gethostname() or platform.node(),
            slurm_job_id=os.environ.get("SLURM_JOB_ID"),
            k8s_pod=os.environ.get("HOSTNAME") if os.environ.get("KUBERNETES_SERVICE_HOST") else None,
            exit_code=exit_code,
            samples=self._samples,
        )
        return self.report

    def __enter__(self) -> Meter:
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop(exit_code=0 if exc_type is None else 1)
