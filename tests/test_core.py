import json
import time

import pytest

from greengpu.carbon import co2_grams
from greengpu.cli import main
from greengpu.collectors import RaplCollector, SimulatedCollector
from greengpu.meter import Meter
from greengpu.report import to_markdown


def test_co2_france():
    # 1 kWh x PUE 1.0 x 56 g/kWh
    assert co2_grams(1.0, "FR", pue=1.0) == pytest.approx(56)


def test_unknown_country():
    with pytest.raises(ValueError):
        co2_grams(1.0, "XX")


def test_meter_simulated_energy_matches_power():
    with Meter(collectors=[SimulatedCollector({"gpu:sim": 100.0})], interval_s=0.05) as m:
        time.sleep(0.3)
    r = m.report
    # 100 W pendant ~0.3 s -> ~30 J
    assert r.energy_j["gpu:sim"] == pytest.approx(100 * r.duration_s, rel=0.05)
    assert r.avg_power_w == pytest.approx(100, rel=0.05)
    assert r.samples and all(w == pytest.approx(100, rel=0.2) for _, w in r.samples)


def test_rapl_handles_counter_wraparound(tmp_path):
    zone = tmp_path / "intel-rapl:0"
    zone.mkdir()
    (zone / "name").write_text("package-0\n")
    (zone / "max_energy_range_uj").write_text("1000000\n")
    (zone / "energy_uj").write_text("900000\n")
    c = RaplCollector(root=tmp_path)
    assert c.read() == {"cpu:intel-rapl:0:package-0": 0.0}
    (zone / "energy_uj").write_text("100000\n")  # a bouclé : +200000 uJ
    assert c.read()["cpu:intel-rapl:0:package-0"] == pytest.approx(0.2)


def test_cli_run_and_report(tmp_path):
    out = tmp_path / "run.json"
    code = main(["run", "--collector", "sim", "--interval", "0.05", "--out", str(out), "--",
                 "python", "-c", "import time; time.sleep(0.2)"])
    assert code == 0
    data = json.loads(out.read_text())
    assert data["energy_kwh"] > 0 and data["exit_code"] == 0
    md = to_markdown([data])
    assert "Rapport énergie et carbone" in md and data["name"] in md


def test_cli_propagates_exit_code(tmp_path):
    code = main(["run", "--collector", "sim", "--out", str(tmp_path / "r.json"), "--",
                 "python", "-c", "raise SystemExit(3)"])
    assert code == 3
