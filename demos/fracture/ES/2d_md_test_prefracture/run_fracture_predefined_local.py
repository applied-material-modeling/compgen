"""Run the Aurora predefined fracture sweep on a local machine."""

import sys
import os
import re
from pathlib import Path


DEMO_DIR = Path(__file__).resolve().parent
REPO_DIR = DEMO_DIR.parents[3]
sys.path.insert(0, str(REPO_DIR))

from compgen import runner


if __name__ == "__main__":
    os.chdir(DEMO_DIR)
    which_case = os.environ.get("COMPGEN_FRACTURE_CASE", "case1")
    valid_case = (
        which_case in {
            "case_al_only",
            "case_al_only_picard",
            "case1_sic_only",
            "case1_sic_only_picard",
        }
        or re.fullmatch(r"case\d+", which_case) is not None
        or re.fullmatch(r"case_al_only(?:_picard)?_dtmax_0p00[13]", which_case)
        is not None
        or re.fullmatch(r"case_al_only_psic_\d+", which_case) is not None
        or re.fullmatch(r"case_al_only_dtmax_\d+p\d+", which_case) is not None
        or re.fullmatch(r"case1_al_and_sic_dtmax_\d+p\d+", which_case) is not None
        or re.fullmatch(r"case1_sic_only_dtmax_\d+p\d+", which_case) is not None
        or re.fullmatch(r"case1_al_and_sic_full(?:_picard)?_dtmax_\d+p\d+", which_case)
        is not None
        or re.fullmatch(r"case\d+_dtmax_0p003", which_case) is not None
        or re.fullmatch(r"case3_picard_dtmax_0p003", which_case) is not None
    )
    if not valid_case:
        raise ValueError(
            f"Invalid COMPGEN_FRACTURE_CASE={which_case!r}; expected a case name such as case1 or case1_sic_only."
        )

    fracture_config = DEMO_DIR / "configs" / f"config_{which_case}.json"
    if not fracture_config.is_file():
        raise FileNotFoundError(f"Fracture configuration not found: {fracture_config}")

    results = runner.run(
        str(fracture_config),
        str(DEMO_DIR / "config_machine.json"),
    )
    failed = sum(result == -1 for result in results)
    if failed:
        raise RuntimeError(
            f"{failed} simulation group(s) failed. See the configured log file "
            f"for the detailed error ({which_case})."
        )
    print("Completed local fracture simulations successfully.")
    print(f"Completed {which_case}.")
    print(f"Generated {len(results)} result groups.")