"""Run via python -B -m houanxin. Exports require an explicit --output path."""

import argparse
from pathlib import Path

from .engine import Simulation
from .export import export_run, summary
from .features import generate_rows
from .scenarios import preset
from .schemas import canonical, parse_time


def main() -> None:
    parser = argparse.ArgumentParser(description="HouAnxin synthetic-only Phase 1 simulator (no ML)")
    parser.add_argument("--scenario", choices=("A", "B", "C"), required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output", type=Path, help="Private export root; existing run directories are never overwritten")
    parser.add_argument("--until", type=parse_time, help="Optional timezone-aware partial observation cutoff")
    parser.add_argument("--interval-seconds", type=int, default=60)
    args = parser.parse_args()
    if args.interval_seconds < 1:
        parser.error("--interval-seconds must be positive")
    simulation = Simulation(preset(args.scenario), args.seed)
    if args.until is None:
        simulation.run()
    else:
        simulation.advance_to(args.until)
    if args.output is None:
        print(canonical(summary(simulation, generate_rows(simulation.events, simulation.now, args.interval_seconds))))
    else:
        destination, report = export_run(simulation, args.output, args.interval_seconds)
        print(canonical({"output": str(destination), **report}))


if __name__ == "__main__":
    main()
