#!/usr/bin/env python3
"""Generate the aluminum-only prefracture configs for a psic sweep."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path


DEMO_DIR = Path(__file__).resolve().parent.parent
SOURCE_PATH = DEMO_DIR / "configs" / "config_case_al_only.json"
CONFIG_DIR = DEMO_DIR / "configs"
PSIC_VALUES = (90, 120, 150, 200, 500, 1000, 2000, 15000)


def make_config(source: dict, psic: int) -> dict:
    name = f"case_al_only_psic_{psic}"
    config = deepcopy(source)
    simulation_dir = DEMO_DIR / "simulations" / name

    for material_name in ("material_A", "material_B"):
        config[material_name]["params"]["psic"] = float(psic)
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
    for psic in PSIC_VALUES:
        name = f"case_al_only_psic_{psic}"
        output_path = CONFIG_DIR / f"config_{name}.json"
        with output_path.open("w") as output_file:
            json.dump(make_config(source, psic), output_file, indent=4)
            output_file.write("\n")
        print(output_path)


if __name__ == "__main__":
    main()