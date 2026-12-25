"""Objective handling via the Python API. Only the run subcommand drives."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    for mode in ("plan", "run"):
        p = commands.add_parser(
            mode,
            help="Validate offline" if mode == "plan" else "Drive or resume through Content Manager",
        )
        p.add_argument("cars", nargs="+", help="Installed car folder IDs in report order")
        if mode == "run":
            p.add_argument("--out", required=True, type=Path)
    p = commands.add_parser("report", help="Regenerate the PDF offline from an objective ZIP")
    p.add_argument("archive", type=Path)
    p.add_argument("--pdf", type=Path)
    args = parser.parse_args()
    from .workflow import plan, replot, run, select_cars

    if args.mode == "report":
        replot(args.archive, args.pdf or args.archive.with_name("Objective_Handling.pdf"))
        return
    from locations import GAME

    cars = select_cars(args.cars, GAME / "content" / "cars")
    if args.mode == "plan":
        plan(cars)
    else:
        run(cars, args.out)


if __name__ == "__main__":
    main()
