#!/usr/bin/env python3
"""
Identify the most open intracellular gate conformation in a TPC2 MD trajectory.

Definition of intracellular gate:
    Thr308, Tyr312, Leu690, Leu694

Method:
    For each trajectory frame, compute the minimum heavy-atom distance
    between the two S6 helices forming the intracellular gate:
        Chain A: Thr308 + Tyr312
        Chain B: Leu690 + Leu694

    The frame with the largest minimum inter-helical distance is taken
    as the most open state.

Outputs:
    outputs/gate_distances.csv
    outputs/most_open_frame.pdb
    outputs/most_open_frame_index.txt

Usage:
    python find_most_open_tpc2.py topology.pdb trajectory.xtc

Requirements:
    pip install MDAnalysis numpy pandas
"""

from pathlib import Path
import sys

import numpy as np
import pandas as pd
import MDAnalysis as mda
from MDAnalysis.analysis.distances import distance_array


def main(topology_file, trajectory_file):
    # ------------------------------------------------------------------
    # Create output directory
    # ------------------------------------------------------------------
    outdir = Path("outputs")
    outdir.mkdir(exist_ok=True)

    # ------------------------------------------------------------------
    # Load trajectory
    # ------------------------------------------------------------------
    print("Loading trajectory...")
    u = mda.Universe(topology_file, trajectory_file)

    # ------------------------------------------------------------------
    # Gate residue selections
    #
    # Heavy atoms are used because side-chain heavy atoms define the
    # steric constriction of the pore more meaningfully than hydrogens.
    #
    # The intracellular gate is quantified as the minimum heavy-atom
    # distance between the two opposing S6 constriction regions.
    # ------------------------------------------------------------------
    gate_side_1 = u.select_atoms("(resid 308 312) and not name H*")

    gate_side_2 = u.select_atoms("(resid 690 694) and not name H*")

    if len(gate_side_1) == 0:
        raise ValueError("No atoms found for residues 308 and 312.")

    if len(gate_side_2) == 0:
        raise ValueError("No atoms found for residues 690 and 694.")

    print(
        f"Selected {len(gate_side_1)} atoms from residues "
        "308/312 and "
        f"{len(gate_side_2)} atoms from residues 690/694."
    )

    # ------------------------------------------------------------------
    # Analyse trajectory
    # ------------------------------------------------------------------
    frame_indices = []
    gate_distances = []

    max_distance = -np.inf
    max_frame = None

    print("Scanning trajectory...")

    for ts in u.trajectory:
        # Pairwise heavy-atom distances between opposing gate residues
        dmat = distance_array(
            gate_side_1.positions,
            gate_side_2.positions,
            box=ts.dimensions,
        )

        # Minimum separation defining pore constriction
        gate_distance = np.min(dmat)

        frame_indices.append(ts.frame)
        gate_distances.append(gate_distance)

        if gate_distance > max_distance:
            max_distance = gate_distance
            max_frame = ts.frame

    # ------------------------------------------------------------------
    # Save distance profile
    # ------------------------------------------------------------------
    df = pd.DataFrame(
        {
            "frame": frame_indices,
            "gate_distance_A": gate_distances,
        }
    )

    csv_file = outdir / "gate_distances.csv"
    df.to_csv(csv_file, index=False)

    # ------------------------------------------------------------------
    # Extract most open frame
    # ------------------------------------------------------------------
    print(f"Most open frame: {max_frame} (gate distance = {max_distance:.3f} Å)")

    u.trajectory[max_frame]

    pdb_file = outdir / "most_open_frame.pdb"

    with mda.Writer(str(pdb_file), multiframe=False) as W:
        W.write(u.atoms)

    with open(outdir / "most_open_frame_index.txt", "w") as fh:
        fh.write(f"frame={max_frame}\n")
        fh.write(f"gate_distance_A={max_distance:.6f}\n")

    print(f"Saved structure to: {pdb_file}")
    print("Done.")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage:\n    python find_most_open_tpc2.py topology.pdb trajectory.xtc")
        sys.exit(1)

    topology = sys.argv[1]
    trajectory = sys.argv[2]

    main(topology, trajectory)
