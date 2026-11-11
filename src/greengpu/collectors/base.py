from abc import ABC, abstractmethod


class Collector(ABC):
    """Source d'énergie matérielle.

    `read()` renvoie des compteurs d'énergie **cumulés** en joules, par domaine
    (ex. "cpu:package-0", "gpu:0"). Le Meter calcule les différences entre deux
    lectures, ce qui rend la mesure indépendante de la fréquence d'échantillonnage.
    """

    name: str = "base"

    @classmethod
    def available(cls) -> bool:
        return True

    @abstractmethod
    def read(self) -> dict[str, float]: ...

    def close(self) -> None:
        pass
