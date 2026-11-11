"""Collecteur simulé : pour le développement, la CI et les machines sans capteur."""

import time

from .base import Collector


class SimulatedCollector(Collector):
    name = "sim"

    def __init__(self, watts: dict[str, float] | None = None):
        self.watts = watts or {"cpu:sim": 45.0, "gpu:sim": 250.0}
        self._t0 = time.monotonic()

    def read(self) -> dict[str, float]:
        elapsed = time.monotonic() - self._t0
        return {k: w * elapsed for k, w in self.watts.items()}
