#!/usr/bin/env python3
"""Select PepT2-amoxicillin occluded frames from traj_centered3.xtc.

The valid GROMACS TPR is detected and reported.  The default MDAnalysis
topology is prod.gro because it preserves the biological residue ids used by
the existing extraction/reference files; in prod.tpr the same atoms are present
but residue ids are renumbered relative to those labels.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import MDAnalysis as mda
from MDAnalysis.analysis.distances import distance_array


ANALYSIS_DIR = Path(
    "/biggin/b227/linc5735/Documents/PepT2/PepT2_binding_experiments/"
    "ligand_PepT2_binding_experiments/PepT2_canonical_susbtrates_and_inhibitors/"
    "20250409_PepT2_cryo-em-controls_trial_6/amoxicillin/H87P_D342P/"
    "1us_execute_runs/analysis"
)
TRAJECTORY = ANALYSIS_DIR / "traj_centered3.xtc"
STRUCTURE = ANALYSIS_DIR / "prod.gro"

LIGAND_AMINE_SEL = "resname unk and name N3x"
GLU_RESNAMES_SEL = "(resname GLU or resname GLH or resname GLUP or resname GLH1 or resname GLH2)"
E622_CANDIDATES = (
    f"{GLU_RESNAMES_SEL} and resid 622 and name CD",
    f"{GLU_RESNAMES_SEL} and resnum 622 and name CD",
    f"{GLU_RESNAMES_SEL} and resid 412 and name CD",
)


def find_tpr(directory: Path) -> Path:
    prod = directory / "prod.tpr"
    if prod.is_file():
        return prod

    tprs = sorted(directory.glob("*.tpr"))
    if len(tprs) == 1:
        return tprs[0]
    if not tprs:
        raise FileNotFoundError(f"No .tpr file found in {directory}")
    raise ValueError(
        "Multiple .tpr files found and no prod.tpr is present: "
        + ", ".join(str(path) for path in tprs)
    )


def find_structure(directory: Path) -> Path:
    prod = directory / "prod.gro"
    if prod.is_file():
        return prod

    structures = sorted(directory.glob("*.gro"))
    if len(structures) == 1:
        return structures[0]
    if not structures:
        raise FileNotFoundError(f"No .gro file found in {directory}")
    raise ValueError(
        "Multiple .gro files found and no prod.gro is present: "
        + ", ".join(str(path) for path in structures)
    )


def pick_one(universe: mda.Universe, selection: str, label: str):
    atoms = universe.select_atoms(selection)
    if len(atoms) != 1:
        raise ValueError(
            f"{label} selection must match exactly one atom; got {len(atoms)}:\n"
            f"  {selection}"
        )
    return atoms[0]


def resolve_e622_cd(universe: mda.Universe, override: str | None):
    candidates = (override,) if override else E622_CANDIDATES

    for selection in candidates:
        atoms = universe.select_atoms(selection)
        if len(atoms) == 1:
            atom = atoms[0]
            if "resid 412" in selection:
                print(
                    "Warning: no GLU E622 CD atom was found in this topology; "
                    "using mapped selection GLU412:CD."
                )
            return atom, selection
        if len(atoms) > 1:
            raise ValueError(
                f"E622/CD candidate matched {len(atoms)} atoms; refine it:\n"
                f"  {selection}"
            )

    checked = "\n  ".join(candidates)
    raise ValueError(
        "Could not resolve the E622 CD atom. In this dataset, MDAnalysis sees "
        "resid 622 as a POPE lipid; pass --e622-cd-sel if your topology uses a "
        "different mapping. Checked:\n  "
        + checked
    )


def atom_label(atom) -> str:
    return (
        f"{atom.resname}{atom.resid}:{atom.name} "
        f"(atom index {atom.index}, atom id {getattr(atom, 'id', 'NA')})"
    )


def write_pdb(universe: mda.Universe, selection: str, path: Path) -> None:
    atoms = universe.select_atoms(selection)
    if len(atoms) == 0:
        raise ValueError(f"Output selection matched no atoms: {selection}")
    with mda.coordinates.PDB.PDBWriter(str(path), multiframe=False) as writer:
        writer.write(atoms)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Subset traj_centered3.xtc to frames where the ligand amine and "
            "E622/GLU412 CD distance is below the occluded-state cutoff."
        )
    )
    parser.add_argument("--analysis-dir", type=Path, default=ANALYSIS_DIR)
    parser.add_argument("--trajectory", type=Path, default=TRAJECTORY)
    parser.add_argument(
        "--topology",
        type=Path,
        default=None,
        help=(
            "MDAnalysis topology for selections; defaults to prod.gro because "
            "it preserves biological residue ids for this dataset"
        ),
    )
    parser.add_argument("--tpr", type=Path, help="TPR to validate/report; defaults to prod.tpr in --analysis-dir")
    parser.add_argument("--ligand-amine-sel", default=LIGAND_AMINE_SEL)
    parser.add_argument("--e622-cd-sel", help="Override target CD atom selection")
    parser.add_argument("--cutoff", type=float, default=3.5, help="Distance cutoff in Angstrom")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("occluded_e622_subset"),
        help="Directory for CSV, subset trajectory, and representative frame",
    )
    parser.add_argument(
        "--output-selection",
        default="all",
        help="Atoms to write to the subset XTC/PDB; default is all atoms",
    )
    parser.add_argument(
        "--pick",
        choices=("first", "middle", "minimum-distance"),
        default="middle",
        help="Representative frame to save from the selected subset",
    )
    parser.add_argument(
        "--no-subset-xtc",
        action="store_true",
        help="Only write CSV and representative PDB, not the subset trajectory",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    topology = args.topology or find_structure(args.analysis_dir)
    tpr = args.tpr or find_tpr(args.analysis_dir)
    print(f"TPR:        {tpr}")
    print(f"Topology:   {topology}")
    print(f"Trajectory: {args.trajectory}")

    topology_universe = mda.Universe(str(topology))
    pick_one(topology_universe, args.ligand_amine_sel, "ligand amine")
    _, e622_selection = resolve_e622_cd(topology_universe, args.e622_cd_sel)

    universe = mda.Universe(str(topology), str(args.trajectory))

    ligand_amine = pick_one(universe, args.ligand_amine_sel, "ligand amine")
    e622_cd = pick_one(universe, e622_selection, "E622/CD")
    output_atoms = universe.select_atoms(args.output_selection)
    if len(output_atoms) == 0:
        raise ValueError(f"Output selection matched no atoms: {args.output_selection}")

    print(f"Ligand amine: {atom_label(ligand_amine)}")
    print(f"E622/CD atom: {atom_label(e622_cd)}")
    print(f"E622/CD selection: {e622_selection}")
    print(f"Cutoff: {args.cutoff:.3f} A")
    print(f"Output atoms: {len(output_atoms)}")

    csv_path = args.output_dir / "occluded_frames.csv"
    xtc_path = args.output_dir / "occluded_subset.xtc"

    selected: list[tuple[int, float, float]] = []
    writer = None
    if not args.no_subset_xtc:
        writer = mda.Writer(str(xtc_path), n_atoms=len(output_atoms))

    try:
        for ts in universe.trajectory:
            distance = float(
                distance_array(
                    ligand_amine.position[None, :],
                    e622_cd.position[None, :],
                    box=ts.dimensions,
                )[0, 0]
            )
            if distance < args.cutoff:
                selected.append((int(ts.frame), float(ts.time), distance))
                if writer is not None:
                    writer.write(output_atoms)
    finally:
        if writer is not None:
            writer.close()

    with csv_path.open("w", newline="") as handle:
        csv_writer = csv.writer(handle)
        csv_writer.writerow(["frame", "time_ps", "ligand_amine_to_e622_cd_A"])
        csv_writer.writerows(selected)

    if not selected:
        raise RuntimeError(f"No frames passed the {args.cutoff:.3f} A cutoff")

    if args.pick == "first":
        picked_frame, _, picked_distance = selected[0]
    elif args.pick == "minimum-distance":
        picked_frame, _, picked_distance = min(selected, key=lambda row: row[2])
    else:
        picked_frame, _, picked_distance = selected[len(selected) // 2]

    universe.trajectory[picked_frame]
    pdb_path = args.output_dir / f"representative_frame_{picked_frame}.pdb"
    write_pdb(universe, args.output_selection, pdb_path)

    print(f"Selected frames: {len(selected)}")
    print(f"Wrote frame list: {csv_path}")
    if writer is not None:
        print(f"Wrote subset trajectory: {xtc_path}")
    print(
        f"Wrote representative frame: {pdb_path} "
        f"(frame {picked_frame}, distance {picked_distance:.3f} A)"
    )


if __name__ == "__main__":
    main()
