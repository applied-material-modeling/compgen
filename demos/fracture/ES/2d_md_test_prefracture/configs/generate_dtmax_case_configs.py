#!/usr/bin/env python3
"""Prepare non-Picard Al + SiC configs for selected material/interface cases."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path


DEMO_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = DEMO_DIR / "configs"
CASES = (3, 5, 7, 9, 10)
SUFFIX = "_dtmax_0p003"


def prepare_case(case: int) -> Path:
    source_name = f"case{case}"
    prepared_name = f"case{case}{SUFFIX}"
    source_path = CONFIG_DIR / f"config_{source_name}.json"
    output_path = CONFIG_DIR / f"config_{prepared_name}.json"

    with source_path.open() as source_file:
        config = deepcopy(json.load(source_file))

    simulation_dir = DEMO_DIR / "simulations" / prepared_name
    config["executor"]["physics"] = "2d/fracture_prefracture"
    config["executor"]["params"]["dtmax"] = 0.003
    config["output"]["output_prefix"] = f"alan_{prepared_name}"
    config["output"]["output_dir"] = str(simulation_dir / "output")
    config["storage"]["temp_dir"] = str(simulation_dir / "tmp")
    config["log_file"] = str(simulation_dir / "logs" / "compgen.log")

    with output_path.open("w") as output_file:
        json.dump(config, output_file, indent=4)
        output_file.write("\n")
    print(output_path)
    return output_path


if __name__ == "__main__":
    for selected_case in CASES:
        prepare_case(selected_case)