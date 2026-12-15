# 2D MD fracture workflow

Run from this directory with the `moose_genesis` environment active.

## 1. Edit shared settings

Change `config_template.json`. Shared settings include the 256 x 256 grid,
phase-field length, and stopping criterion; the current defaults are
`l = 0.015` and `stop_fraction = 0.6`.

## 2. Regenerate configs

```bash
python generate_configs.py
```

This regenerates cases 0–10 plus `case_al_only` and `case1_sic_only`. It uses
`info/energy_summary.csv` for interface parameters and writes configs under
`configs/`. Do not edit generated configs directly.

The aluminum-only `psic` sweep is generated separately:

```bash
python generate_psic_configs.py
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
python generate_dtmax_configs.py
```

This writes cases for `dtmax = 0.0005`, `0.001`, and `0.002`, each with
separate simulation output, temporary, and log directories.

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
