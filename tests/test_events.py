import json
import os
import subprocess
from pathlib import Path

import pytest

from greengpu.events import relay
from greengpu.events.buses import deliver, open_bus
from greengpu.events.model import FINISHED, STARTED, JobEvent
from greengpu.events.reconcile import parse
from greengpu.events.spool import Spool
from greengpu.events.store import Store

HOOK = Path(__file__).parents[1] / "deploy/slurm/job-event.sh"


class FakeBus:
    """Simulateur de bus : tombe en panne à la demande, sans Slurm ni réseau."""

    def __init__(self, failures=0):
        self.failures, self.sent = failures, []

    def publish(self, event):
        if self.failures:
            self.failures -= 1
            raise ConnectionError("bus arrêté")
        self.sent.append(event)

    def close(self):
        pass


def run_relay(spool, bus, rounds=5):
    ticks = iter(range(rounds))
    relay.run(spool, "fake://", stop=lambda: next(ticks, None) is None, period=0, retry=0, opener=lambda _: bus)


def hook(spool, **env):
    return subprocess.run([HOOK], env={"PATH": os.environ["PATH"], "GREENGPU_SPOOL": str(spool), **env}).returncode


def test_message_round_trip_and_version():
    e = JobEvent("demo", 7, FINISHED, 1.5, exit_code=3, signal=0)
    assert JobEvent.from_json(e.to_json()) == e
    assert json.loads(e.to_json())["event_id"] == "demo.7.0.FINISHED"
    with pytest.raises(ValueError):
        JobEvent.from_json(e.to_json().replace(b'"version":1', b'"version":2'))


def test_messages_survive_a_bus_failure_in_order(tmp_path):
    spool = Spool(tmp_path)
    spool.put(JobEvent("demo", 1, FINISHED, 2.0))
    spool.put(JobEvent("demo", 1, STARTED, 1.0))
    bus = FakeBus(failures=2)
    run_relay(spool, bus)
    assert [e.state for e in bus.sent] == [STARTED, FINISHED]
    assert spool.pending() == []


def test_same_fact_is_emitted_once(tmp_path):
    spool, e = Spool(tmp_path), JobEvent("demo", 1, FINISHED, 1.0)
    assert spool.put(e) and not spool.put(e)
    run_relay(spool, FakeBus())
    assert not spool.put(e)


def test_unreadable_file_does_not_block_the_others(tmp_path):
    spool = Spool(tmp_path)
    (tmp_path / "new" / "x").write_text("{")
    spool.put(JobEvent("demo", 1, STARTED, 1.0))
    bus = FakeBus()
    run_relay(spool, bus)
    assert len(bus.sent) == 1 and (tmp_path / "bad" / "x").exists()


def test_store_ignores_duplicates_and_disorder(tmp_path):
    store = Store(str(tmp_path / "a.db"))
    end = JobEvent("demo", 1, FINISHED, 2.0, exit_code=1)
    for e in (end, JobEvent("demo", 1, STARTED, 1.0), end):
        store.add(e)
    assert store.job("demo", 1)["state"] == FINISHED
    assert store.db.execute("SELECT COUNT(*), SUM(deliveries) FROM events").fetchone() == (2, 3)
    store.add(JobEvent("demo", 1, STARTED, 3.0, restart=1))  # job remis en file : nouvelle tentative
    assert store.job("demo", 1)["state"] == STARTED


def test_reconcile_keeps_only_final_states():
    events = parse("1 CANCELLED 0\n2 RUNNING 0\n3 NODE_FAIL 2\n", "demo", 9.0)
    assert [(e.job_id, e.reason, e.restart) for e in events] == [(1, "CANCELLED", 0), (3, "NODE_FAIL", 2)]


def test_hook_writes_the_expected_format(tmp_path):
    spool = Spool(tmp_path)
    base = {"SLURM_JOB_ID": "12", "SLURM_CLUSTER_NAME": "demo"}
    assert hook(tmp_path, **base, SLURM_SCRIPT_CONTEXT="prolog_slurmctld") == 0
    assert hook(tmp_path, **base, SLURM_SCRIPT_CONTEXT="epilog_slurmctld", SLURM_JOB_EXIT_CODE="768") == 0
    assert hook(tmp_path, **base, SLURM_SCRIPT_CONTEXT="epilog_slurmctld", SLURM_JOB_EXIT_CODE="768") == 0
    start, end = [e for _, e in spool.pending()]
    assert (start.state, start.exit_code) == (STARTED, None)
    assert (end.event_id, end.exit_code, end.signal) == ("demo.12.0.FINISHED", 3, 0)


def test_hook_never_fails_and_cleans_its_input(tmp_path):
    assert hook(tmp_path / "absent", SLURM_JOB_ID="1") == 0  # disque plein ou dossier absent : le job continue
    Spool(tmp_path)
    assert hook(tmp_path, SLURM_JOB_ID="1", SLURM_CLUSTER_NAME='../a","x":"') == 0
    assert [p.name for p in (tmp_path / "new").iterdir()] == ["ax.1.0.STARTED"]


def test_unknown_bus_is_refused():
    with pytest.raises(ValueError):
        open_bus("http://localhost")


def test_unreadable_message_is_skipped():
    got = []
    for raw in (b"{", b"{}", JobEvent("demo", 1, STARTED, 1.0).to_json()):
        deliver(raw, got.append)
    assert len(got) == 1
