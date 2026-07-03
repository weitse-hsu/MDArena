#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import re

import numpy as np

PLUMED = Path(
    "/biggin/b227/linc5735/Documents/PepT2/Simons_umbrella_windows/"
    "execute_run_umbrella0/analysis/distance/plumed_TIP_BASE_CV.dat"
)
ROOT = Path('tmp')


def parse_centers() -> dict[str, list[str]]:
    centers: dict[str, list[str]] = {}
    pattern = re.compile(r'^(\w+):\s+CENTER\s+ATOMS=(.+)$')
    for raw in PLUMED.read_text().splitlines():
        line = raw.strip()
        match = pattern.match(line)
        if not match:
            continue
        label, atoms = match.groups()
        centers[label] = [item.strip() for item in atoms.split(',') if item.strip()]
    return centers


def flatten_atoms(centers: dict[str, list[str]]) -> list[int]:
    atoms: set[int] = set()
    for values in centers.values():
        for value in values:
            if value.isdigit():
                atoms.add(int(value))
    return sorted(atoms)


def write_selection() -> None:
    centers = parse_centers()
    atoms = flatten_atoms(centers)
    ROOT.mkdir(exist_ok=True)
    (ROOT / 'tip_base_atom_selection.dat').write_text('atomnr ' + ' '.join(str(a) for a in atoms) + '\n')
    (ROOT / 'tip_base_atom_ids.txt').write_text('\n'.join(str(a) for a in atoms) + '\n')


def numeric_rows(path: Path) -> np.ndarray:
    rows = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line[0] in '#@':
            continue
        rows.append([float(x) for x in line.split()])
    return np.asarray(rows, dtype=float)


def center(label: str, centers: dict[str, list[str]], coords: dict[int, np.ndarray]) -> np.ndarray:
    pieces = []
    for item in centers[label]:
        if item.isdigit():
            pieces.append(coords[int(item)])
        else:
            pieces.append(center(item, centers, coords))
    return np.mean(np.asarray(pieces), axis=0)


def compute_distribution() -> None:
    centers = parse_centers()
    atom_ids = [int(x) for x in (ROOT / 'tip_base_atom_ids.txt').read_text().split()]
    data = numeric_rows(ROOT / 'tip_base_atoms_coords.xvg')
    expected_cols = 1 + 3 * len(atom_ids)
    if data.shape[1] != expected_cols:
        raise ValueError(f'Expected {expected_cols} columns, found {data.shape[1]}')
    out = []
    for row in data:
        coords = {atom_id: row[1 + 3*i: 1 + 3*i + 3] for i, atom_id in enumerate(atom_ids)}
        bn = center('bn', centers, coords)
        bc = center('bc', centers, coords)
        out.append([row[0], float(np.linalg.norm(bn - bc))])
    np.savetxt(ROOT / 'tip_base_distribution.xvg', np.asarray(out), fmt='%.6f')


if __name__ == '__main__':
    write_selection()
    if (ROOT / 'tip_base_atoms_coords.xvg').exists():
        compute_distribution()
