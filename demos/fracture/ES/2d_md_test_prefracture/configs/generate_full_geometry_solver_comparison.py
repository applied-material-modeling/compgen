#!/usr/bin/env python3
"""Generate the full-geometry Al/SiC solver-comparison configurations.

The two cases deliberately use the same case-1 geometry and material values as
``config_case1.json``.  Only the coupling algorithm and the maximum time step
differ, matching the existing aluminum-only comparison:

* non-Picard: ``2d/fracture_prefracture``, ``dtmax = 0.001`` and ``0.003``
* Picard: ``2d/fracture_picard``, ``dtmax = 0.001`` and ``0.003``
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path


DEMO_DIR = Path(__file__).resolve().parent.parent
SOURCE_PATH = DEMO_DIR / "configs" / "config_case1.json"
CONFIG_DIR = DEMO_DIR / "configs"

CASES = (
    ("case1_al_and_sic_full_dtmax_0p001", "2d/fracture_prefracture", 0.001),
    ("case1_al_and_sic_full_dtmax_0p003", "2d/fracture_prefracture", 0.003),
    ("case1_al_and_sic_full_picard_dtmax_0p001", "2d/fracture_picard", 0.001),
    ("case1_al_and_sic_full_picard_dtmax_0p003", "2d/fracture_picard", 0.003),
)


def make_config(source: dict, name: str, physics: str, dtmax: float) -> dict:
    """Clone case 1 and isolate all generated files under the new case name."""
    config = deepcopy(source)
    simulation_dir = DEMO_DIR / "simulations" / name
    config["executor"]["physics"] = physics
    config["executor"]["params"]["dtmax"] = dtmax
    config["output"].update(
        {
            "output_prefix": f"alan_{name}",
            "output_dir": str(simulation_dir / "output"),
        }
    )
    config["storage"]["temp_dir"] = str(simulation_dir / "tmp")
    config["log_file"] = str(simulation_dir / "logs" / "compgen.log")
    return config


def main() -> None:
    with SOURCE_PATH.open() as source_file:
        source = json.load(source_file)

    CONFIG_DIR.mkdir(exist_ok=True)
    for name, physics, dtmax in CASES:
        output_path = CONFIG_DIR / f"config_{name}.json"
        with output_path.open("w") as output_file:
            json.dump(make_config(source, name, physics, dtmax), output_file, indent=4)
            output_file.write("\n")
        print(output_path)


if __name__ == "__main__":
    main()