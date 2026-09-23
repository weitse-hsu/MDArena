"""Regression tests for task 38's ORCA and cap parsers."""

from __future__ import annotations

import sys
import types
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TASK = ROOT / "tasks" / "38_pept2_qm_cluster_orca"
CHECKS = TASK / "tests" / "correctness" / "checks.py"

BOUNDARIES = (
    ("TYR", 188, "PHE", 187, "LEU", 189),
    ("ASN", 192, "ILE", 191, "ALA", 193),
    ("ASN", 348, "LEU", 347, "PRO", 349),
    ("GLU", 412, "ALA", 411, "VAL", 413),
)
TARGETS = {("TYR", 188), ("ASN", 192), ("ASN", 348), ("GLU", 412), ("unk", 915)}


def _load_checks() -> dict:
    stub = types.ModuleType("rewardkit")
    for name in ("file_exists", "file_contains_regex"):
        setattr(stub, name, lambda *args, **kwargs: None)
    stub.criterion = lambda function: function

    saved = sys.modules.get("rewardkit")
    sys.modules["rewardkit"] = stub
    try:
        namespace = {"__file__": str(CHECKS), "__name__": "task38_checks"}
        exec(compile(CHECKS.read_text(), str(CHECKS), "exec"), namespace)
        return namespace
    finally:
        if saved is None:
            sys.modules.pop("rewardkit", None)
        else:
            sys.modules["rewardkit"] = saved


def _pdb_line(
    serial: int,
    name: str,
    resname: str,
    resid: int,
    coords: tuple[float, float, float],
    record: str = "ATOM",
) -> str:
    x, y, z = coords
    return (
        f"{record:<6}{serial:5d} {name:>4s} {resname:>3s} X{resid:4d}    "
        f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00"
    )


def _synthetic_pdb() -> tuple[str, list[tuple[str, str, int, tuple[float, float, float]]]]:
    records: list[tuple[str, str, int, tuple[float, float, float]]] = []
    for position, (target, resid, prev, prev_resid, following, following_resid) in enumerate(
        BOUNDARIES
    ):
        base = float(position * 20)
        records.extend(
            [
                ("CA", prev, prev_resid, (base - 2.85, 0.0, 0.0)),
                ("C", prev, prev_resid, (base - 1.33, 0.0, 0.0)),
                ("O", prev, prev_resid, (base - 1.33, 1.23, 0.0)),
                ("N", target, resid, (base, 0.0, 0.0)),
                ("CA", target, resid, (base + 1.45, 0.0, 0.0)),
                ("C", target, resid, (base + 2.90, 0.0, 0.0)),
                ("O", target, resid, (base + 2.90, -1.23, 0.0)),
                ("N", following, following_resid, (base + 4.23, 0.0, 0.0)),
                ("H", following, following_resid, (base + 4.23, 1.00, 0.0)),
                ("CA", following, following_resid, (base + 5.68, 0.0, 0.0)),
            ]
        )
    records.extend(
        [
            ("C1x", "unk", 915, (100.0, 0.0, 0.0)),
            ("OW", "SOL", 800, (120.0, 0.0, 0.0)),
        ]
    )

    lines = []
    for serial, (name, resname, resid, coords) in enumerate(records, start=1):
        record = "HETATM" if resname in {"unk", "SOL"} else "ATOM"
        lines.append(_pdb_line(serial, name, resname, resid, coords, record))
    return "\n".join(lines) + "\n", records


def _target_atoms(
    records: list[tuple[str, str, int, tuple[float, float, float]]],
) -> list[tuple[str, tuple[float, float, float]]]:
    atoms = []
    for name, resname, resid, coords in records:
        if (resname, resid) in TARGETS:
            atoms.append((name[0].upper(), coords))
    return atoms


def _methyl_hydrogens(
    carbon: tuple[float, float, float], direction: float
) -> list[tuple[str, tuple[float, float, float]]]:
    x, y, z = carbon
    return [
        ("H", (x + direction * 1.09, y, z)),
        ("H", (x, y + 1.09, z)),
        ("H", (x, y, z + 1.09)),
    ]


def _direct_methyl_atoms(
    records: list[tuple[str, str, int, tuple[float, float, float]]],
    *,
    reverse_first: bool = False,
) -> list[tuple[str, tuple[float, float, float]]]:
    atoms = _target_atoms(records)
    for position, _boundary in enumerate(BOUNDARIES):
        base = float(position * 20)
        n_direction = 1.0 if reverse_first and position == 0 else -1.0
        n_cap = (base + n_direction * 1.47, 0.0, 0.0)
        c_cap = (base + 2.90 + 1.53, 0.0, 0.0)
        atoms.append(("C", n_cap))
        atoms.extend(_methyl_hydrogens(n_cap, n_direction))
        atoms.append(("C", c_cap))
        atoms.extend(_methyl_hydrogens(c_cap, 1.0))
    return atoms


def _ace_nme_atoms(
    records: list[tuple[str, str, int, tuple[float, float, float]]],
) -> list[tuple[str, tuple[float, float, float]]]:
    atoms = _target_atoms(records)
    for position, _boundary in enumerate(BOUNDARIES):
        base = float(position * 20)

        ace_methyl = (base - 2.85, 0.0, 0.0)
        ace_carbonyl = (base - 1.33, 0.0, 0.0)
        ace_oxygen = (base - 1.33, 1.23, 0.0)
        atoms.extend([("C", ace_methyl), *_methyl_hydrogens(ace_methyl, -1.0)])
        atoms.extend([("C", ace_carbonyl), ("O", ace_oxygen)])

        nme_nitrogen = (base + 4.23, 0.0, 0.0)
        nme_methyl = (base + 5.68, 0.0, 0.0)
        atoms.extend([("N", nme_nitrogen), ("H", (base + 4.23, 1.0, 0.0))])
        atoms.extend([("C", nme_methyl), *_methyl_hydrogens(nme_methyl, 1.0)])
    return atoms


def _orca_text(atoms: list[tuple[str, tuple[float, float, float]]], header: str) -> str:
    coordinates = "\n".join(
        f"{element} {coords[0]:.6f} {coords[1]:.6f} {coords[2]:.6f}"
        for element, coords in atoms
    )
    return f"{header}\n{coordinates}\n*\n"


def _workspace(
    tmp_path: Path,
    atoms: list[tuple[str, tuple[float, float, float]]],
    pdb_text: str,
    *,
    header: str = "* xyz 0 2",
) -> Path:
    (tmp_path / "inputs").mkdir()
    (tmp_path / "outputs").mkdir()
    (tmp_path / "inputs" / "structure.pdb").write_text(pdb_text)
    (tmp_path / "outputs" / "orca.inp").write_text(_orca_text(atoms, header))
    return tmp_path


def test_inline_xyz_parser_accepts_compact_and_spaced_headers() -> None:
    checks = _load_checks()
    for header in ("*xyz 0 2", "* xyz 0 2", "*   XyZ 0 2"):
        lines = [header, "H 0.0 0.0 0.0", "*"]
        assert checks["_find_orca_xyz_header"](lines) == (0, 0, 2)
        assert checks["_orca_atoms"](lines) == [("H", (0.0, 0.0, 0.0))]


def test_structural_check_accepts_compact_header_without_grading_scan_syntax(
    tmp_path: Path,
) -> None:
    checks = _load_checks()
    (tmp_path / "outputs").mkdir()
    (tmp_path / "outputs" / "orca.inp").write_text(
        "! BP86 def2-TZVPP def2/J Opt TightSCF SlowConv\n"
        "%geom\nConstraints\nend\nScan\nB 0 1 = 1.6 1.0 10\nend\nend\n"
        "*xyz 0 2\nH 0 0 0\nO 1.6 0 0\n*\n"
    )
    lines = (tmp_path / "outputs" / "orca.inp").read_text().splitlines()

    assert checks["orca_input_is_structurally_valid"](tmp_path)
    assert checks["_scan_bond"](lines) is None


def test_scan_parser_requires_orca_comma_separated_range() -> None:
    checks = _load_checks()
    valid = ["%geom", "Scan", "B 9 4 = 1.6604, 1.0, 10", "end", "end"]
    invalid = ["%geom", "Scan", "B 9 4 = 1.6604 1.0 10", "end", "end"]

    assert checks["_scan_bond"](valid) == (9, 4, 1.6604, 1.0, 10)
    assert checks["_scan_bond"](invalid) is None


def test_direct_methyl_caps_pass_component_validation(tmp_path: Path) -> None:
    checks = _load_checks()
    pdb_text, records = _synthetic_pdb()
    workspace = _workspace(tmp_path, _direct_methyl_atoms(records), pdb_text)

    assert checks["orca_coordinates_contain_only_requested_residues"](workspace)


def test_neighbor_coordinate_ace_nme_caps_pass_component_validation(tmp_path: Path) -> None:
    checks = _load_checks()
    pdb_text, records = _synthetic_pdb()
    workspace = _workspace(tmp_path, _ace_nme_atoms(records), pdb_text)

    assert checks["orca_coordinates_contain_only_requested_residues"](workspace)


def test_unrelated_component_fails_component_validation(tmp_path: Path) -> None:
    checks = _load_checks()
    pdb_text, records = _synthetic_pdb()
    atoms = _direct_methyl_atoms(records)
    atoms.append(("O", (120.0, 0.0, 0.0)))
    workspace = _workspace(tmp_path, atoms, pdb_text)

    assert not checks["orca_coordinates_contain_only_requested_residues"](workspace)


def test_reversed_clashing_cap_fails_component_validation(tmp_path: Path) -> None:
    checks = _load_checks()
    pdb_text, records = _synthetic_pdb()
    workspace = _workspace(
        tmp_path,
        _direct_methyl_atoms(records, reverse_first=True),
        pdb_text,
    )

    assert not checks["orca_coordinates_contain_only_requested_residues"](workspace)
