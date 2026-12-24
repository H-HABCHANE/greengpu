"""Écrit reports/ESSAIS_BUS.md à partir de reports/essais_<bus>.json."""

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "reports"
NAMES = {"nats": "NATS JetStream", "rabbitmq": "RabbitMQ", "kafka": "Kafka"}


def f(x: float, d: int = 0) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def main() -> None:
    res = {b: json.loads((OUT / f"essais_{b}.json").read_text()) for b in NAMES if (OUT / f"essais_{b}.json").exists()}
    rows = [["Mesure", *(NAMES[b] for b in res)]]

    def add(label, cell):
        rows.append([label, *(cell(r) for r in res.values())])

    def total(r, name, key):
        return sum(t[key] for t in r[name])

    def catch_up(name):
        return lambda r: f"{f(min(t['catch_up_s'] for t in r[name]), 1)} à {f(max(t['catch_up_s'] for t in r[name]), 1)} s"

    add("Délai médian de notification", lambda r: f"{f(r['nominal']['median_ms'])} ms")
    add("Délai, 95e centile", lambda r: f"{f(r['nominal']['p95_ms'])} ms")
    add("Délai médian en lisant `squeue` toutes les 5 s", lambda r: f"{f(r['nominal']['polling_median_ms'])} ms")
    for name, label in (("bus_down", "Bus arrêté"), ("client_down", "Client arrêté"), ("relay_crash", "Relais tué après l'envoi")):
        add(f"{label} : messages reçus", lambda r, n=name: f"{total(r, n, 'received')}/{total(r, n, 'expected')}")
        if name != "relay_crash":
            add(f"{label} : rattrapage", catch_up(name))
    add("Relais tué : livraisons en double, écartées par le client", lambda r: str(total(r, "relay_crash", "extra_deliveries")))
    add("Job annulé avant son démarrage : avant / après réconciliation",
        lambda r: f"{r['cancelled_before_start']['before']} / {r['cancelled_before_start']['after']}")
    add("Nœud coupé : fin notifiée après", lambda r: f"{f(r['node_lost']['notified_after_s'])} s")
    add("Script de prologue, durée médiane", lambda r: f"{f(r['hook_cost']['median_ms'], 1)} ms")
    add("Mémoire du bus en fin d'essai", lambda r: r["bus_memory"])
    table = ["| " + " | ".join(x) + " |" for x in rows]
    table.insert(1, "|" + "---|" * len(rows[0]))
    text = ["# Essais sur un mini-cluster Slurm", "",
            "Produit par `bench/essais.py` puis `bench/rapport.py`. Un contrôleur et deux nœuds Slurm 23.11 dans Docker, "
            "sur un seul PC portable. 40 jobs pour les délais, 3 répétitions par panne.", "", *table, ""]
    (OUT / "ESSAIS_BUS.md").write_text("\n".join(text))
    print("\n".join(table))


if __name__ == "__main__":
    main()
