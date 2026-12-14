#!/usr/bin/env python3
"""Plot damage on the actual quadrilateral elements in a RACCOON Exodus file.

The damage variable ``d`` is nodal in this simulation.  Each element is marked
as damaged when the maximum of its four nodal values is at least the selected
threshold.  No interpolation or resampling is performed.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PatchCollection
from matplotlib.patches import Patch, Polygon
from netCDF4 import Dataset
import numpy as np


DEFAULT_EXODUS = Path(
    "/home/bbrunsvik/projects/ai4ns/compgen/demos/fracture/ES/2d_md_test_prefracture"
    "/simulations/case_al_only/tmp/tmpt393uck7/output_0_fracture0.e"
)
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "visualizations/raw_element_damage.png"


def _decode_names(values: np.ndarray) -> list[str]:
    """Decode Exodus fixed-width character arrays."""
    return [b"".join(row).decode("utf-8", errors="ignore").strip() for row in values]


def load_damage_mesh(path: Path, time_index: int | None) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, str]:
    """Load coordinates, connectivity, nodal damage, and time from Exodus."""
    with Dataset(path, mode="r") as exodus:
        coords = np.column_stack((exodus.variables["coordx"][:], exodus.variables["coordy"][:]))
        blocks = [
            np.asarray(exodus.variables[name][:], dtype=np.int64) - 1
            for name in sorted(name for name in exodus.variables if name.startswith("connect"))
        ]
        connectivity = np.vstack(blocks)

        nodal_names = _decode_names(np.asarray(exodus.variables["name_nod_var"][:]))
        try:
            damage_variable = nodal_names.index("d") + 1
        except ValueError as error:
            raise ValueError(f"No nodal damage variable named 'd'; found {nodal_names}") from error

        times = np.asarray(exodus.variables["time_whole"][:], dtype=float)
        if time_index is None:
            time_index = len(times) - 1
        if not 0 <= time_index < len(times):
            raise IndexError(f"time index {time_index} is outside 0..{len(times) - 1}")
        damage = np.asarray(exodus.variables[f"vals_nod_var{damage_variable}"][time_index], dtype=float)

    return coords, connectivity, damage, float(times[time_index]), damage_variable.__str__()


def plot_raw_damage(
    exodus_path: Path,
    output_path: Path,
    time_index: int = 0,
    threshold: float = 0.5,
) -> None:
    coords, connectivity, nodal_damage, time, _ = load_damage_mesh(exodus_path, time_index)
    element_damage = nodal_damage[connectivity].max(axis=1)
    damaged = element_damage >= threshold

    patches = [Polygon(coords[element], closed=True) for element in connectivity]
    collection = PatchCollection(
        patches,
        facecolor=np.where(damaged, "#d73027", "#f0f0f0"),
        edgecolor="none",
        linewidth=0.0,
        rasterized=True,
    )

    figure, axis = plt.subplots(figsize=(9, 8), constrained_layout=True)
    axis.add_collection(collection)
    axis.set_xlim(coords[:, 0].min(), coords[:, 0].max())
    axis.set_ylim(coords[:, 1].min(), coords[:, 1].max())
    axis.set_aspect("equal")
    axis.set_xlabel("x")
    axis.set_ylabel("y")
    axis.set_title(
        "Raw RACCOON Exodus mesh: element damage\n"
        f"time index {time_index}, t={time:g}, threshold d ≥ {threshold:g}"
    )
    axis.legend(
        handles=[
            Patch(facecolor="#d73027", edgecolor="none", label=f"Damaged ({damaged.sum():,})"),
            Patch(facecolor="#f0f0f0", edgecolor="#888888", label=f"Not damaged ({(~damaged).sum():,})"),
        ],
        loc="upper right",
        framealpha=0.95,
    )
    axis.text(
        0.01,
        0.01,
        f"Element value = max of 4 corner-node d values\n"
        f"Mesh: {len(connectivity):,} quadrilaterals; no interpolation",
        transform=axis.transAxes,
        va="bottom",
        bbox={"facecolor": "white", "alpha": 0.85, "edgecolor": "none"},
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=250, bbox_inches="tight")
    plt.close(figure)
    print(f"Input: {exodus_path}")
    print(f"Output: {output_path}")
    print(f"Elements: {len(connectivity):,}; damaged: {damaged.sum():,}; not damaged: {(~damaged).sum():,}")
    print(f"Element damage range: {element_damage.min():.6g} .. {element_damage.max():.6g}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exodus", type=Path, default=DEFAULT_EXODUS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--time-index",
        type=int,
        default=None,
        help="Exodus time index (default: last available index).",
    )
    parser.add_argument("--threshold", type=float, default=0.5)
    args = parser.parse_args()
    plot_raw_damage(args.exodus, args.output, args.time_index, args.threshold)


if __name__ == "__main__":
    main()