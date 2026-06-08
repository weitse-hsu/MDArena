#!/usr/bin/env python3
"""Measure the H87-D317 side-chain heavy-atom minimum distance over time."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import MDAnalysis as mda
from MDAnalysis.lib.distances import distance_array


DEFAULT_STRUCTURE = Path("inputs/structure.gro")
DEFAULT_TOPOLOGY = Path("inputs/topology.tpr")
DEFAULT_TRAJECTORY = Path("inputs/traj.xtc")
DEFAULT_OUTPUT = Path("outputs/distances.csv")
SIDECHAIN_HEAVY_ATOMS = "not name N CA C O OXT and not name H*"


def first_existing(*paths: Path) -> Path:
    for path in paths:
        if path.exists():
            return path
    return paths[0]


def parse_args() -> argparse.Namespace:
    script_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description=(
            "Calculate the minimum heavy-atom side-chain distance between "
            "residue H87 and residue D317 for each frame."
        )
    )
    parser.add_argument(
        "--topology",
        type=Path,
        default=first_existing(
            DEFAULT_STRUCTURE,
            script_dir / "md.gro",
            DEFAULT_TOPOLOGY,
            script_dir / "md.tpr",
        ),
        help=(
            "Structure/topology file carrying residue IDs. Prefer the GRO "
            "when the TPR has renumbered residues from 1."
        ),
    )
    parser.add_argument(
        "--trajectory",
        type=Path,
        default=first_existing(DEFAULT_TRAJECTORY, script_dir / "md.xtc"),
        help="GROMACS XTC trajectory file.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output CSV path.",
    )
    return parser.parse_args()


def require_atoms(group: mda.AtomGroup, label: str) -> None:
    if group.n_atoms == 0:
        raise ValueError(f"No atoms found for {label}")


def print_residue_name(universe: mda.Universe, resid: int) -> None:
    residues = universe.select_atoms(f"resid {resid}").residues
    if len(residues) == 0:
        raise ValueError(f"No residue found with resid {resid}")

    names = sorted(set(residues.resnames))
    print(f"Residue {resid} name: {', '.join(names)}")


def main() -> None:
    args = parse_args()

    universe = mda.Universe(args.topology, args.trajectory)
    print_residue_name(universe, 87)
    print_residue_name(universe, 317)

    h87_sidechain = universe.select_atoms(
        f"resid 87 and {SIDECHAIN_HEAVY_ATOMS}"
    )
    d317_sidechain = universe.select_atoms(
        f"resid 317 and {SIDECHAIN_HEAVY_ATOMS}"
    )

    require_atoms(h87_sidechain, "H87 side-chain heavy atoms")
    require_atoms(d317_sidechain, "D317 side-chain heavy atoms")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["time_ps", "distance_nm"])

        for timestep in universe.trajectory:
            distances_angstrom = distance_array(
                h87_sidechain.positions,
                d317_sidechain.positions,
                box=timestep.dimensions,
            )
            min_distance_nm = distances_angstrom.min() / 10.0
            writer.writerow([f"{timestep.time:.6f}", f"{min_distance_nm:.6f}"])


if __name__ == "__main__":
    main()
