# 2D MD fracture workflow

Run from this directory with the `moose_genesis` environment active.

## 1. Edit shared settings

Change `config_template.json`. Shared settings include the 256 x 256 grid,
phase-field length, and stopping criterion; the current defaults are
`l = 0.015` and `stop_fraction = 0.6`. Inclusion placement uses an
`edge_buffer` of 8 pixels, so accepted inclusions remain at least that far from
the outer model boundary. Regenerate configs after changing this setting.

## 2. Regenerate configs

```bash
python configs/generate_configs.py
```

This regenerates cases 0–10 plus the single-material comparison cases, including
`case_al_only`, `case1_sic_only`, and the Picard/dtmax variants. It uses `info/energy_summary.csv` for interface
parameters and writes configs under `configs/`. Do not edit generated configs
directly.

The Picard configuration is written as
`configs/config_case1_sic_only_picard.json`. It uses the same all-SiC material
and single-circle setup as `case1_sic_only`, but selects the fixed-point physics
directory `2d/fracture_picard`. Unlike the older baseline configurations, the
Picard configuration uses `dtmax = 0.003` rather than `0.000125`.

The corresponding aluminum-only Picard configuration is
`configs/config_case_al_only_picard.json`. The four aluminum-only comparison
configs are:

```text
case_al_only_picard_dtmax_0p003   # Picard, dtmax = 0.003
case_al_only_picard_dtmax_0p001   # Picard, dtmax = 0.001
case_al_only_dtmax_0p003          # non-Picard, dtmax = 0.003
case_al_only_dtmax_0p001          # non-Picard, dtmax = 0.001
```

Each case has separate output, temporary, and log directories. These configs
are prepared only; this workflow does not start the simulations.

The full-geometry Al/SiC solver comparison is generated separately:

```bash
python configs/generate_full_geometry_solver_comparison.py
```

This creates two prepared cases using case 1's distributed SiC inclusion
geometry (not the single-circle geometry):

```text
case1_al_and_sic_full_dtmax_0p001          # non-Picard, dtmax = 0.001
case1_al_and_sic_full_picard_dtmax_0p003   # Picard, dtmax = 0.003
```

Run either case later with `./run_fracture_predefined_local.sh <case-name>`.

The aluminum-only `psic` sweep is generated separately:

```bash
python configs/generate_psic_configs.py
```

This writes `config_case_al_only_psic_90.json`,
`config_case_al_only_psic_120.json`, `config_case_al_only_psic_150.json`,
`config_case_al_only_psic_200.json`, `config_case_al_only_psic_500.json`,
`config_case_al_only_psic_1000.json`, `config_case_al_only_psic_2000.json`,
and `config_case_al_only_psic_15000.json`.
The `90` case is the original aluminum value. Each sweep case has separate
simulation output, temporary, and log directories.

The aluminum-only `dtmax` sweep is generated separately:

```bash
python configs/generate_dtmax_configs.py
```

This writes cases for `dtmax = 0.0005`, `0.001`, and `0.002`, each with
separate simulation output, temporary, and log directories.

The selected non-Picard Al + SiC cases are prepared separately from the baseline
case configs:

```bash
python configs/generate_dtmax_case_configs.py
```

This writes `case3_dtmax_0p003`, `case5_dtmax_0p003`,
`case7_dtmax_0p003`, `case9_dtmax_0p003`, and
`case10_dtmax_0p003`. Each uses the non-Picard
`2d/fracture_prefracture` physics, `dtmax = 0.003`, and separate output,
temporary, and log directories.

The Picard comparison for case 3 is prepared separately:

```bash
python configs/generate_picard_case3_config.py
```

This writes `case3_picard_dtmax_0p003`, using `2d/fracture_picard` and
`dtmax = 0.003`, with separate output, temporary, and log directories.

The three requested runs at `dtmax = 0.000125` are also generated:

```text
case_al_only_dtmax_0p000125
case1_sic_only_dtmax_0p000125
case1_al_and_sic_dtmax_0p000125
```

The first two use the single-circle configurations. The combined case uses the
distributed SiC inclusion configuration from `case1`.

## 3. Run simulations

Run one case:

```bash
./run_fracture_predefined_local.sh case3
```

Run cases 1–10 in separate tmux sessions:

```bash
./run_fracture_tmux.sh
```

The special single-material cases can be run the same way:

```bash
./run_fracture_predefined_local.sh case_al_only
./run_fracture_predefined_local.sh case1_sic_only
./run_fracture_predefined_local.sh case_al_only_psic_500
./run_fracture_predefined_local.sh case1_sic_only_picard
./run_fracture_predefined_local.sh case_al_only_picard_dtmax_0p003
./run_fracture_predefined_local.sh case_al_only_picard_dtmax_0p001
./run_fracture_predefined_local.sh case_al_only_dtmax_0p003
./run_fracture_predefined_local.sh case_al_only_dtmax_0p001
```

Results, logs, and temporary files are kept under the matching
`simulations/<case>/` directory and are ignored by Git.

## 4. Generate plots

After a simulation completes, run:

```bash
python plotting/plot.py
```

This generates the damage, interface-damage, stress, material, and interpolated
HDF5 outputs for the configured cases. Use
`plotting/plot_raw_element_damage.py` separately for raw Exodus element plots.
For the unaggregated nodal field, use:

```bash
python plotting/plot_raw_nodal_damage.py \
    --exodus simulations/case1_sic_only/tmp/<run>/output_0_fracture0.e \
    --output simulations/case1_sic_only/output/raw_nodal_damage/final_last_nodal_damage.png
```

If `--time-index` is omitted, the diagnostic plotters use the last available
Exodus time index. Use `--time-index N` only when a specific intermediate state
is desired.

This plots the Exodus nodal `d` values directly at their original coordinates;
it does not convert them to element values or interpolate them to a regular
grid. The same command also writes the starting state at time index 0 next to
the requested output, using the corresponding `initial_t0_...` filename. Use
`--initial-output` to choose a different path.

For circular dots instead of square node markers, use
`plotting/plot_raw_nodal_damage_dots.py` with the same arguments.

## Picard/fixed-point findings

The original fracture input is a staggered MultiApp calculation: mechanics
transfers `psie_active` to the fracture sub-application, fracture updates damage
`d`, and damage is transferred back. Without fixed-point settings, this is
effectively one mechanics/fracture pass per time step.

The Picard variant repeats those mechanics/fracture transfers within a time
step until the damage field converges. It is configured in:

```text
/home/bbrunsvik/projects/ai4ns/compgen/compgen/physics/2d/fracture_picard/template.i
```

It uses `SolutionChangeNormFixedPoint` on `d`, allows up to 50 fixed-point
passes, disables the parent residual as the coupling criterion, and applies a
direct damage-change tolerance of `1e-6`. Its adaptive time stepper targets six
fixed-point passes, increases `dt` by `1.2` below five passes, holds it between
five and seven passes, and decreases it by `0.5` above seven passes.

This is distinct from Newton iterations inside an individual mechanics solve.
The Picard loop may improve coupling consistency, but each accepted time step
can require several mechanics/fracture passes. Compare reaction force, damage
localization, stress fields, fixed-point pass counts, and accepted time-step
history against the non-Picard case. The
aluminum-only test was completed and archived under
`archived_results/al_only_picard_2026-12-17`.
