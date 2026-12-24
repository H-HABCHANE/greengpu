"""Relais : publie la boîte d'envoi sur le bus et n'efface un message qu'après confirmation."""

import os
import sys
import time
from collections.abc import Callable

from .buses import open_bus
from .spool import Spool


def run(spool: Spool, url: str, stop: Callable[[], bool] = lambda: False, period: float = 0.05,
        retry: float = 1.0, opener=open_bus) -> None:
    crash = os.environ.get("GREENGPU_CRASH_AFTER_PUBLISH") == "1"  # panne provoquée, pour les essais
    bus, next_purge = None, 0.0
    while not stop():
        try:
            if time.time() > next_purge:
                spool.purge_seen()
                next_purge = time.time() + 3600
            for path, event in spool.pending():
                bus = bus or opener(url)
                bus.publish(event)
                if crash:
                    os._exit(3)
                path.unlink()
        except Exception as e:  # bus injoignable : les messages restent sur disque, on réessaie
            print(f"[relais] {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            if bus:
                try:
                    bus.close()
                except Exception:
                    pass
            bus = None
            time.sleep(retry)
        time.sleep(period)
    if bus:
        bus.close()
