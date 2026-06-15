from pathlib import Path

import parmed as pmd


ROOT = Path(__file__).resolve().parents[1]
PRMTOP = ROOT / "work_gaff" / "ligand.prmtop"
INPCRD = ROOT / "work_gaff" / "ligand.inpcrd"
TOP_OUT = ROOT / "outputs" / "ligand.top"
GRO_OUT = ROOT / "outputs" / "ligand.gro"


def main() -> None:
    structure = pmd.load_file(str(PRMTOP), str(INPCRD))

    total_charge = sum(atom.charge for atom in structure.atoms)
    if abs(total_charge) > 1.0e-6:
        # Remove antechamber/Amber-to-GROMACS charge rounding residual.
        atom = max(structure.atoms, key=lambda item: abs(item.charge))
        atom.charge -= total_charge

    structure.save(str(TOP_OUT), overwrite=True)
    structure.save(str(GRO_OUT), overwrite=True)

    print(f"Wrote {TOP_OUT}")
    print(f"Wrote {GRO_OUT}")
    print(f"Atoms: {len(structure.atoms)}")
    print(f"Bonds: {len(structure.bonds)}")
    print(f"Angles: {len(structure.angles)}")
    print(f"Dihedrals: {len(structure.dihedrals)}")
    print(f"Final charge: {sum(atom.charge for atom in structure.atoms):.8f}")


if __name__ == "__main__":
    main()
