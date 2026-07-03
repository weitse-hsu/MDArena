#!/usr/bin/env python3
from __future__ import annotations

import math
from pathlib import Path

import numpy as np


ROOT = Path("tmp")


def numeric_rows(path: Path) -> np.ndarray:
    rows: list[list[float]] = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line[0] in "#@":
            continue
        rows.append([float(x) for x in line.split()])
    return np.asarray(rows, dtype=float)


def atom_lines(path: Path) -> list[str]:
    return [line for line in path.read_text().splitlines() if line.startswith(("ATOM  ", "HETATM"))]


def replace_xyz(line: str, xyz: np.ndarray) -> str:
    return f"{line[:30]}{xyz[0]:8.5f}{xyz[1]:8.5f}{xyz[2]:8.5f}{line[54:]}"


def write_pc_reference() -> None:
    comp = numeric_rows(ROOT / "eigcomp_pc1.xvg")
    atoms = atom_lines(ROOT / "average.pdb")
    if comp.shape[1] < 2:
        raise ValueError("Expected at least two columns in eigcomp_pc1.xvg")
    values = comp[:, 1]
    if values.size == 3 * len(atoms):
        xyz = values.reshape((-1, 3))
    elif values.size == 4 * len(atoms):
        # GROMACS 2026 writes four blocks for -comp: norm, x, y, z.
        blocks = values.reshape((4, len(atoms)))
        xyz = np.column_stack([blocks[1], blocks[2], blocks[3]])
    else:
        raise ValueError(f"Component count {values.size} does not match 3x or 4x atom count {len(atoms)}")

    with (ROOT / "pc1_ca_xyz.xvg").open("w") as handle:
        handle.write("# PC1 eigenvector components from gmx anaeig -comp\n")
        handle.write("# columns: x y z, one row per C-alpha atom in tmp/average.pdb order\n")
        for row in xyz:
            handle.write(f"{row[0]: .8f} {row[1]: .8f} {row[2]: .8f}\n")

    with (ROOT / "pc1_ca_xyz_with_atoms.tsv").open("w") as handle:
        handle.write("atom_serial\tresname\tresid\tx\ty\tz\n")
        for line, row in zip(atoms, xyz):
            handle.write(
                f"{int(line[6:11])}\t{line[17:20].strip()}\t{line[22:26].strip()}"
                f"\t{row[0]:.8f}\t{row[1]:.8f}\t{row[2]:.8f}\n"
            )

    with (ROOT / "average_with_pc1_direction.pdb").open("w") as handle:
        handle.write("REMARK TYPE=OPTIMAL\n")
        for line in atoms:
            handle.write(line + "\n")
        handle.write("END\n")
        handle.write("REMARK TYPE=DIRECTION\n")
        for line, row in zip(atoms, xyz):
            handle.write(replace_xyz(line, row) + "\n")
        handle.write("END\n")

    (ROOT / "plumed_pca_pc1.dat").write_text(
        "pca: PCAVARS REFERENCE=tmp/average_with_pc1_direction.pdb TYPE=OPTIMAL NOPBC\n"
        "PRINT ARG=pca.eig-1,pca.residual STRIDE=1 FILE=tmp/COLVAR_PC1\n"
    )


def pearson(x: np.ndarray, y: np.ndarray) -> float:
    x0 = x - x.mean()
    y0 = y - y.mean()
    denom = math.sqrt(float(np.dot(x0, x0) * np.dot(y0, y0)))
    return float(np.dot(x0, y0) / denom) if denom else float("nan")


def histogram(values: np.ndarray, bins: int = 80) -> tuple[np.ndarray, np.ndarray]:
    counts, edges = np.histogram(values, bins=bins, density=True)
    centers = 0.5 * (edges[:-1] + edges[1:])
    return centers, counts


def write_svg(
    path: Path,
    title: str,
    panels: list[tuple[str, np.ndarray, np.ndarray, str, str]],
    width: int = 1100,
    panel_height: int = 300,
) -> None:
    margin_left, margin_right, margin_top, margin_bottom = 80, 30, 45, 55
    gap = 45
    height = margin_top + margin_bottom + len(panels) * panel_height + (len(panels) - 1) * gap

    def scale(vals: np.ndarray, lo: float, hi: float, out_lo: float, out_hi: float) -> np.ndarray:
        if hi == lo:
            return np.full_like(vals, (out_lo + out_hi) / 2, dtype=float)
        return out_lo + (vals - lo) * (out_hi - out_lo) / (hi - lo)

    colors = ["#1f77b4", "#d95f02", "#2ca02c", "#6a3d9a"]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{width/2:.0f}" y="24" text-anchor="middle" font-family="Arial" '
        f'font-size="18" font-weight="700">{title}</text>',
    ]
    plot_w = width - margin_left - margin_right
    for idx, (label, x, y, xlabel, ylabel) in enumerate(panels):
        y0 = margin_top + idx * (panel_height + gap)
        x_min, x_max = float(np.min(x)), float(np.max(x))
        y_min, y_max = float(np.min(y)), float(np.max(y))
        pad = (y_max - y_min) * 0.08 or 1.0
        y_min -= pad
        y_max += pad
        xs = scale(x, x_min, x_max, margin_left, margin_left + plot_w)
        ys = scale(y, y_min, y_max, y0 + panel_height, y0)
        points = " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(xs, ys))
        color = colors[idx % len(colors)]
        parts.extend(
            [
                f'<text x="{margin_left}" y="{y0 - 12}" font-family="Arial" '
                f'font-size="15" font-weight="700">{label}</text>',
                f'<line x1="{margin_left}" y1="{y0 + panel_height}" '
                f'x2="{margin_left + plot_w}" y2="{y0 + panel_height}" stroke="#222"/>',
                f'<line x1="{margin_left}" y1="{y0}" x2="{margin_left}" '
                f'y2="{y0 + panel_height}" stroke="#222"/>',
                f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="1.6"/>',
                f'<text x="{margin_left + plot_w / 2:.0f}" y="{y0 + panel_height + 38}" '
                f'text-anchor="middle" font-family="Arial" font-size="13">{xlabel}</text>',
                f'<text transform="translate(22,{y0 + panel_height / 2:.0f}) rotate(-90)" '
                f'text-anchor="middle" font-family="Arial" font-size="13">{ylabel}</text>',
                f'<text x="{margin_left}" y="{y0 + panel_height + 18}" '
                f'font-family="Arial" font-size="11">{x_min:.3g}</text>',
                f'<text x="{margin_left + plot_w}" y="{y0 + panel_height + 18}" '
                f'text-anchor="end" font-family="Arial" font-size="11">{x_max:.3g}</text>',
                f'<text x="{margin_left - 8}" y="{y0 + panel_height}" '
                f'text-anchor="end" font-family="Arial" font-size="11">{y_min:.3g}</text>',
                f'<text x="{margin_left - 8}" y="{y0 + 5}" '
                f'text-anchor="end" font-family="Arial" font-size="11">{y_max:.3g}</text>',
            ]
        )
    parts.append("</svg>\n")
    path.write_text("\n".join(parts))


def write_analysis_outputs() -> None:
    pc = numeric_rows(ROOT / "pc_projection_gmx.xvg")
    tb = numeric_rows(ROOT / "tip_base_distribution.xvg")
    common, pc_idx, tb_idx = np.intersect1d(pc[:, 0], tb[:, 0], return_indices=True)
    merged = np.column_stack([common, pc[pc_idx, 1], tb[tb_idx, 1]])
    np.savetxt(
        ROOT / "pc1_tip_base_merged.tsv",
        merged,
        fmt="%.6f",
        delimiter="\t",
        header="time_ps\tpc1_projection\ttip_base_distance",
        comments="",
    )

    corr = pearson(merged[:, 1], merged[:, 2])
    pc_hx, pc_hy = histogram(merged[:, 1])
    tb_hx, tb_hy = histogram(merged[:, 2])
    np.savetxt(
        ROOT / "pc1_distribution.tsv",
        np.column_stack([pc_hx, pc_hy]),
        fmt="%.8f",
        delimiter="\t",
        header="pc1\tdensity",
        comments="",
    )
    np.savetxt(
        ROOT / "tip_base_distribution.tsv",
        np.column_stack([tb_hx, tb_hy]),
        fmt="%.8f",
        delimiter="\t",
        header="tip_base_distance\tdensity",
        comments="",
    )
    (ROOT / "correlation_summary.txt").write_text(
        f"frames\t{merged.shape[0]}\n"
        f"pearson_pc1_tip_base\t{corr:.8f}\n"
        f"pc1_mean\t{merged[:,1].mean():.8f}\n"
        f"pc1_std\t{merged[:,1].std(ddof=1):.8f}\n"
        f"tip_base_mean\t{merged[:,2].mean():.8f}\n"
        f"tip_base_std\t{merged[:,2].std(ddof=1):.8f}\n"
    )

    write_svg(
        ROOT / "pc1_tip_base_timeseries.svg",
        "PC1 and TIP/BASE CV over trajectory",
        [
            ("PC1 projection", merged[:, 0] / 1000.0, merged[:, 1], "time (ns)", "PC1"),
            ("TIP/BASE distance", merged[:, 0] / 1000.0, merged[:, 2], "time (ns)", "distance"),
        ],
    )
    write_svg(
        ROOT / "pc1_tip_base_distributions.svg",
        "PC1 and TIP/BASE distributions",
        [
            ("PC1 distribution", pc_hx, pc_hy, "PC1", "density"),
            ("TIP/BASE distribution", tb_hx, tb_hy, "distance", "density"),
        ],
    )
    write_svg(
        ROOT / "pc1_tip_base_correlation.svg",
        f"PC1 vs TIP/BASE correlation, Pearson r = {corr:.3f}",
        [("Scatter", merged[:, 1], merged[:, 2], "PC1", "TIP/BASE distance")],
    )


def main() -> None:
    write_pc_reference()
    if (ROOT / "tip_base_distribution.xvg").exists() and (ROOT / "pc_projection_gmx.xvg").exists():
        write_analysis_outputs()


if __name__ == "__main__":
    main()
