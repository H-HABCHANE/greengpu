"""Interface en ligne de commande.

    greengpu run --name train -- python train.py --epochs 3
    greengpu report runs/*.json -o rapport.md
"""

import argparse
import json
import signal
import subprocess
import sys
import urllib.request
from pathlib import Path

from .carbon import DEFAULT_PUE
from .meter import Meter
from .report import to_markdown


def cmd_run(args: argparse.Namespace) -> int:
    if not args.command:
        print("erreur : indiquez la commande après --", file=sys.stderr)
        return 2
    meter = Meter(
        name=args.name or Path(args.command[0]).name,
        collector=args.collector,
        interval_s=args.interval,
        country=args.country,
        pue=args.pue,
    ).start()
    proc = subprocess.Popen(args.command)
    # Ctrl+C est transmis au job ; on mesure jusqu'à sa fin réelle.
    signal.signal(signal.SIGINT, lambda *_: proc.send_signal(signal.SIGINT))
    code = proc.wait()
    report = meter.stop(exit_code=code).to_dict()

    out = Path(args.out or f"greengpu-{report['run_id']}.json")
    out.write_text(json.dumps(report, indent=2))
    print(
        f"\n[greengpu] {report['duration_s']:.1f} s | {report['energy_kwh'] * 1000:.3f} Wh | "
        f"moy. {report['avg_power_w']:.1f} W | {report['co2_g']:.2f} gCO2e "
        f"({report['country']}, collecteurs : {', '.join(report['collectors'])}) -> {out}",
        file=sys.stderr,
    )
    if args.api:
        req = urllib.request.Request(
            args.api.rstrip("/") + "/runs",
            data=json.dumps(report).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            urllib.request.urlopen(req, timeout=10)
        except OSError as e:
            print(f"[greengpu] envoi à l'API impossible : {e}", file=sys.stderr)
    return code


def cmd_report(args: argparse.Namespace) -> int:
    runs = [json.loads(Path(p).read_text()) for p in args.files]
    md = to_markdown(runs)
    if args.output:
        Path(args.output).write_text(md)
    else:
        print(md)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="greengpu", description="Énergie et CO2 des jobs IA/HPC.")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="mesurer une commande")
    r.add_argument("--name")
    r.add_argument("--collector", default="auto", choices=["auto", "rapl", "nvml", "sim"])
    r.add_argument("--interval", type=float, default=1.0, help="période d'échantillonnage (s)")
    r.add_argument("--country", default="FR")
    r.add_argument("--pue", type=float, default=DEFAULT_PUE)
    r.add_argument("--out", help="fichier JSON de sortie")
    r.add_argument("--api", help="URL de l'API GreenGPU où envoyer le résultat")
    r.add_argument("command", nargs=argparse.REMAINDER)
    r.set_defaults(func=cmd_run)

    rep = sub.add_parser("report", help="rapport Markdown à partir de fichiers JSON")
    rep.add_argument("files", nargs="+")
    rep.add_argument("-o", "--output")
    rep.set_defaults(func=cmd_report)

    args = p.parse_args(argv)
    if getattr(args, "command", None) and args.command[0] == "--":
        args.command = args.command[1:]
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
