import json
import shutil
from pathlib import Path

import MDAnalysis as mda
import matplotlib.pyplot as plt
import numpy as np

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests" / "correctness"))
import checks  # noqa: E402


ROOT = Path("/tmp/snugness_compare")
INPUTS = {
    "snug": ROOT / "inputs" / "snug" / "system.gro",
    "not_snug": ROOT / "inputs" / "not_snug" / "system.gro",
}
OUT = ROOT / "output"


def radial_profile(system_gro):
    u = mda.Universe(str(system_gro))
    phosphate = u.select_atoms("resname POPC POP and name P")
    protein_heavy = checks.heavy_atoms(u.select_atoms("protein"))
    popc_heavy = checks.heavy_atoms(u.select_atoms("resname POPC POP"))

    median_z = float(np.median(phosphate.positions[:, 2]))
    lower_z = phosphate.positions[phosphate.positions[:, 2] <= median_z, 2]
    upper_z = phosphate.positions[phosphate.positions[:, 2] > median_z, 2]
    lower_mean = float(lower_z.mean())
    upper_mean = float(upper_z.mean())
    if lower_mean > upper_mean:
        lower_mean, upper_mean = upper_mean, lower_mean

    core_min = lower_mean + checks.RADIAL_VOID_CORE_MARGIN_FROM_PHOSPHATE_A
    core_max = upper_mean - checks.RADIAL_VOID_CORE_MARGIN_FROM_PHOSPHATE_A
    core_protein = checks.slab_atoms(protein_heavy, core_min, core_max)
    center_xy = core_protein.positions[:, :2].mean(axis=0)
    half_slice = checks.RADIAL_VOID_SLICE_THICKNESS_A / 2.0
    z_centers = np.arange(core_min + half_slice, core_max - half_slice + 0.001, checks.RADIAL_VOID_SLICE_STEP_A)

    slice_rows = []
    max_radius = 0.0
    for z_center in z_centers:
        z_min = float(z_center - half_slice)
        z_max = float(z_center + half_slice)
        protein_slice = checks.slab_atoms(protein_heavy, z_min, z_max)
        if protein_slice.n_atoms < checks.RADIAL_VOID_MIN_PROTEIN_ATOMS_PER_SLICE:
            continue

        popc_slice = checks.slab_atoms(popc_heavy, z_min, z_max)
        all_slice = checks.heavy_atoms(checks.slab_atoms(checks.non_water_atoms(u.atoms), z_min, z_max))

        all_r = checks.xy_distances_from_axis(all_slice.positions, center_xy, u.dimensions)
        protein_r = checks.xy_distances_from_axis(protein_slice.positions, center_xy, u.dimensions)
        popc_r = checks.xy_distances_from_axis(popc_slice.positions, center_xy, u.dimensions)
        protein_edge = float(np.percentile(protein_r, 95))
        max_radius = max(max_radius, float(all_r.max()) if len(all_r) else 0.0)
        slice_rows.append(
            {
                "z_center": float(z_center),
                "protein_edge": protein_edge,
                "all_r": all_r,
                "protein_r": protein_r,
                "popc_r": popc_r,
            }
        )

    bin_edges = np.arange(0.0, max_radius + checks.RADIAL_VOID_BIN_WIDTH_A, checks.RADIAL_VOID_BIN_WIDTH_A)
    bin_centers = 0.5 * (bin_edges[:-1] + bin_edges[1:])
    annulus_area = np.pi * (bin_edges[1:] ** 2 - bin_edges[:-1] ** 2)
    slab_volume = annulus_area * checks.RADIAL_VOID_SLICE_THICKNESS_A

    matrices = {"all": [], "protein": [], "popc": []}
    counts = {"all": [], "protein": [], "popc": []}
    gap_scores = []
    for row in slice_rows:
        for key, values_key in (("all", "all_r"), ("protein", "protein_r"), ("popc", "popc_r")):
            hist, _ = np.histogram(row[values_key], bins=bin_edges)
            counts[key].append(hist)
            matrices[key].append(hist / slab_volume)

        edge_bin = int(np.searchsorted(bin_edges, row["protein_edge"], side="right") - 1)
        edge_bin = max(edge_bin, 0)
        check_bins = int(np.ceil(checks.RADIAL_VOID_CHECK_WIDTH_A / checks.RADIAL_VOID_BIN_WIDTH_A))
        window = counts["all"][-1][edge_bin : edge_bin + check_bins]
        gap_scores.append(float(np.mean(window == 0)) if len(window) else 0.0)

    density = {key: np.vstack(value) for key, value in matrices.items()}
    raw_counts = {key: np.vstack(value) for key, value in counts.items()}
    return {
        "bin_edges": bin_edges,
        "bin_centers": bin_centers,
        "z_centers": np.array([row["z_center"] for row in slice_rows]),
        "protein_edges": np.array([row["protein_edge"] for row in slice_rows]),
        "density": density,
        "counts": raw_counts,
        "gap_scores": np.array(gap_scores),
        "core_z_bounds": [core_min, core_max],
        "center_xy": [float(center_xy[0]), float(center_xy[1])],
    }


def plot_average_profiles(profiles):
    fig, axes = plt.subplots(3, 1, figsize=(9, 10), sharex=True)
    labels = [
        ("all", "All non-water heavy atoms"),
        ("protein", "Protein heavy atoms"),
        ("popc", "POPC/POP heavy atoms"),
    ]
    colors = {"snug": "#2563eb", "not_snug": "#dc2626"}
    for ax, (key, title) in zip(axes, labels):
        for name, profile in profiles.items():
            y = profile["density"][key].mean(axis=0)
            lo = np.percentile(profile["density"][key], 25, axis=0)
            hi = np.percentile(profile["density"][key], 75, axis=0)
            ax.plot(profile["bin_centers"], y, label=name, color=colors[name], linewidth=2)
            ax.fill_between(profile["bin_centers"], lo, hi, color=colors[name], alpha=0.15, linewidth=0)
        ax.set_title(title)
        ax.set_ylabel("atoms / A^3")
        ax.grid(True, alpha=0.25)
    axes[-1].set_xlabel("Radial distance from protein axis (A)")
    axes[0].legend()
    fig.tight_layout()
    fig.savefig(OUT / "average_radial_density_overlay.png", dpi=180)
    plt.close(fig)


def plot_heatmaps(profiles):
    for key, title in (("all", "All non-water heavy"), ("protein", "Protein heavy"), ("popc", "POPC/POP heavy")):
        fig, axes = plt.subplots(1, 2, figsize=(13, 5), sharex=True, sharey=False)
        vmax = max(np.percentile(profile["density"][key], 98) for profile in profiles.values())
        for ax, (name, profile) in zip(axes, profiles.items()):
            image = ax.imshow(
                profile["density"][key],
                aspect="auto",
                origin="lower",
                extent=[
                    profile["bin_edges"][0],
                    profile["bin_edges"][-1],
                    profile["z_centers"][0],
                    profile["z_centers"][-1],
                ],
                vmin=0.0,
                vmax=vmax,
                cmap="viridis",
            )
            ax.plot(
                profile["protein_edges"],
                profile["z_centers"],
                color="white",
                linewidth=1.5,
                label="95% protein radius",
            )
            ax.set_title(f"{name}: {title}")
            ax.set_xlabel("Radial distance from protein axis (A)")
            ax.set_ylabel("z center (A)")
            ax.legend(loc="upper right", fontsize=8)
        fig.colorbar(image, ax=axes.ravel().tolist(), label="atoms / A^3")
        fig.savefig(OUT / f"{key}_density_heatmap.png", dpi=180, bbox_inches="tight")
        plt.close(fig)


def write_summary(profiles):
    summary = {}
    for name, profile in profiles.items():
        edge = profile["protein_edges"]
        all_density = profile["density"]["all"]
        ring_density = []
        for i, protein_edge in enumerate(edge):
            mask = (profile["bin_centers"] >= protein_edge) & (
                profile["bin_centers"] <= protein_edge + checks.RADIAL_VOID_CHECK_WIDTH_A
            )
            ring_density.append(float(all_density[i, mask].mean()) if np.any(mask) else 0.0)
        summary[name] = {
            "scored_slices": int(len(profile["z_centers"])),
            "core_z_bounds_A": [float(v) for v in profile["core_z_bounds"]],
            "mean_protein_edge_radius_A": float(edge.mean()),
            "mean_all_density_inside_10A_outside_protein_edge_atoms_per_A3": float(np.mean(ring_density)),
            "mean_empty_bin_fraction_inside_10A_outside_protein_edge": float(profile["gap_scores"].mean()),
        }
    (OUT / "comparison_summary.json").write_text(json.dumps(summary, indent=2))


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    profiles = {name: radial_profile(path) for name, path in INPUTS.items()}
    plot_average_profiles(profiles)
    plot_heatmaps(profiles)
    write_summary(profiles)
    print(json.dumps(json.loads((OUT / "comparison_summary.json").read_text()), indent=2))


if __name__ == "__main__":
    main()
