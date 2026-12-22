#!/usr/bin/env python3
"""Plot combined material/interface damage at nine approximately linear times.

Each panel shows nodal material damage ``d`` in blue with element-centered
interface damage ``d_interface`` overlaid in red. The first available timestep
is excluded. Nine targets are spaced with ``linspace`` from the second
available physical time through the final time, then mapped to the nearest
available simulation timesteps.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import hdf5plugin  # noqa: F401  # Register HDF5 compression filters.
import h5py
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import cm, colors
from matplotlib.collections import PatchCollection
from matplotlib.patches import Polygon
import numpy as np


DEFAULT_OUTPUT = Path(__file__).resolve().parent / "visualizations/damage_time_grid.png"
PANEL_COUNT = 9


def select_time_indices(times: np.ndarray, panel_count: int = PANEL_COUNT) -> np.ndarray:
    """Select nearest unique frames to linear targets, excluding frame zero."""
    if times.ndim != 1 or len(times) < panel_count + 1:
        raise ValueError(
            f"Need at least {panel_count + 1} available times; found {len(times)}"
        )
    targets = np.linspace(times[1], times[-1], panel_count)
    selected: list[int] = []
    for target in targets:
        distances = np.abs(times - target)
        for index in np.argsort(distances):
            index = int(index)
            if index != 0 and index not in selected:
                selected.append(index)
                break
    if len(selected) != panel_count:
        raise ValueError(f"Could not select {panel_count} unique noninitial timesteps")
    return np.asarray(selected, dtype=int)


def estimate_time_steps(times: np.ndarray, indices: np.ndarray) -> np.ndarray:
    """Estimate the timestep represented by each selected frame."""
    if len(times) < 2:
        raise ValueError("Need at least two available times to estimate dt")
    estimates = np.empty(len(indices), dtype=float)
    for position, index in enumerate(indices):
        if index == 0:
            raise ValueError("The first available timestep is not supported")
        if index == len(times) - 1:
            estimates[position] = times[index] - times[index - 1]
        else:
            estimates[position] = 0.5 * (times[index + 1] - times[index - 1])
    return estimates


def load_damage_grid(
    path: Path, panel_count: int = PANEL_COUNT
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Load mesh, selected damage fields, physical times, and frame indices."""
    with h5py.File(path, mode="r") as h5:
        coords = np.asarray(h5["unstructured_mesh/coords"][:], dtype=float)[:, :2]
        connectivity = np.asarray(
            h5["unstructured_mesh/connectivity"][:], dtype=np.int64
        )
        times = np.asarray(h5["time"][:], dtype=float)
        indices = select_time_indices(times, panel_count)
        nodal_damage = np.asarray(
            h5["unstructured_mesh/node_fields/stimuli/d/data"][indices], dtype=float
        )
        interface_damage = np.asarray(
            h5["unstructured_mesh/element_fields/stimuli/d_interface/data"][indices],
            dtype=float,
        )

    if connectivity.size and connectivity.min() == 1:
        connectivity -= 1
    if connectivity.ndim != 2 or connectivity.shape[1] not in (3, 4):
        raise ValueError(
            "This plotter supports triangular or quadrilateral elements; "
            f"found connectivity shape {connectivity.shape}"
        )
    if nodal_damage.shape[1] != len(coords):
        raise ValueError("Node coordinates and nodal damage sizes differ")
    if interface_damage.shape[1] != len(connectivity):
        raise ValueError("Connectivity and interface damage sizes differ")

    return coords, connectivity, nodal_damage, interface_damage, indices


def plot_damage_grid(
    h5_path: Path,
    output_path: Path,
    marker_size: float = 1.5,
) -> None:
    """Write the 3x3 combined damage time grid."""
    coords, connectivity, nodal_damage, interface_damage, indices = load_damage_grid(
        h5_path
    )

    with h5py.File(h5_path, mode="r") as h5:
        times = np.asarray(h5["time"][:], dtype=float)
    selected_times = times[indices]
    selected_time_steps = estimate_time_steps(times, indices)

    figure, axes = plt.subplots(
        3,
        3,
        figsize=(16, 15),
        sharex=True,
        sharey=True,
        constrained_layout=True,
    )
    axes = np.asarray(axes).ravel()
    nodal_cmap = plt.get_cmap("Blues")
    interface_cmap = plt.get_cmap("Reds")
    interface_norm = colors.Normalize(vmin=0.0, vmax=1.0)
    patches = [Polygon(coords[element], closed=True) for element in connectivity]

    for panel, axis in enumerate(axes):
        nodal_image = axis.scatter(
            coords[:, 0],
            coords[:, 1],
            c=nodal_damage[panel],
            cmap=nodal_cmap,
            vmin=0.0,
            vmax=1.0,
            s=marker_size,
            marker="s",
            linewidths=0.0,
            rasterized=True,
        )

        interface_colors = interface_cmap(
            interface_norm(interface_damage[panel])
        )
        interface_colors[:, 3] = np.where(interface_damage[panel] > 0.0, 0.78, 0.0)
        axis.add_collection(
            PatchCollection(
                patches,
                facecolor=interface_colors,
                edgecolor="none",
                linewidth=0.0,
                rasterized=True,
            )
        )
        axis.set_aspect("equal")
        axis.set_title(
            f"t = {selected_times[panel]:.6g}\n"
            f"dt = {selected_time_steps[panel]:.3e} (index {indices[panel]})"
        )
        axis.set_xlim(coords[:, 0].min(), coords[:, 0].max())
        axis.set_ylim(coords[:, 1].min(), coords[:, 1].max())

    axes[0].text(
        0.01,
        0.01,
        "blue: nodal d; red: d_interface",
        transform=axes[0].transAxes,
        va="bottom",
        bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "none"},
    )
    for axis in axes[6:]:
        axis.set_xlabel("x")
    for axis in axes[::3]:
        axis.set_ylabel("y")

    nodal_bar = figure.colorbar(
        cm.ScalarMappable(norm=colors.Normalize(0.0, 1.0), cmap=nodal_cmap),
        ax=axes,
        location="right",
        fraction=0.025,
        pad=0.02,
    )
    nodal_bar.set_label("nodal material damage d")
    interface_bar = figure.colorbar(
        cm.ScalarMappable(norm=interface_norm, cmap=interface_cmap),
        ax=axes,
        location="right",
        fraction=0.025,
        pad=0.08,
    )
    interface_bar.set_label("interface damage $d_{interface}$")
    figure.suptitle(
        "Material and interface damage over time\n"
        f"{len(coords):,} nodes; {len(connectivity):,} elements; no interpolation",
        fontsize=16,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=250, bbox_inches="tight")
    plt.close(figure)
    print(f"Input: {h5_path}")
    print(f"Output: {output_path}")
    print("Selected indices: " + ", ".join(map(str, indices)))
    print("Selected times: " + ", ".join(f"{time:.9g}" for time in selected_times))
    print(
        "Estimated dt: "
        + ", ".join(f"{time_step:.9g}" for time_step in selected_time_steps)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--h5", type=Path, required=True, help="RACCOON HDF5 output containing both fields."
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--marker-size",
        type=float,
        default=1.5,
        help="Nodal marker area in points squared (default: 1.5).",
    )
    args = parser.parse_args()
    if args.marker_size <= 0:
        parser.error("--marker-size must be positive")
    plot_damage_grid(args.h5, args.output, args.marker_size)


if __name__ == "__main__":
    main()