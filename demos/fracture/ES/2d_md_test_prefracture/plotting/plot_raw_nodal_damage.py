#!/usr/bin/env python3
"""Plot the nodal damage field directly from a RACCOON Exodus file.

The damage variable ``d`` is read at each Exodus node and plotted at that
node's original coordinates. No element aggregation, interpolation, or grid
resampling is performed.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from netCDF4 import Dataset
import numpy as np


DEFAULT_EXODUS = Path(
    "/home/bbrunsvik/projects/ai4ns/compgen/demos/fracture/ES/2d_md_test_prefracture"
    "/simulations/case1_sic_only/tmp/tmpt89scg9w/output_0_fracture0.e"
)
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "visualizations/raw_nodal_damage.png"


def _decode_names(values: np.ndarray) -> list[str]:
    """Decode Exodus fixed-width character arrays."""
    return [b"".join(row).decode("utf-8", errors="ignore").strip() for row in values]


def load_nodal_damage(path: Path, time_index: int | None) -> tuple[np.ndarray, np.ndarray, float]:
    """Load node coordinates, nodal ``d`` values, and physical time from Exodus."""
    with Dataset(path, mode="r") as exodus:
        coords = np.column_stack(
            (exodus.variables["coordx"][:], exodus.variables["coordy"][:])
        )
        times = np.asarray(exodus.variables["time_whole"][:], dtype=float)
        if time_index is None:
            time_index = len(times) - 1
        if not 0 <= time_index < len(times):
            raise IndexError(f"time index {time_index} is outside 0..{len(times) - 1}")

        nodal_names = _decode_names(np.asarray(exodus.variables["name_nod_var"][:]))
        try:
            damage_variable = nodal_names.index("d") + 1
        except ValueError as error:
            raise ValueError(
                f"No nodal damage variable named 'd'; found {nodal_names}"
            ) from error

        damage = np.asarray(
            exodus.variables[f"vals_nod_var{damage_variable}"][time_index],
            dtype=float,
        )

    if len(coords) != len(damage):
        raise ValueError(
            f"Node coordinates ({len(coords)}) and damage values ({len(damage)}) differ"
        )
    return coords, damage, float(times[time_index])


def plot_raw_nodal_damage(
    exodus_path: Path,
    output_path: Path,
    time_index: int = 0,
    marker_size: float = 4.0,
) -> None:
    """Write a direct, no-interpolation scatter plot of nodal damage."""
    coords, nodal_damage, time = load_nodal_damage(exodus_path, time_index)

    figure, axis = plt.subplots(figsize=(9, 8), constrained_layout=True)
    image = axis.scatter(
        coords[:, 0],
        coords[:, 1],
        c=nodal_damage,
        cmap="viridis",
        vmin=0.0,
        vmax=1.0,
        s=marker_size,
        marker="s",
        linewidths=0.0,
        rasterized=True,
    )
    figure.colorbar(image, ax=axis, label="nodal damage d")
    axis.set_xlim(coords[:, 0].min(), coords[:, 0].max())
    axis.set_ylim(coords[:, 1].min(), coords[:, 1].max())
    axis.set_aspect("equal")
    axis.set_xlabel("x")
    axis.set_ylabel("y")
    axis.set_title(
        "Raw RACCOON Exodus mesh: nodal damage\n"
        f"time index {time_index}, t={time:g}"
    )
    axis.text(
        0.01,
        0.01,
        f"{len(coords):,} nodes; direct nodal values; no interpolation",
        transform=axis.transAxes,
        va="bottom",
        bbox={"facecolor": "white", "alpha": 0.85, "edgecolor": "none"},
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=250, bbox_inches="tight")
    plt.close(figure)
    print(f"Input: {exodus_path}")
    print(f"Output: {output_path}")
    print(f"Nodes: {len(coords):,}")
    print(f"Nodal damage range: {nodal_damage.min():.6g} .. {nodal_damage.max():.6g}")


def default_initial_output(output_path: Path) -> Path:
    """Return the default sibling filename for the initial-state plot."""
    name = re.sub(r"^final_(?:t\d+|last)", "initial_t0", output_path.name)
    if name == output_path.name:
        name = f"initial_t0_{output_path.name}"
    return output_path.with_name(name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exodus", type=Path, default=DEFAULT_EXODUS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--initial-output",
        type=Path,
        help="Output path for the time-index-0 plot (default: next to --output).",
    )
    parser.add_argument(
        "--time-index",
        type=int,
        default=None,
        help="Exodus time index (default: last available index).",
    )
    parser.add_argument(
        "--marker-size",
        type=float,
        default=4.0,
        help="Marker area in points squared (default: 4).",
    )
    args = parser.parse_args()
    if args.marker_size <= 0:
        parser.error("--marker-size must be positive")

    time_index = args.time_index
    if time_index is None:
        with Dataset(args.exodus, mode="r") as exodus:
            time_index = len(exodus.variables["time_whole"]) - 1
    initial_output = args.initial_output or default_initial_output(args.output)
    plot_raw_nodal_damage(args.exodus, initial_output, 0, args.marker_size)
    if time_index != 0:
        plot_raw_nodal_damage(args.exodus, args.output, time_index, args.marker_size)


if __name__ == "__main__":
    main()