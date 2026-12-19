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
│  ├─ RaplCollector (CPU, DRAM) │   /runs    │  SQLite          │  /metrics  └─────┬──────┘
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

Comparer des exécutions (écarts en % par rapport à la première) :

```bash
curl "http://localhost:8000/compare?ids=<run_id_1>&ids=<run_id_2>"
```

La base contient deux tables : `runs` (une ligne par exécution) et `energy` (joules par
exécution et par domaine CPU/GPU). Une base créée par la version initiale est migrée
automatiquement.

Sur Slurm, voir [`deploy/slurm-example.sbatch`](deploy/slurm-example.sbatch).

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
- [ ] v0.2 : DaemonSet Kubernetes, plugin Slurm (SPANK/epilog), PostgreSQL
- [ ] v0.3 : intensité carbone temps réel (RTE éCO2mix, Electricity Maps)
- [ ] v0.4 : **modèle de prédiction** de la durée et de l'énergie d'un job avant lancement
- [ ] v0.5 : recommandations (précision mixte, batch size, power capping GPU) avec gain mesuré
- [ ] v0.6 : tableau de bord Grafana fourni, export PDF du rapport

## Licence

Apache-2.0
