from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
import subprocess
import tempfile
from pathlib import Path


MINIM_MDP = """integrator = steep
emtol = 1000.0
emstep = 0.01
nsteps = 10
cutoff-scheme = Verlet
coulombtype = PME
rcoulomb = 1.0
rvdw = 1.0
pbc = xyz
"""


@dataclass(frozen=True)
class GroAtom:
    resid: int
    resname: str
    atomname: str


@dataclass(frozen=True)
class ProteinResidue:
    resid: int
    resname: str
    block_index: int


PROTEIN_RESNAMES = {
    "ALA",
    "ARG",
    "ASN",
    "ASP",
    "CYS",
    "CYM",
    "CYX",
    "GLN",
    "GLU",
    "GLY",
    "HIS",
    "HID",
    "HIE",
    "HIP",
    "HSD",
    "HSE",
    "HSP",
    "ILE",
    "LEU",
    "LYS",
    "LYN",
    "MET",
    "MSE",
    "PHE",
    "PRO",
    "PTR",
    "SER",
    "SEP",
    "THR",
    "TPO",
    "TRP",
    "TYR",
    "VAL",
    "ASH",
    "GLH",
}
PROTEIN_SEQUENCE_ALIASES = {
    "ASH": "ASP",
    "CYM": "CYS",
    "CYX": "CYS",
    "GLH": "GLU",
    "HID": "HIS",
    "HIE": "HIS",
    "HIP": "HIS",
    "HSD": "HIS",
    "HSE": "HIS",
    "HSP": "HIS",
    "LYN": "LYS",
    "MSE": "MET",
    "PTR": "TYR",
    "SEP": "SER",
    "TPO": "THR",
}
LIPID_RESNAMES = {
    "POPE",
    "POPG",
    "POPC",
    "POPS",
    "CHOL",
    "DPPC",
    "DOPC",
    "DMPC",
    "DLPC",
    "DSPC",
    "POPI",
    "POPA",
    "CER",
    "PA",
    "PC",
    "OL",
}
ION_RESNAMES = {"NA", "CL", "K", "MG", "CA", "ZN", "MN", "FE", "CU"}


def _parse_gro_atom_line(line: str) -> GroAtom | None:
    if len(line) >= 20:
        resid_text = line[:5].strip()
        resname = line[5:10].strip()
        atomname = line[10:15].strip()
        if resid_text.isdigit() and resname and atomname:
            return GroAtom(int(resid_text), resname, atomname)

    fields = line.split()
    if len(fields) >= 3:
        match = re.match(r"^(?P<resid>\d+)(?P<resname>[A-Za-z0-9_+\-]+)$", fields[0])
        if match:
            return GroAtom(int(match.group("resid")), match.group("resname"), fields[1])
    return None


def gro_atoms(path: Path) -> list[GroAtom]:
    assert path.is_file(), f"Missing structure file {path}"
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    atoms = []
    for line in lines[2:-1]:
        atom = _parse_gro_atom_line(line)
        if atom is not None:
            atoms.append(atom)
    return atoms


def gro_resnames(path: Path) -> set[str]:
    return {atom.resname for atom in gro_atoms(path) if atom.resname}


def assert_gro_contains_solvent(
    structure: Path,
    solvent_resnames: set[str] | None = None,
) -> None:
    expected = {name.upper() for name in (solvent_resnames or {"SOL", "HOH", "WAT"})}
    found = gro_resnames(structure)
    present = sorted(name for name in found if name.upper() in expected)
    assert present, (
        f"No solvent residue names found in {structure}; expected one of {sorted(expected)}"
    )


def assert_gro_contains_protein(structure: Path) -> None:
    found = gro_resnames(structure)
    present = sorted(name for name in found if name.upper() in PROTEIN_RESNAMES)
    assert present, f"No protein residue names found in {structure}"


def assert_gro_does_not_contain_ligand(structure: Path) -> None:
    found = gro_resnames(structure)
    allowed = PROTEIN_RESNAMES | LIPID_RESNAMES | ION_RESNAMES | {"SOL", "HOH", "WAT"}
    ligands = sorted(name for name in found if name.upper() not in allowed)
    assert not ligands, f"Unexpected ligand residue name(s): {ligands}"


def _protein_residues(structure: Path) -> list[ProteinResidue]:
    residues = []
    current_key = None
    block_index = -1
    in_protein_block = False
    for atom in gro_atoms(structure):
        resname = atom.resname.upper()
        if resname not in PROTEIN_RESNAMES:
            in_protein_block = False
            current_key = None
            continue
        if not in_protein_block:
            block_index += 1
            in_protein_block = True
            current_key = None
        key = (atom.resid, resname)
        if key != current_key:
            residues.append(ProteinResidue(atom.resid, resname, block_index))
            current_key = key
    return residues


def _segments(residues: list[ProteinResidue]) -> list[list[ProteinResidue]]:
    if not residues:
        return []
    segments = [[residues[0]]]
    for previous, residue in zip(residues, residues[1:]):
        if (
            residue.block_index != previous.block_index
            or residue.resid < previous.resid
        ):
            segments.append([residue])
        else:
            segments[-1].append(residue)
    return segments


def _sequence(segment: list[ProteinResidue]) -> tuple[str, ...]:
    return tuple(
        PROTEIN_SEQUENCE_ALIASES.get(res.resname, res.resname) for res in segment
    )


def assert_has_only_monomer(
    structure: Path, min_residues_per_sequence: int = 1
) -> None:
    residues = _protein_residues(structure)
    assert residues, "No protein residues found; cannot identify a monomer"
    by_sequence: dict[tuple[str, ...], list[int]] = {}
    for index, segment in enumerate(_segments(residues), 1):
        sequence = _sequence(segment)
        if len(sequence) >= min_residues_per_sequence:
            by_sequence.setdefault(sequence, []).append(index)
    duplicates = {seq: ids for seq, ids in by_sequence.items() if len(ids) > 1}
    assert not duplicates, f"Duplicated protein sequence candidates found: {duplicates}"


def assert_grompp_compatible(
    *,
    structure: Path,
    topology: Path,
    timeout_seconds: int = 120,
) -> None:
    assert structure.is_file(), f"Missing structure file {structure}"
    assert topology.is_file(), f"Missing topology file {topology}"
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        mdp = tmpdir / "minim.mdp"
        output_tpr = tmpdir / "topol.tpr"
        mdp.write_text(MINIM_MDP, encoding="utf-8")
        result = subprocess.run(
            [
                "gmx",
                "grompp",
                "-f",
                str(mdp),
                "-c",
                str(structure),
                "-p",
                str(topology),
                "-o",
                str(output_tpr),
                "-maxwarn",
                "1",
            ],
            cwd=topology.parent,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    output = (result.stdout + "\n" + result.stderr).strip()
    assert result.returncode == 0, (
        f"grompp failed with {result.returncode}: {output[-4000:]}"
    )
