#!/usr/bin/env python3
"""Create a simple labeled comparison figure for the Al-only psic sweep."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.image as mpimg


PSIC_VALUES = (90, 120, 150, 200)


def make_comparison(base_dir: Path, output_path: Path) -> None:
    figure, axes = plt.subplots(2, 2, figsize=(16, 14), constrained_layout=True)
    for axis, psic in zip(axes.flat, PSIC_VALUES):
        image_path = (
            base_dir
            / f"case_al_only_psic_{psic}"
            / "output"
            / "diagnostic_damage"
            / "final_nodal_damage.png"
        )
        if not image_path.is_file():
            raise FileNotFoundError(image_path)
        axis.imshow(mpimg.imread(image_path))
        axis.set_title(f"psic = {psic}", fontsize=18, fontweight="bold", pad=8)
        axis.axis("off")

    figure.suptitle("Al-only prefracture sweep: final nodal damage", fontsize=22)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=200, bbox_inches="tight")
    plt.close(figure)
    print(f"Saved comparison figure to {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    make_comparison(args.base_dir, args.output)


if __name__ == "__main__":
    main()