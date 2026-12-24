"""Format des messages. L'identifiant est déterministe : un même fait produit toujours le même identifiant,
ce qui permet aux clients d'écarter les doublons."""

import json
from dataclasses import asdict, dataclass

STARTED, FINISHED = "STARTED", "FINISHED"
SCHEMA_VERSION = 1


@dataclass(frozen=True)
class JobEvent:
    cluster: str
    job_id: int
    state: str
    ts: float  # secondes Unix, posées par le contrôleur Slurm
    restart: int = 0  # un job remis en file garde son numéro mais change de tentative
    exit_code: int | None = None
    signal: int | None = None
    reason: str | None = None  # état Slurm final, connu seulement par la réconciliation
    source: str = "slurm"
    version: int = SCHEMA_VERSION

    def __post_init__(self):
        if self.state not in (STARTED, FINISHED):
            raise ValueError(f"état inconnu : {self.state}")
        if self.version != SCHEMA_VERSION:
            raise ValueError(f"version de message non prise en charge : {self.version}")

    @property
    def event_id(self) -> str:
        return f"{self.cluster}.{self.job_id}.{self.restart}.{self.state}"

    def to_json(self) -> bytes:
        return json.dumps({"event_id": self.event_id, **asdict(self)}, separators=(",", ":")).encode()

    @classmethod
    def from_json(cls, raw: bytes | str) -> "JobEvent":
        data = json.loads(raw)
        data.pop("event_id", None)
        return cls(**data)
