# Essais sur un mini-cluster Slurm

Produit par `bench/essais.py` puis `bench/rapport.py`. Un contrôleur et deux nœuds Slurm 23.11 dans Docker, sur un seul PC portable. 40 jobs pour les délais, 3 répétitions par panne.

| Mesure | NATS JetStream | RabbitMQ | Kafka |
|---|---|---|---|
| Délai médian de notification | 27 ms | 52 ms | 42 ms |
| Délai, 95e centile | 265 ms | 115 ms | 60 ms |
| Délai médian en lisant `squeue` toutes les 5 s | 2832 ms | 2824 ms | 2586 ms |
| Bus arrêté : messages reçus | 60/60 | 60/60 | 60/60 |
| Bus arrêté : rattrapage | 4,4 à 4,6 s | 3,8 à 4,0 s | 21,9 à 31,8 s |
| Client arrêté : messages reçus | 60/60 | 60/60 | 60/60 |
| Client arrêté : rattrapage | 0,2 à 0,2 s | 0,2 à 0,4 s | 6,6 à 6,8 s |
| Relais tué après l'envoi : messages reçus | 30/30 | 30/30 | 30/30 |
| Relais tué : livraisons en double, écartées par le client | 0 | 3 | 3 |
| Job annulé avant son démarrage : avant / après réconciliation | 0 / 1 | 0 / 1 | 0 / 1 |
| Nœud coupé : fin notifiée après | 34 s | 36 s | 40 s |
| Script de prologue, durée médiane | 3,7 ms | 3,7 ms | 3,7 ms |
| Mémoire du bus en fin d'essai | 3.809MiB | 116.3MiB | 193.9MiB |
