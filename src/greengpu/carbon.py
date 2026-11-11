"""Intensité carbone moyenne de l'électricité (gCO2e/kWh).

Valeurs annuelles moyennes indicatives (ordre de grandeur, sources type
Ember / ADEME). À remplacer par une source temps réel (RTE éCO2mix,
Electricity Maps) dans une version ultérieure.
"""

GRID_INTENSITY_G_PER_KWH = {
    "FR": 56,
    "SE": 41,
    "NO": 30,
    "CH": 46,
    "ES": 160,
    "GB": 210,
    "IT": 330,
    "DE": 380,
    "NL": 330,
    "PL": 660,
    "US": 370,
    "CN": 560,
    "IN": 710,
    "MA": 610,
    "WORLD": 480,
}

# Power Usage Effectiveness : énergie totale du datacenter / énergie IT.
DEFAULT_PUE = 1.4


def intensity(country: str) -> float:
    try:
        return GRID_INTENSITY_G_PER_KWH[country.upper()]
    except KeyError:
        raise ValueError(
            f"pays inconnu : {country!r}. Disponibles : {', '.join(sorted(GRID_INTENSITY_G_PER_KWH))}"
        ) from None


def co2_grams(energy_kwh: float, country: str = "FR", pue: float = DEFAULT_PUE) -> float:
    return energy_kwh * pue * intensity(country)
