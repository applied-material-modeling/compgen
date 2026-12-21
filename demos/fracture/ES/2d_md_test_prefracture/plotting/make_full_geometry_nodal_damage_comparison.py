#!/usr/bin/env python3
"""Combine the four full-geometry Al+SiC final nodal-damage plots."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.image as mpimg


DEMO_DIR = Path(__file__).resolve().parents[1]
OUTPUT_PATH = Path(__file__).resolve().parent / "visualizations/full_geometry_final_nodal_damage_comparison.png"
CASES = (
    ("Non-Picard, dtmax = 0.001", "case1_al_and_sic_full_dtmax_0p001"),
    ("Non-Picard, dtmax = 0.003", "case1_al_and_sic_full_dtmax_0p003"),
    ("Picard / fixed-point, dtmax = 0.001", "case1_al_and_sic_full_picard_dtmax_0p001"),
    ("Picard / fixed-point, dtmax = 0.003", "case1_al_and_sic_full_picard_dtmax_0p003"),
)


def main() -> None:
    figure, axes = plt.subplots(2, 2, figsize=(16, 15), constrained_layout=True)
    for axis, (title, case) in zip(axes.flat, CASES):
        image_path = DEMO_DIR / "simulations" / case / "output" / "final_nodal_damage.png"
        if not image_path.is_file():
            raise FileNotFoundError(image_path)
        axis.imshow(mpimg.imread(image_path))
        axis.set_title(title, fontsize=15, pad=10)
        axis.axis("off")

    figure.suptitle(
        "Al + SiC full-geometry comparison: final nodal damage",
        fontsize=20,
        fontweight="bold",
    )
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(OUTPUT_PATH, dpi=200, bbox_inches="tight")
    plt.close(figure)
    print(f"Saved {OUTPUT_PATH}")


if __name__ == "__main__":
    main()