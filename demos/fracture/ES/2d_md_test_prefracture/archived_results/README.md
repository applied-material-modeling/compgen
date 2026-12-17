# Archived prefracture results

Generated simulation results are intentionally kept outside Git because the
Exodus, HDF5, and temporary RACCOON files are large. The archive directory is
ignored by the demo `.gitignore`.

## `al_only_picard_2026-12-17`

This archive preserves the aluminum-only Picard/fixed-point test, including the
exact generated configuration, simulation output, Exodus/HDF5 files, diagnostic
damage plots, and run/plot logs. The test used `2d/fracture_picard` with
`dtmax = 0.003`.

## `prefracture_l0p015_single_material_2026-12-11`

This directory preserves the completed single-material runs before changing
the fracture regularization length:

- `case1_sic_only`: SiC properties assigned to both material blocks.
- `case_al_only`: Al properties assigned to both material blocks.
- `config_case1_sic_only.json` and `config_case_al_only.json`: exact configs
  used for those runs.

The archived runs used `l = 0.015`, corresponding to about 3.84 elements on
the 256-by-256 unit-square mesh. Their generated output, logs, and temporary
files are preserved below the two case directories.

The active cases are now configured for the narrow-fracture experiment with
`l = 0.00390625`, equal to one mesh element (`1/256`). This is deliberately
very narrow and under-resolved for a conventional phase-field calculation;
the resulting simulation should be treated as a numerical sensitivity test.

## `narrow_fracture_stop_fraction_0p8_2026-12-11`

This archive preserves the completed narrow-fracture runs using the stopping
criterion `R_y < R_y_max * 0.8`. It includes both the SiC-only case
(`case1_sic_only`) and the Al-only case (`case_al_only`), along with their
raw RACCOON files, HDF5 outputs, logs, generated GIFs, raw element-damage
plots, and exact configurations.

The next experiment keeps the same materials, mesh, pre-existing fracture,
and one-element phase-field length, but changes the stopping criterion to
`R_y < R_y_max * 0.6` in both active configurations. The purpose is to
continue the simulations farther down the post-peak response and compare the
damage, stress, and raw element-width plots against the archived `0.8` runs.

## `narrow_fracture_stop_fraction_0p6_2026-12-11`

This archive preserves the completed follow-up runs using the stopping
criterion `R_y < R_y_max * 0.6`. It includes both the SiC-only case
(`case1_sic_only`) and the Al-only case (`case_al_only`), along with their
raw RACCOON/Exodus files, HDF5 outputs, logs, generated GIFs, material plots,
raw element-damage plots, and exact configurations.

The SiC-only run completed in 124.88 seconds and the Al-only run completed in
212.40 seconds. Both used `l = 0.00390625` on the 256-by-256 mesh and the
same pre-existing fracture geometry as the archived `0.8` runs.

## `narrow_fracture_stop_fraction_0p6_mean_filter_radius_3_2026-12-11`

This archive preserves the active `stop_fraction = 0.6` results before changing
the input-image mean-filter radius from `3` to `1`. It includes both single-
material cases, their exact configurations, raw RACCOON files, logs, outputs,
and temporary files.