# 2D MD fracture cases

This demo runs the numeric interface-parameter cases from one folder. To run
one case directly, pass its case name to the launcher:

```bash
./run_fracture_predefined_local.sh case3
```

To start one detached tmux session for cases 1 through 10, run:

```bash
./run_fracture_tmux.sh
```

The sessions are named `fracture-case1` through `fracture-case10`. Monitor one
with `tmux attach -t fracture-case3`, list them with `tmux ls`, and cancel one
with `tmux kill-session -t fracture-case3`. Each session ends when its launcher
finishes.

The selected values are read from `configs/config_case1.json` through
`configs/config_case10.json`; case 0 remains a separate baseline and is not started by
the background launcher. The shared physics template is unchanged. Each case
keeps its generated output, logs, and temporary files separate under the
matching `simulations/caseN/` directory. These generated files are ignored by
Git.

## Material assignment

The generator uses `True` for material A and `False` for material B when it
builds the mesh. In these configs, material A is aluminum (`E=68000`,
`nu=0.35`) and material B is silicon carbide (`E=401000`, `nu=0.19`). The
`vf` continues to mean the volume fraction of material A, so these configs use
`"vf": 0.8`. The `generator.params.inclusion_material` setting is `"B"`:
the remaining 20% ellipse phase is SiC (material B), and the 80% material-A
phase is the Al matrix. The default remains `"A"` for other existing
configurations.
## Pre-fracture geometry

Cases 1, 5, and 10 contain a horizontal initial cohesive fracture that enters
from the left edge and extends 40% of the model width. The fracture is centered at
`prefracture_y_fraction = 0.5` and is 10 pixels wide. During ellipse generation,
any candidate ellipse that touches this corridor is discarded and another
candidate is sampled, so the requested ellipse volume fraction remains the
target rather than being filled by inclusions near the fracture.
The `ellipse_buffer` generator parameter adds an isotropic pixel-space buffer
around both accepted ellipses and the protected corridor. Case 1 uses a
4-pixel buffer.

The corridor parameters are generator parameters:

```json
"prefracture_length_fraction": 0.4,
"prefracture_y_fraction": 0.5,
"prefracture_width": 10.0
```

The physics crack uses the normalized settings below and scales them by the
configured model dimensions `L`:

```json
"prefracture": {
    "length_fraction": 0.4,
    "y_fraction": 0.5
}
```

The stopping criterion is configurable per case through
`executor.params.stop_fraction`. The prefracture cases use `0.8`, so the
`Terminator` stops after the reaction force falls to 80% of its peak:

```json
"executor": {
    "type": "racoon.execute_racoon_simulations",
    "physics": "2d/fracture_prefracture",
    "params": {"stop_fraction": 0.8}
}
```

The default is `0.8` when the parameter is omitted.

`plotting/plot_ellipse_preview.py` creates a starting-geometry verification
figure. The red outline is the 10-pixel-wide ellipse-exclusion corridor, not a
damaged or fractured region. The black line is the only initialized cohesive
fracture. It is initialized in the phase-field sub-application using
`CohesiveDamageIC`, not as a third material in the binary mesh; the corridor
only prevents later ellipses from overlapping that line.

To run the requested cases after reviewing the preview:

```bash
./run_fracture_predefined_local.sh case1
./run_fracture_predefined_local.sh case5
./run_fracture_predefined_local.sh case10
```
