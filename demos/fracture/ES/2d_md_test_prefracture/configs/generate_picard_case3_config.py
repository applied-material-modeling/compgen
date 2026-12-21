#!/usr/bin/env python3
"""Prepare the Picard Al + SiC configuration for case 3."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path


DEMO_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = DEMO_DIR / "configs"
SOURCE_NAME = "case3_dtmax_0p003"
PREPARED_NAME = "case3_picard_dtmax_0p003"


def prepare_config() -> Path:
    source_path = CONFIG_DIR / f"config_{SOURCE_NAME}.json"
    output_path = CONFIG_DIR / f"config_{PREPARED_NAME}.json"
    with source_path.open() as source_file:
        config = deepcopy(json.load(source_file))

    simulation_dir = DEMO_DIR / "simulations" / PREPARED_NAME
    config["executor"]["physics"] = "2d/fracture_picard"
    config["executor"]["params"]["dtmax"] = 0.003
    config["output"]["output_prefix"] = f"alan_{PREPARED_NAME}"
    config["output"]["output_dir"] = str(simulation_dir / "output")
    config["storage"]["temp_dir"] = str(simulation_dir / "tmp")
    config["log_file"] = str(simulation_dir / "logs" / "compgen.log")

    with output_path.open("w") as output_file:
        json.dump(config, output_file, indent=4)
        output_file.write("\n")
    print(output_path)
    return output_path


if __name__ == "__main__":
    prepare_config()