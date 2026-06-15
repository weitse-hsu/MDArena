from pathlib import Path
import csv

import MDAnalysis as mda
from MDAnalysis.analysis import align, rms


u = mda.Universe("slco2a1/md.tpr", "slco2a1/md.xtc")
ref = mda.Universe("slco2a1/md.tpr", "slco2a1/md.xtc")
ref.trajectory[0]

backbone = "protein and backbone"
ligand = "resname ZLK and not name H*"
lig = u.select_atoms(ligand)
lig_ref = ref.select_atoms(ligand)

Path("outputs").mkdir(exist_ok=True)
with open("outputs/ligand_rmsd.csv", "w", newline="") as fh:
    out = csv.writer(fh)
    out.writerow(["time_ps", "ligand_pose_rmsd_nm", "ligand_conformation_rmsd_nm"])
    for ts in u.trajectory:
        align.alignto(u, ref, select=backbone)
        pose = rms.rmsd(lig.positions, lig_ref.positions) / 10.0
        conf = rms.rmsd(lig.positions, lig_ref.positions, center=True, superposition=True) / 10.0
        out.writerow([f"{ts.time:.3f}", f"{pose:.6f}", f"{conf:.6f}"])
