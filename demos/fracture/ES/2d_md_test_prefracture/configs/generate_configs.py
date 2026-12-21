#!/usr/bin/env python3
"""Generate the MD fracture configuration files from energy_summary.csv.

The CSV reports interface quantities in physical units, while the CompGen
configuration uses the MPa-mm-N convention documented in
``units_compgen_raccoon.md``:

* peak stress in GPa -> strength in MPa: multiply by 1000
* work in J/m^2 -> fracture energy in N/mm: divide by 1000

Mode I supplies ``GI_c`` and ``normal_strength``.  Mode II supplies ``GII_c``
and ``shear_strength``.  The other CSV columns are retained as source data but
are not parameters accepted by the current ``material_AB`` generator.
"""

from __future__ import annotations

import argparse
import csv
import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import numpy as np


DEMO_DIR = Path(__file__).resolve().parent.parent
INFO_DIR = DEMO_DIR / "info"
CSV_PATH = INFO_DIR / "energy_summary.csv"
BASELINE_PATH = DEMO_DIR / "config_template.json"
CONFIG_DIR = DEMO_DIR / "configs"
# Single circle of material B used by the no-inclusion variants. Pixel centre
# and radius are in the 256 x 256 grid, so the circle is 40 px from the top
# and right edges.
CIRCLE_PATH = INFO_DIR / "top_right_circle_B.npy"
CIRCLE_GRID_SIZE = 256
CIRCLE_CENTER = (192, 192)
CIRCLE_RADIUS = 24

EXPECTED_CASES = set(range(1, 11))
# Case 1 with SiC (material_B) artificially given Al's (material_A) properties.
SIC_AS_AL_NAME = "case_al_only"
SIC_AS_AL_PICARD_NAME = "case_al_only_picard"
AL_ONLY_DTMAX_001_NAME = "case_al_only_dtmax_0p001"
AL_ONLY_DTMAX_003_NAME = "case_al_only_dtmax_0p003"
AL_ONLY_PICARD_DTMAX_001_NAME = "case_al_only_picard_dtmax_0p001"
AL_ONLY_PICARD_DTMAX_003_NAME = "case_al_only_picard_dtmax_0p003"
# Case 1 with the whole domain given SiC's (original material_B) properties.
ALL_SIC_NAME = "case1_sic_only"
ALL_SIC_PICARD_NAME = "case1_sic_only_picard"
PICARD_PHYSICS = "2d/fracture_picard"
BASELINE_PHYSICS = "2d/fracture_prefracture"
MODE_I = "I"
MODE_II = "II"


def read_energy_summary(path: Path) -> dict[int, dict[str, dict[str, str]]]:
    """Read and validate the two mode rows required for each case."""
    with path.open(newline="") as csv_file:
        rows = list(csv.DictReader(csv_file))

    required_columns = {
        "mode",
        "case",
        "peak_stress_GPa",
        "work_J_m2",
    }
    missing_columns = required_columns - set(rows[0]) if rows else required_columns
    if missing_columns:
        raise ValueError(f"CSV is missing required columns: {sorted(missing_columns)}")

    cases: dict[int, dict[str, dict[str, str]]] = {}
    for row in rows:
        try:
            case = int(row["case"])
        except ValueError as error:
            raise ValueError(f"Invalid case number: {row['case']!r}") from error

        mode = row["mode"].strip().upper()
        if case not in EXPECTED_CASES:
            raise ValueError(f"Unexpected case {case}; expected cases 1 through 10")
        if mode not in {MODE_I, MODE_II}:
            raise ValueError(f"Unexpected mode {row['mode']!r} in case {case}")
        if mode in cases.setdefault(case, {}):
            raise ValueError(f"Duplicate mode {mode} for case {case}")
        cases[case][mode] = row

    if set(cases) != EXPECTED_CASES:
        raise ValueError(
            f"CSV cases are {sorted(cases)}; expected cases 1 through 10"
        )
    for case, modes in cases.items():
        if set(modes) != {MODE_I, MODE_II}:
            raise ValueError(
                f"Case {case} must contain exactly one mode I and one mode II row"
            )
    return cases


def energy_to_config_value(row: dict[str, str], column: str, scale: float) -> float:
    """Convert one CSV value and return it as a JSON number."""
    try:
        # Convert the decimal text before applying the unit conversion.  This
        # avoids introducing a one-ulp discrepancy for values such as case 1's
        # work values compared with the manually prepared configuration.
        return float(Decimal(row[column]) * Decimal(str(scale)))
    except (KeyError, ValueError, ArithmeticError) as error:
        raise ValueError(f"Invalid {column!r} value in CSV row: {row}") from error


def make_config(
    template: dict,
    case: int,
    modes: dict[str, dict[str, str]],
    name: str | None = None,
) -> dict:
    """Create one case configuration from the case 0 baseline.

    ``name`` sets the output/simulation folder and file prefix; it defaults to
    ``case{case}``.
    """
    name = name or f"case{case}"
    config = deepcopy(template)
    interface = config["material_AB"]["params"]

    mode_i = modes[MODE_I]
    mode_ii = modes[MODE_II]
    interface.update(
        {
            "GI_c": energy_to_config_value(mode_i, "work_J_m2", 1 / 1000),
            "GII_c": energy_to_config_value(mode_ii, "work_J_m2", 1 / 1000),
            "normal_strength": energy_to_config_value(
                mode_i, "peak_stress_GPa", 1000
            ),
            "shear_strength": energy_to_config_value(
                mode_ii, "peak_stress_GPa", 1000
            ),
        }
    )

    simulation_dir = DEMO_DIR / "simulations" / name
    config["output"].update(
        {
            "output_prefix": f"alan_{name}",
            "output_dir": str(simulation_dir / "output"),
        }
    )
    config["storage"]["temp_dir"] = str(simulation_dir / "tmp")
    config["log_file"] = str(simulation_dir / "logs" / "compgen.log")
    return config


def make_sic_as_al_config(template: dict, modes: dict[str, dict[str, str]]) -> dict:
    """Case 1 with material B (SiC) given all of material A's (Al's) bulk properties.

    All ``material_A`` params (stiffness, Poisson's ratio, density, length
    scale, ``Gc``, ``psic``) are copied to ``material_B``.  The interface values
    are left as in case 1.
    """
    config = make_config(template, 1, modes, name=SIC_AS_AL_NAME)
    config["material_B"]["params"] = deepcopy(config["material_A"]["params"])
    return single_circle_generator(config)


def make_sic_as_al_picard_config(
    template: dict, modes: dict[str, dict[str, str]]
) -> dict:
    """Create the aluminum-only single-circle case using the Picard physics input."""
    config = make_config(template, 1, modes, name=SIC_AS_AL_PICARD_NAME)
    config["material_B"]["params"] = deepcopy(config["material_A"]["params"])
    config["executor"]["physics"] = PICARD_PHYSICS
    config["executor"]["params"]["dtmax"] = 0.003
    return single_circle_generator(config)


def make_al_only_dtmax_config(
    template: dict,
    modes: dict[str, dict[str, str]],
    name: str,
    dtmax: float,
    physics: str = BASELINE_PHYSICS,
) -> dict:
    """Create an aluminum-only single-circle case at a selected maximum dt."""
    config = make_config(template, 1, modes, name=name)
    config["material_B"]["params"] = deepcopy(config["material_A"]["params"])
    config["executor"]["physics"] = physics
    config["executor"]["params"]["dtmax"] = dtmax
    return single_circle_generator(config)


def make_al_only_dtmax_001_config(
    template: dict, modes: dict[str, dict[str, str]]
) -> dict:
    return make_al_only_dtmax_config(
        template, modes, AL_ONLY_DTMAX_001_NAME, 0.001
    )


def make_al_only_dtmax_003_config(
    template: dict, modes: dict[str, dict[str, str]]
) -> dict:
    return make_al_only_dtmax_config(
        template, modes, AL_ONLY_DTMAX_003_NAME, 0.003
    )


def make_al_only_picard_dtmax_001_config(
    template: dict, modes: dict[str, dict[str, str]]
) -> dict:
    return make_al_only_dtmax_config(
        template,
        modes,
        AL_ONLY_PICARD_DTMAX_001_NAME,
        0.001,
        physics=PICARD_PHYSICS,
    )


def make_al_only_picard_dtmax_003_config(
    template: dict, modes: dict[str, dict[str, str]]
) -> dict:
    return make_al_only_dtmax_config(
        template,
        modes,
        AL_ONLY_PICARD_DTMAX_003_NAME,
        0.003,
        physics=PICARD_PHYSICS,
    )


def make_all_sic_config(template: dict, modes: dict[str, dict[str, str]]) -> dict:
    """Case 1 with the whole domain given material B's (SiC's) bulk properties.

    The original material_B params are copied to material_A, so both materials
    have SiC's stiffness, Poisson's ratio, density, length scale, ``Gc`` and
    ``psic``.  The interface values are left as in case 1.
    """
    config = make_config(template, 1, modes, name=ALL_SIC_NAME)
    config["material_A"]["params"] = deepcopy(config["material_B"]["params"])
    return single_circle_generator(config)


def make_all_sic_picard_config(
    template: dict, modes: dict[str, dict[str, str]]
) -> dict:
    """Create the all-SiC single-circle case using the Picard physics input."""
    config = make_config(template, 1, modes, name=ALL_SIC_PICARD_NAME)
    config["material_A"]["params"] = deepcopy(config["material_B"]["params"])
    config["executor"]["physics"] = PICARD_PHYSICS
    config["executor"]["params"]["dtmax"] = 0.003
    return single_circle_generator(config)


def single_circle_generator(config: dict) -> dict:
    """Replace the ellipse generator with one fixed circle of material B.

    The domain is material A (matrix) with a single circle of material B near
    the top-right corner.  The circle is saved to ``CIRCLE_PATH`` and loaded
    with ``gen.FromNumpyGenerator``, so the mesh and physics see the same
    two-material structure as the other cases.
    """
    n = CIRCLE_GRID_SIZE
    x, y = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    cx, cy = CIRCLE_CENTER
    inside_circle = (x - cx) ** 2 + (y - cy) ** 2 <= CIRCLE_RADIUS**2
    structure = ~inside_circle  # True = material A, False = material B
    np.save(CIRCLE_PATH, structure[np.newaxis, :, :])
    config["generator"] = {
        "type": "gen.FromNumpyGenerator",
        "params": {"filename": str(CIRCLE_PATH)},
    }
    return config


def generate_configs(csv_path: Path = CSV_PATH, baseline_path: Path = BASELINE_PATH) -> None:
    """Generate all active configs from the shared template and energy data.

    Cases 1 through 10 and the two single-material variants are regenerated
    from ``config_template.json``.  The legacy case 0 configuration does not
    have an energy-summary row, so its shared stopping criterion and phase-field
    length are synchronized from the template while its existing interface and
    material values are preserved.
    """
    with baseline_path.open() as baseline_file:
        template = json.load(baseline_file)
    CONFIG_DIR.mkdir(exist_ok=True)

    cases = read_energy_summary(csv_path)
    for case, modes in sorted(cases.items()):
        output_path = CONFIG_DIR / f"config_case{case}.json"
        config = make_config(template, case, modes)
        with output_path.open("w") as output_file:
            json.dump(config, output_file, indent=4)
            output_file.write("\n")
        print(output_path)

    for name, make in (
        (SIC_AS_AL_NAME, make_sic_as_al_config),
        (SIC_AS_AL_PICARD_NAME, make_sic_as_al_picard_config),
        (AL_ONLY_DTMAX_001_NAME, make_al_only_dtmax_001_config),
        (AL_ONLY_DTMAX_003_NAME, make_al_only_dtmax_003_config),
        (AL_ONLY_PICARD_DTMAX_001_NAME, make_al_only_picard_dtmax_001_config),
        (AL_ONLY_PICARD_DTMAX_003_NAME, make_al_only_picard_dtmax_003_config),
        (ALL_SIC_NAME, make_all_sic_config),
        (ALL_SIC_PICARD_NAME, make_all_sic_picard_config),
    ):
        output_path = CONFIG_DIR / f"config_{name}.json"
        config = make(template, cases[1])
        with output_path.open("w") as output_file:
            json.dump(config, output_file, indent=4)
            output_file.write("\n")
        print(output_path)

    case0_path = CONFIG_DIR / "config_case0.json"
    with case0_path.open() as case0_file:
        case0 = json.load(case0_file)
    case0["executor"]["params"]["stop_fraction"] = template["executor"]["params"][
        "stop_fraction"
    ]
    for material_name in ("material_A", "material_B"):
        case0[material_name]["params"]["l"] = template[material_name]["params"]["l"]
    with case0_path.open("w") as output_file:
        json.dump(case0, output_file, indent=4)
        output_file.write("\n")
    print(case0_path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=CSV_PATH)
    parser.add_argument("--baseline", type=Path, default=BASELINE_PATH)
    args = parser.parse_args()
    generate_configs(args.csv, args.baseline)


if __name__ == "__main__":
    main()