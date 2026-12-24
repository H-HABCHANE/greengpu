# GreenGPU

**Combien d'énergie et de CO2 coûte votre entraînement IA ou votre job HPC ?**

GreenGPU mesure la consommation réelle (CPU via Intel RAPL, GPU NVIDIA via NVML) de
n'importe quelle commande, sur un poste, un cluster **Slurm** ou un pod **Kubernetes**.
Il calcule les émissions de CO2 et produit un rapport utilisable pour la documentation
énergétique demandée par l'**AI Act** européen et le reporting **CSRD**.

```bash
greengpu run --name train-resnet -- python train.py --epochs 10
# [greengpu] 812.4 s | 61.237 Wh | moy. 271.3 W | 4.80 gCO2e (FR, collecteurs : rapl, nvml)
```

## Pourquoi

| Outil existant | Limite |
|---|---|
| CodeCarbon, carbontracker, eco2AI | Bibliothèques à intégrer dans le code, pas de plateforme centrale |
| Meta GCM | Monitoring de cluster Slurm, sans carbone ni reporting |
| Run:ai, CAST AI | Commerciaux, orientés cloud, sans rapport réglementaire |

GreenGPU vise le chaînon manquant : **sans modifier le code**, sur **Slurm et Kubernetes**,
avec **prédiction** du coût avant lancement et **rapport** prêt à l'emploi.

## Architecture

```
 nœud de calcul (Slurm / K8s / poste)            serveur
┌───────────────────────────────┐     HTTP   ┌──────────────────┐   scrape   ┌────────────┐
│ greengpu run -- <commande>    │ ─────────► │ API FastAPI      │ ◄───────── │ Prometheus │
│  ├─ RaplCollector (CPU, DRAM) │   /runs    │  SQLite/Postgres │  /metrics  └─────┬──────┘
│  ├─ NvmlCollector (GPU)       │            │  /report (AI Act)│                  │
│  └─ Meter (thread, intégrale) │            └──────────────────┘            ┌─────▼──────┐
└───────────────────────────────┘                                            │  Grafana   │
                                                                             └────────────┘
```

## Démarrage rapide

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,api,gpu]"
pytest

# Mesurer une commande
greengpu run -- python mon_script.py

# Rapport Markdown
greengpu report greengpu-*.json -o rapport.md

# Stack complète : API + Prometheus + Grafana
docker compose up --build
greengpu run --api http://localhost:8000 -- python mon_script.py
# API : http://localhost:8000/docs   Grafana : http://localhost:3000
```

Sur Slurm, voir [`deploy/slurm-example.sbatch`](deploy/slurm-example.sbatch).

## Notifications temps réel des jobs Slurm

Au lieu d'interroger `squeue` en boucle, une application reçoit un message à chaque début et fin de job, par
**NATS JetStream**, **RabbitMQ** ou **Kafka**.

```
 slurmctld                                                                    application
┌──────────────────────────────┐        ┌────────┐        ┌─────────────┐    ┌────────────────────────┐
│ prologue / épilogue          │        │ relais │ ─────► │ NATS,       │ ─► │ greengpu events consume│
│  └─ écrit un fichier local ──┼──────► │        │ ◄───── │ RabbitMQ ou │    │  └─ SQLite, doublons   │
│ réconciliation (squeue, rare)│        └────────┘ accusé │ Kafka       │    │     écartés            │
└──────────────────────────────┘                          └─────────────┘    └────────────────────────┘
```

- **Le calcul ne dépend jamais du bus.** Le script de prologue écrit un fichier local et rend toujours 0 : un prologue en
  échec remettrait le job en file.
- **Rien n'est effacé sans accusé de réception.** La livraison est « au moins une fois » ; l'identifiant déterministe
  (`cluster.job.tentative.état`) permet d'écarter les doublons.
- **Un job annulé avant son démarrage n'a ni prologue ni épilogue.** `greengpu events reconcile`, à lancer de temps en
  temps, retrouve ces fins manquantes.

```bash
pip install -e ".[events]"
export COMPOSE_FILE=deploy/slurm/compose.yml
docker compose --profile nats up -d --build            # un contrôleur, deux nœuds, le relais et NATS
greengpu events consume --bus nats://127.0.0.1:4222 &  # affiche chaque message
docker compose exec ctld sbatch -o /dev/null --wrap "sleep 2"
```

### Résultats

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
| Mémoire du bus en fin d'essai | 3,8 Mio | 116 Mio | 194 Mio |

Le cluster est réel (Slurm 23.11) mais minuscule : un contrôleur et deux nœuds dans Docker, sur un PC portable. Ces
chiffres comparent des comportements, pas les performances maximales des bus. Essais : `python bench/essais.py nats`.

**Choix pour ce besoin : NATS JetStream.** Les trois bus livrent tous les messages. NATS est ici le plus léger, reprend vite
et écarte lui-même les doublons. RabbitMQ convient aussi, surtout s'il est déjà installé. Kafka reprend plus lentement
après un arrêt brutal d'un client, le temps qu'il le déclare mort (10 s dans ce réglage, 45 s par défaut) ; il se justifie
plutôt pour un gros volume ou un long historique à relire.

### Limites

- Pas encore essayé sur un cluster de production, ni avec des milliers de jobs simultanés.
- Démonstration sans TLS ni comptes séparés ; un seul serveur par bus, donc pas de haute disponibilité.
- L'épilogue donne le code de sortie, pas la cause exacte (délai dépassé, annulation en cours de calcul).
- Avec RabbitMQ, la file du client doit exister avant la publication ; sinon le relais garde les messages et réessaie.
- Les identifiants déjà émis sont oubliés après 7 jours : un numéro de job réutilisé avant ce délai serait ignoré.

En Python :

```python
from greengpu.meter import Meter

with Meter(name="train") as m:
    train()
print(m.report.energy_kwh, m.report.co2_g)
```

## Accès aux capteurs

Les compteurs RAPL sont lisibles par root uniquement par défaut. Pour un usage sans root :

```bash
sudo chmod o+r /sys/class/powercap/intel-rapl:*/energy_uj   # temporaire, jusqu'au redémarrage
```

Sans capteur accessible, GreenGPU affiche un avertissement et utilise des **valeurs simulées**
(collecteur `sim`), signalées comme telles dans le rapport.

## Méthodologie

- Énergie : différence des compteurs cumulés matériels (gestion du rebouclage RAPL),
  donc indépendante de la fréquence d'échantillonnage.
- CO2e = énergie IT × PUE (défaut 1,4) × intensité carbone moyenne du pays (`--country`).

## Feuille de route

- [x] v0.1 : mesure CPU/GPU, CLI, rapport, API, métriques Prometheus, Docker, CI
- [x] v0.2 : notifications Slurm par prologue et épilogue (NATS, RabbitMQ, Kafka)
- [ ] DaemonSet Kubernetes, PostgreSQL
- [ ] v0.3 : intensité carbone temps réel (RTE éCO2mix, Electricity Maps)
- [ ] v0.4 : **modèle de prédiction** de la durée et de l'énergie d'un job avant lancement
- [ ] v0.5 : recommandations (précision mixte, batch size, power capping GPU) avec gain mesuré
- [ ] v0.6 : tableau de bord Grafana fourni, export PDF du rapport

## Licence

Apache-2.0
