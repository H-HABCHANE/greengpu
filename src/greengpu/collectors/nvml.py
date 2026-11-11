"""Énergie GPU NVIDIA via NVML.

Sur les GPU Volta et plus récents, NVML fournit un compteur d'énergie cumulée
(mJ). Sur les plus anciens, on intègre la puissance instantanée dans le temps.
"""

import time

from .base import Collector


class NvmlCollector(Collector):
    name = "nvml"

    def __init__(self):
        import pynvml

        self.nv = pynvml
        pynvml.nvmlInit()
        self.handles = [pynvml.nvmlDeviceGetHandleByIndex(i) for i in range(pynvml.nvmlDeviceGetCount())]
        if not self.handles:
            raise RuntimeError("aucun GPU NVIDIA détecté")
        self._origin: dict[int, float] = {}
        self._integrated: dict[int, float] = {}
        self._last_t = time.monotonic()

    @classmethod
    def available(cls) -> bool:
        try:
            import pynvml

            pynvml.nvmlInit()
            n = pynvml.nvmlDeviceGetCount()
            pynvml.nvmlShutdown()
            return n > 0
        except Exception:
            return False

    def read(self) -> dict[str, float]:
        now = time.monotonic()
        dt, self._last_t = now - self._last_t, now
        out = {}
        for i, h in enumerate(self.handles):
            try:
                mj = self.nv.nvmlDeviceGetTotalEnergyConsumption(h)
                self._origin.setdefault(i, mj)
                out[f"gpu:{i}"] = (mj - self._origin[i]) / 1e3
            except self.nv.NVMLError:
                watts = self.nv.nvmlDeviceGetPowerUsage(h) / 1e3
                self._integrated[i] = self._integrated.get(i, 0.0) + watts * dt
                out[f"gpu:{i}"] = self._integrated[i]
        return out

    def close(self) -> None:
        self.nv.nvmlShutdown()
