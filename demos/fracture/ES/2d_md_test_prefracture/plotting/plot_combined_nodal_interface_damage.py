#!/usr/bin/env python3
"""Plot nodal material damage with element-centered interface damage overlaid.

The nodal material damage ``d`` is shown as the base scatter plot, matching the
raw nodal damage diagnostics. The element-centered ``d_interface`` field is
overlaid using a separate red colormap; elements with zero interface damage are
transparent. Neither field is interpolated or resampled.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from collections.abc import Sequence

import hdf5plugin  # noqa: F401  # Register HDF5 compression filters.
import h5py
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import cm, colors
from matplotlib.collections import PatchCollection
from matplotlib.patches import Polygon
import numpy as np


DEFAULT_OUTPUT = Path(__file__).resolve().parent / "visualizations/combined_nodal_interface_damage.png"


def load_damage_fields(
    path: Path, time_index: int | None
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Load mesh coordinates, connectivity, both damage fields, and timestep."""
    with h5py.File(path, mode="r") as h5:
        coords = np.asarray(h5["unstructured_mesh/coords"][:], dtype=float)[:, :2]
        connectivity = np.asarray(
            h5["unstructured_mesh/connectivity"][:], dtype=np.int64
        )
        nodal_data = h5["unstructured_mesh/node_fields/stimuli/d/data"]
        interface_data = h5["unstructured_mesh/element_fields/stimuli/d_interface/data"]

        if nodal_data.shape[0] != interface_data.shape[0]:
            raise ValueError("Nodal and interface damage have different timestep counts")
        if time_index is None:
            time_index = nodal_data.shape[0] - 1
        if not 0 <= time_index < nodal_data.shape[0]:
            raise IndexError(
                f"time index {time_index} is outside 0..{nodal_data.shape[0] - 1}"
            )
        nodal_damage = np.asarray(nodal_data[time_index], dtype=float)
        interface_damage = np.asarray(interface_data[time_index], dtype=float)

    if connectivity.size and connectivity.min() == 1:
        connectivity -= 1
    if connectivity.ndim != 2 or connectivity.shape[1] not in (3, 4):
        raise ValueError(
            "This plotter supports triangular or quadrilateral elements; "
            f"found connectivity shape {connectivity.shape}"
        )
    if len(coords) != len(nodal_damage):
        raise ValueError("Node coordinates and nodal damage sizes differ")
    if len(connectivity) != len(interface_damage):
        raise ValueError("Connectivity and interface damage sizes differ")

    return coords, connectivity, nodal_damage, interface_damage, time_index


def plot_combined_damage(
    h5_path: Path,
    output_paths: Sequence[Path],
    time_index: int | None = None,
    marker_size: float = 4.0,
) -> None:
    """Write the combined direct nodal/interface damage figure."""
    coords, connectivity, nodal_damage, interface_damage, time_index = load_damage_fields(
        h5_path, time_index
    )

    figure, axis = plt.subplots(figsize=(10, 8), constrained_layout=True)

    nodal_cmap = plt.get_cmap("Blues")
    nodal_image = axis.scatter(
        coords[:, 0],
        coords[:, 1],
        c=nodal_damage,
        cmap=nodal_cmap,
        vmin=0.0,
        vmax=1.0,
        s=marker_size,
        marker="s",
        linewidths=0.0,
        rasterized=True,
    )

    patches = [Polygon(coords[element], closed=True) for element in connectivity]
    interface_norm = colors.Normalize(vmin=0.0, vmax=1.0)
    interface_cmap = plt.get_cmap("Reds")
    interface_colors = interface_cmap(interface_norm(interface_damage))
    interface_colors[:, 3] = np.where(interface_damage > 0.0, 0.78, 0.0)
    interface_collection = PatchCollection(
        patches,
        facecolor=interface_colors,
        edgecolor="none",
        linewidth=0.0,
        rasterized=True,
    )
    axis.add_collection(interface_collection)

    nodal_bar = figure.colorbar(nodal_image, ax=axis, fraction=0.046, pad=0.04)
    nodal_bar.set_label("nodal material damage d")
    interface_bar = figure.colorbar(
        cm.ScalarMappable(norm=interface_norm, cmap=interface_cmap),
        ax=axis,
        fraction=0.046,
        pad=0.10,
    )
    interface_bar.set_label("interface damage $d_{interface}$")

    axis.set_xlim(coords[:, 0].min(), coords[:, 0].max())
    axis.set_ylim(coords[:, 1].min(), coords[:, 1].max())
    axis.set_aspect("equal")
    axis.set_xlabel("x")
    axis.set_ylabel("y")
    axis.set_title(
        "Raw RACCOON mesh: material and interface damage\n"
        f"time index {time_index}; nodal d base, element d_interface overlay"
    )
    axis.text(
        0.01,
        0.01,
        f"{len(coords):,} nodes; {len(connectivity):,} elements; no interpolation\n"
        f"nodal range: {nodal_damage.min():.6g} .. {nodal_damage.max():.6g}; "
        f"interface range: {interface_damage.min():.6g} .. {interface_damage.max():.6g}",
        transform=axis.transAxes,
        va="bottom",
        bbox={"facecolor": "white", "alpha": 0.85, "edgecolor": "none"},
    )

    for output_path in output_paths:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(output_path, dpi=250, bbox_inches="tight")
    plt.close(figure)
    print(f"Input: {h5_path}")
    for output_path in output_paths:
        print(f"Output: {output_path}")
    print(f"Time index: {time_index}")
    print(f"Nodes: {len(coords):,}; elements: {len(connectivity):,}")
    print(f"Nodal damage range: {nodal_damage.min():.6g} .. {nodal_damage.max():.6g}")
    print(
        "Interface damage range: "
        f"{interface_damage.min():.6g} .. {interface_damage.max():.6g}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--h5", type=Path, required=True, help="RACCOON HDF5 output containing both fields."
    )
    parser.add_argument(
        "--output",
        type=Path,
        nargs="+",
        default=[DEFAULT_OUTPUT],
        help="One or more output PNG paths; all receive the same combined figure.",
    )
    parser.add_argument(
        "--time-index",
        type=int,
        default=None,
        help="HDF5 timestep (default: last available timestep).",
    )
    parser.add_argument(
        "--marker-size",
        type=float,
        default=4.0,
        help="Nodal marker area in points squared (default: 4).",
    )
    args = parser.parse_args()
    if args.marker_size <= 0:
        parser.error("--marker-size must be positive")
    plot_combined_damage(args.h5, args.output, args.time_index, args.marker_size)


if __name__ == "__main__":
    main()