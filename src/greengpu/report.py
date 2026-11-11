"""Rapport lisible (Markdown) d'une ou plusieurs exécutions.

Le rapport reprend les informations demandées pour documenter la consommation
d'énergie d'un entraînement (cf. AI Act, art. 53 et annexe XI pour les modèles
d'IA à usage général). Il ne constitue pas un avis juridique.
"""


def _equivalents(co2_g: float) -> str:
    km_car = co2_g / 120  # ~120 gCO2e/km voiture thermique moyenne
    phone = co2_g / 8  # ~8 gCO2e par recharge de smartphone
    return f"≈ {km_car * 1000:.0f} m en voiture ou {phone:.2g} recharge(s) de smartphone"


def _wh(kwh: float) -> str:
    return f"{kwh:.3f} kWh" if kwh >= 1 else f"{kwh * 1000:.3f} Wh"


def to_markdown(runs: list[dict]) -> str:
    total_kwh = sum(r["energy_kwh"] for r in runs)
    total_co2 = sum(r["co2_g"] for r in runs)
    total_s = sum(r["duration_s"] for r in runs)
    lines = [
        "# Rapport énergie et carbone (GreenGPU)",
        "",
        f"- Exécutions : **{len(runs)}**",
        f"- Durée totale : **{total_s / 3600:.3f} h**",
        f"- Énergie totale (IT) : **{_wh(total_kwh)}**",
        f"- Émissions estimées : **{total_co2:.3g} gCO2e** ({_equivalents(total_co2)})",
        "",
        "## Détail par exécution",
        "",
        "| Nom | Début (UTC) | Durée (s) | Énergie (Wh) | Puissance moy. (W) | Pic (W) | CO2e (g) | Pays / PUE | Job Slurm |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in runs:
        lines.append(
            f"| {r['name']} | {r['started_at']} | {r['duration_s']:.1f} | {r['energy_kwh'] * 1000:.3f} | "
            f"{r['avg_power_w']:.1f} | {r['peak_power_w']:.1f} | {r['co2_g']:.3g} | "
            f"{r['country']} / {r['pue']} | {r.get('slurm_job_id') or '-'} |"
        )
    lines += [
        "",
        "## Méthodologie",
        "",
        "- Énergie mesurée par compteurs matériels : "
        + ", ".join(sorted({c for r in runs for c in r["collectors"]}))
        + " (rapl = CPU/DRAM Intel, nvml = GPU NVIDIA, sim = valeurs simulées).",
        "- Émissions = énergie IT × PUE × intensité carbone moyenne du réseau électrique du pays.",
        "- Les valeurs `sim` ne sont pas des mesures réelles et ne doivent pas être déclarées.",
    ]
    return "\n".join(lines) + "\n"
