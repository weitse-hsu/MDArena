#!/usr/bin/env python3
"""Find protein-ligand hydrogen bonds over a trajectory with MDAnalysis."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import MDAnalysis as mda
from MDAnalysis.analysis.hydrogenbonds.hbond_analysis import HydrogenBondAnalysis


DEFAULT_TOPOLOGY = Path("md.tpr")
DEFAULT_TRAJECTORY = Path("md.xtc")
DEFAULT_OUTPUT = Path("outputs/hydrogen_bonds.csv")
DEFAULT_LIGAND_SELECTION = "resname unk"
PROTEIN_SELECTION = "protein"


def first_existing(*paths: Path) -> Path:
    for path in paths:
        if path.exists():
            return path
    return paths[0]


def parse_args() -> argparse.Namespace:
    script_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Analyse protein-ligand hydrogen bonds over time."
    )
    parser.add_argument(
        "--topology",
        type=Path,
        default=first_existing(DEFAULT_TOPOLOGY, script_dir / "md.tpr"),
        help="GROMACS TPR topology file.",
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
    parser.add_argument(
        "--ligand-selection",
        default=DEFAULT_LIGAND_SELECTION,
        help="MDAnalysis selection for the ligand.",
    )
    parser.add_argument(
        "--distance-cutoff-nm",
        type=float,
        default=0.35,
        help="Donor-acceptor distance cutoff in nm.",
    )
    parser.add_argument(
        "--angle-cutoff-deg",
        type=float,
        default=150.0,
        help="Donor-hydrogen-acceptor angle cutoff in degrees.",
    )
    return parser.parse_args()


def require_atoms(group: mda.AtomGroup, label: str) -> None:
    if group.n_atoms == 0:
        raise ValueError(f"No atoms found for {label}")


def atom_label(atom: mda.Atom) -> str:
    return f"{atom.resname} {atom.resid} {atom.name}"


def trajectory_times_by_frame(universe: mda.Universe) -> dict[int, float]:
    times = {timestep.frame: timestep.time for timestep in universe.trajectory}
    universe.trajectory[0]
    return times


def main() -> None:
    args = parse_args()

    universe = mda.Universe(args.topology, args.trajectory)
    require_atoms(universe.select_atoms(PROTEIN_SELECTION), "protein")
    require_atoms(universe.select_atoms(args.ligand_selection), "ligand")
    times_by_frame = trajectory_times_by_frame(universe)

    analysis = HydrogenBondAnalysis(
        universe=universe,
        d_a_cutoff=args.distance_cutoff_nm * 10.0,
        d_h_a_angle_cutoff=args.angle_cutoff_deg,
        between=[
            [PROTEIN_SELECTION, args.ligand_selection],
            [args.ligand_selection, PROTEIN_SELECTION],
        ],
        update_selections=False,
    )
    analysis.run()

    rows_by_key = {}
    for (
        frame,
        donor_idx,
        _hydrogen_idx,
        acceptor_idx,
        distance_a,
        angle_deg,
    ) in analysis.results.hbonds:
        donor = universe.atoms[int(donor_idx)]
        acceptor = universe.atoms[int(acceptor_idx)]
        time_ps = times_by_frame[int(frame)]
        donor_text = atom_label(donor)
        acceptor_text = atom_label(acceptor)
        distance_nm = distance_a / 10.0
        key = (time_ps, donor_text, acceptor_text)
        row = (time_ps, donor_text, acceptor_text, distance_nm, angle_deg)

        previous = rows_by_key.get(key)
        if previous is None or (angle_deg, -distance_nm) > (
            previous[4],
            -previous[3],
        ):
            rows_by_key[key] = row

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["time_ps", "donor", "acceptor", "distance_nm", "angle_deg"])

        for time_ps, donor, acceptor, distance_nm, angle_deg in sorted(
            rows_by_key.values(), key=lambda item: (item[0], item[1], item[2])
        ):
            writer.writerow(
                [
                    f"{time_ps:.6f}",
                    donor,
                    acceptor,
                    f"{distance_nm:.6f}",
                    f"{angle_deg:.6f}",
                ]
            )


if __name__ == "__main__":
    main()
