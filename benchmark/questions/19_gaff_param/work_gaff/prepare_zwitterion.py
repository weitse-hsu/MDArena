from pathlib import Path

from rdkit import Chem
from rdkit.Chem import AllChem


ROOT = Path(__file__).resolve().parents[1]
SMILES_IN = ROOT / "ala-phe.smiles"
SDF_OUT = ROOT / "work_gaff" / "ligand_zwitterion.sdf"

# Physiological Ala-Phe: N-terminus is ammonium, C-terminus is carboxylate.
ZWITTERION = "C[C@H]([NH3+])C(=O)N[C@@H](Cc1ccccc1)C(=O)[O-]"


def main() -> None:
    mol = Chem.MolFromSmiles(ZWITTERION)
    if mol is None:
        raise RuntimeError("RDKit could not parse the zwitterionic SMILES")

    mol = Chem.AddHs(mol)
    params = AllChem.ETKDGv3()
    params.randomSeed = 20260610
    params.enforceChirality = True
    status = AllChem.EmbedMolecule(mol, params)
    if status != 0:
        raise RuntimeError(f"RDKit embedding failed with status {status}")

    if AllChem.MMFFHasAllMoleculeParams(mol):
        AllChem.MMFFOptimizeMolecule(mol, maxIters=500)
    else:
        AllChem.UFFOptimizeMolecule(mol, maxIters=500)

    mol.SetProp("_Name", "LIG")
    mol.SetProp("source_smiles", SMILES_IN.read_text().strip())
    mol.SetProp("physiological_smiles", ZWITTERION)

    writer = Chem.SDWriter(str(SDF_OUT))
    writer.write(mol)
    writer.close()

    total_charge = sum(atom.GetFormalCharge() for atom in mol.GetAtoms())
    print(f"Wrote {SDF_OUT}")
    print(f"Atoms with hydrogens: {mol.GetNumAtoms()}")
    print(f"Formal charge: {total_charge}")
    print(f"Physiological SMILES: {ZWITTERION}")


if __name__ == "__main__":
    main()
