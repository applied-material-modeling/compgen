#!/usr/bin/env python3
"""Generate the aluminum-only prefracture configs for a dtmax sweep."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path


DEMO_DIR = Path(__file__).resolve().parent.parent
SOURCE_PATH = DEMO_DIR / "configs" / "config_case_al_only.json"
CONFIG_DIR = DEMO_DIR / "configs"
REQUESTED_CASES = (
    ("case_al_only", "case_al_only_dtmax_0p000125"),
    ("case1_sic_only", "case1_sic_only_dtmax_0p000125"),
    ("case1", "case1_al_and_sic_dtmax_0p000125"),
)
DTMAX_VALUES = (
    ("0p0005", 0.5e-3),
    ("0p001", 1e-3),
    ("0p002", 2e-3),
    ("0p00025", 0.25e-3),
    ("0p000125", 0.125e-3),
    ("0p00005", 0.05e-3),
)


def make_config(source: dict, label: str, dtmax: float) -> dict:
    name = f"case_al_only_dtmax_{label}"
    config = deepcopy(source)
    simulation_dir = DEMO_DIR / "simulations" / name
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


def make_named_config(source: dict, name: str, dtmax: float) -> dict:
    """Set the timestep and isolate output for one requested material case."""
    config = deepcopy(source)
    simulation_dir = DEMO_DIR / "simulations" / name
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
    for label, dtmax in DTMAX_VALUES:
        name = f"case_al_only_dtmax_{label}"
        output_path = CONFIG_DIR / f"config_{name}.json"
        with output_path.open("w") as output_file:
            json.dump(make_config(source, label, dtmax), output_file, indent=4)
            output_file.write("\n")
        print(output_path)

    dtmax = 0.000125
    for source_name, name in REQUESTED_CASES:
        source_path = CONFIG_DIR / f"config_{source_name}.json"
        with source_path.open() as source_file:
            source = json.load(source_file)
        output_path = CONFIG_DIR / f"config_{name}.json"
        with output_path.open("w") as output_file:
            json.dump(make_named_config(source, name, dtmax), output_file, indent=4)
            output_file.write("\n")
        print(output_path)


if __name__ == "__main__":
    main()