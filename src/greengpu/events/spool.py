"""Boîte d'envoi locale (patron « outbox ») : le message est sur disque avant toute tentative d'envoi.

`new/` contient les messages à publier, `seen/` les identifiants déjà émis, `bad/` les fichiers illisibles.
deploy/slurm/job-event.sh écrit dans le même format, sans lancer Python."""

import os
import time
from pathlib import Path

from .model import JobEvent


class Spool:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        for d in ("tmp", "new", "seen", "bad"):
            (self.root / d).mkdir(parents=True, exist_ok=True)

    def put(self, event: JobEvent) -> bool:
        """Ajoute un message, sauf si ce fait a déjà été émis."""
        try:
            os.close(os.open(self.root / "seen" / event.event_id, os.O_CREAT | os.O_EXCL, 0o644))
        except FileExistsError:
            return False
        tmp = self.root / "tmp" / event.event_id
        tmp.write_bytes(event.to_json())
        tmp.rename(self.root / "new" / event.event_id)  # renommage atomique : jamais de fichier à moitié écrit
        return True

    def pending(self) -> list[tuple[Path, JobEvent]]:
        out = []
        for path in (self.root / "new").iterdir():
            try:
                out.append((path, JobEvent.from_json(path.read_bytes())))
            except (ValueError, TypeError):
                path.rename(self.root / "bad" / path.name)
        return sorted(out, key=lambda pe: pe[1].ts)

    def purge_seen(self, older_than_s: float = 7 * 86400) -> int:
        limit, n = time.time() - older_than_s, 0
        for p in (self.root / "seen").iterdir():
            if p.stat().st_mtime < limit:
                p.unlink()
                n += 1
        return n
