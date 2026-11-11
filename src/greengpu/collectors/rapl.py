"""Énergie CPU/DRAM via Intel RAPL (powercap Linux).

Les fichiers energy_uj sont lisibles par root uniquement sur la plupart des
distributions. Pour un usage sans root :
    sudo chmod o+r /sys/class/powercap/intel-rapl:*/energy_uj
(ou une règle udev, voir README).
"""

from pathlib import Path

from .base import Collector

POWERCAP = Path("/sys/class/powercap")


class RaplCollector(Collector):
    name = "rapl"

    def __init__(self, root: Path = POWERCAP):
        self.zones: list[tuple[str, Path, float]] = []
        for zone in sorted(root.glob("intel-rapl:*")):
            # On ne garde que les zones de premier niveau (packages) et leurs
            # sous-zones directes (core, uncore, dram), pas les doublons mmio.
            energy = zone / "energy_uj"
            if not energy.exists() or "mmio" in zone.name:
                continue
            label = (zone / "name").read_text().strip()
            max_range = float((zone / "max_energy_range_uj").read_text())
            self.zones.append((f"cpu:{zone.name}:{label}", energy, max_range))
        if not self.zones:
            raise RuntimeError("aucune zone RAPL trouvée")
        self._last_raw: dict[str, float] = {}
        self._total: dict[str, float] = {}

    @classmethod
    def available(cls) -> bool:
        files = [p for p in POWERCAP.glob("intel-rapl:*/energy_uj") if "mmio" not in str(p)]
        try:
            return bool(files) and all(f.read_text() for f in files)
        except OSError:
            return False

    def read(self) -> dict[str, float]:
        for key, path, max_range in self.zones:
            raw = float(path.read_text())
            last = self._last_raw.get(key)
            if last is not None:
                delta = raw - last
                if delta < 0:  # le compteur matériel a bouclé
                    delta += max_range
                self._total[key] = self._total.get(key, 0.0) + delta / 1e6
            else:
                self._total.setdefault(key, 0.0)
            self._last_raw[key] = raw
        return dict(self._total)
