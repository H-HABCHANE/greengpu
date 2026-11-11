"""Collecteurs d'énergie : chacun renvoie des compteurs cumulés en joules par domaine."""

import warnings

from .base import Collector
from .nvml import NvmlCollector
from .rapl import RaplCollector
from .simulated import SimulatedCollector

__all__ = ["Collector", "NvmlCollector", "RaplCollector", "SimulatedCollector", "build_collectors"]


def build_collectors(name: str = "auto") -> list[Collector]:
    """Construit la liste des collecteurs demandés.

    "auto" utilise tous les collecteurs matériels disponibles (RAPL pour le CPU,
    NVML pour les GPU NVIDIA) et se rabat sur le simulateur si aucun ne l'est.
    """
    if name == "sim":
        return [SimulatedCollector()]
    if name == "rapl":
        return [RaplCollector()]
    if name == "nvml":
        return [NvmlCollector()]
    if name != "auto":
        raise ValueError(f"collecteur inconnu : {name!r} (auto, rapl, nvml, sim)")

    found: list[Collector] = []
    for cls in (RaplCollector, NvmlCollector):
        if cls.available():
            found.append(cls())
    if not found:
        warnings.warn(
            "aucun capteur d'énergie accessible (RAPL non lisible, pas de GPU NVIDIA) : "
            "valeurs SIMULÉES utilisées. Voir README > Accès aux capteurs.",
            stacklevel=2,
        )
        return [SimulatedCollector()]
    return found
