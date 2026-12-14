#!/usr/bin/env python3
"""Plot raw Exodus nodal damage as colored dots.

Each Exodus node is drawn as a circular dot at its original coordinates. The
dot color is the node's damage value ``d``. No element aggregation,
interpolation, or grid resampling is performed.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from netCDF4 import Dataset

from plot_raw_nodal_damage import DEFAULT_EXODUS, load_nodal_damage


DEFAULT_OUTPUT = (
    Path(__file__).resolve().parent / "visualizations/raw_nodal_damage_dots.png"
)


def plot_nodal_damage_dots(
    exodus_path: Path,
    output_path: Path,
    time_index: int = 0,
    marker_size: float = 2.0,
) -> None:
    """Write a direct scatter plot using circular markers for every node."""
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
        marker=".",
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
        "Raw RACCOON Exodus mesh: nodal damage dots\n"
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
        default=2.0,
        help="Marker area in points squared (default: 2).",
    )
    args = parser.parse_args()
    if args.marker_size <= 0:
        parser.error("--marker-size must be positive")

    time_index = args.time_index
    if time_index is None:
        with Dataset(args.exodus, mode="r") as exodus:
            time_index = len(exodus.variables["time_whole"]) - 1
    initial_output = args.initial_output or default_initial_output(args.output)
    plot_nodal_damage_dots(args.exodus, initial_output, 0, args.marker_size)
    if time_index != 0:
        plot_nodal_damage_dots(args.exodus, args.output, time_index, args.marker_size)


if __name__ == "__main__":
    main()